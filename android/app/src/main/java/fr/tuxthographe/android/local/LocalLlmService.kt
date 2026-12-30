package fr.tuxthographe.android.local

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.ComponentCallbacks2
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.os.Message
import android.os.Messenger
import androidx.core.app.NotificationCompat
import fr.tuxthographe.android.R
import fr.tuxthographe.android.local.LocalLlmProtocol.toBundle
import java.util.concurrent.atomic.AtomicInteger

/**
 * Service exécuté EXCLUSIVEMENT dans `android:process=":llm"`.
 * - Si le Low Memory Killer tue `:llm`, le clavier `TuxQuickImeService` et `MainActivity` restent 100 % vivants.
 * - Aucune lecture de `SharedPreferences` partagées (tous paramètres transmis par IPC `Bundle`).
 * - Déchargement automatique après inactivité (*idle unload*) + libération immédiate sous pression mémoire.
 */
class LocalLlmService : Service() {

    private val workerThread = HandlerThread("TuxLocalLlmWorker").apply { start() }
    private lateinit var workerHandler: Handler
    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var messenger: Messenger
    private lateinit var backend: OnDeviceLlmBackend
    private val inFlightCount = AtomicInteger(0)
    private var isInForeground = false

    private val idleUnloadRunnable = Runnable {
        if (inFlightCount.get() == 0) {
            workerHandler.post {
                if (inFlightCount.get() != 0) return@post
                backend.unload()
                mainHandler.post {
                    if (inFlightCount.get() == 0) {
                        exitForeground()
                        stopSelf()
                    }
                }
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        ensureChannel()
        backend = LiteRtLmAndroidBackend(cacheDirProvider = { cacheDir.absolutePath })
        workerHandler = Handler(workerThread.looper)
        val incoming = Handler(Looper.getMainLooper()) { msg ->
            handleIncoming(msg)
            true
        }
        messenger = Messenger(incoming)
    }

    override fun onBind(intent: Intent?): IBinder = messenger.binder

    private fun handleIncoming(msg: Message) {
        val replyTo = msg.replyTo
        when (msg.what) {
            LocalLlmProtocol.MSG_PING -> {
                reply(replyTo, LocalLlmProtocol.MSG_PONG, null)
            }
            LocalLlmProtocol.MSG_UNLOAD -> {
                mainHandler.removeCallbacks(idleUnloadRunnable)
                workerHandler.post {
                    backend.unload()
                    mainHandler.post { exitForeground() }
                }
            }
            LocalLlmProtocol.MSG_INFER_REQUEST -> {
                val request = LocalLlmProtocol.requestFromBundle(msg.data)
                if (request == null) {
                    reply(
                        replyTo,
                        LocalLlmProtocol.MSG_INFER_RESPONSE,
                        LocalLlmResponse(
                            requestId = msg.data?.getLong(LocalLlmProtocol.KEY_REQUEST_ID, 0L) ?: 0L,
                            ok = false,
                            errorCode = "TUX-LOC-UNAVAIL",
                            errorMessage = "Requête locale invalide.",
                        ).toBundle(),
                    )
                    return
                }
                mainHandler.removeCallbacks(idleUnloadRunnable)
                enterForeground("Correction locale en cours…")
                inFlightCount.incrementAndGet()
                workerHandler.post {
                    val response = try {
                        backend.infer(request)
                    } catch (oom: OutOfMemoryError) {
                        backend.unload()
                        LocalLlmResponse(
                            requestId = request.requestId,
                            ok = false,
                            modelId = request.modelId,
                            errorCode = "TUX-LOC-OOM",
                            errorMessage = "Mémoire insuffisante dans le moteur local.",
                        )
                    } catch (exc: Throwable) {
                        LocalLlmResponse(
                            requestId = request.requestId,
                            ok = false,
                            modelId = request.modelId,
                            errorCode = "TUX-LOC-UNAVAIL",
                            errorMessage = exc.message.orEmpty().ifBlank { "Erreur du moteur local." },
                        )
                    } finally {
                        inFlightCount.decrementAndGet()
                    }
                    reply(replyTo, LocalLlmProtocol.MSG_INFER_RESPONSE, response.toBundle())
                    mainHandler.post {
                        if (inFlightCount.get() == 0) {
                            scheduleIdleUnload(request.idleUnloadMs)
                            if (response.ok) {
                                updateForegroundSubtitle("IA locale prête en mémoire (déchargement auto)")
                            } else {
                                exitForeground()
                            }
                        }
                    }
                }
            }
        }
    }

    private fun reply(replyTo: Messenger?, what: Int, data: android.os.Bundle?) {
        if (replyTo == null) return
        try {
            val out = Message.obtain(null, what)
            if (data != null) out.data = data
            replyTo.send(out)
        } catch (_: Throwable) {
            // Le client s'est déconnecté — pas de crash
        }
    }

    private fun scheduleIdleUnload(idleMs: Long) {
        mainHandler.removeCallbacks(idleUnloadRunnable)
        mainHandler.postDelayed(idleUnloadRunnable, idleMs.coerceAtLeast(15_000L))
    }

    private fun enterForeground(subtitle: String) {
        if (isInForeground) return
        val notif = buildNotification(subtitle)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            } else {
                startForeground(NOTIF_ID, notif)
            }
            isInForeground = true
        } catch (_: Throwable) {
        }
    }

    private fun updateForegroundSubtitle(subtitle: String) {
        if (!isInForeground) return
        try {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            nm.notify(NOTIF_ID, buildNotification(subtitle))
        } catch (_: Throwable) {
        }
    }

    private fun exitForeground() {
        if (!isInForeground) return
        try {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } catch (_: Throwable) {
        }
        isInForeground = false
    }

    private fun buildNotification(subtitle: String): Notification {
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_tux_professor)
            .setContentTitle("Tuxthographe — IA locale")
            .setContentText(subtitle)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                nm.createNotificationChannel(
                    NotificationChannel(
                        CHANNEL_ID,
                        "Moteur IA local",
                        NotificationManager.IMPORTANCE_LOW,
                    )
                )
            }
        }
    }

    @Suppress("DEPRECATION")
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        if (inFlightCount.get() == 0 && level >= ComponentCallbacks2.TRIM_MEMORY_RUNNING_LOW) {
            workerHandler.post {
                if (inFlightCount.get() != 0) return@post
                backend.unload()
                mainHandler.post {
                    if (inFlightCount.get() == 0) exitForeground()
                }
            }
        }
    }

    override fun onDestroy() {
        mainHandler.removeCallbacks(idleUnloadRunnable)
        try {
            backend.unload()
        } catch (_: Throwable) {
        }
        exitForeground()
        workerThread.quitSafely()
        super.onDestroy()
    }

    companion object {
        const val CHANNEL_ID = "tux_local_llm"
        const val NOTIF_ID = 4200
    }
}
