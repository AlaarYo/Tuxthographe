package fr.tuxthographe.android.local

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.os.DeadObjectException
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Message
import android.os.Messenger
import android.os.RemoteException
import fr.tuxthographe.android.local.LocalLlmProtocol.toBundle
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong

/**
 * Interface IPC testable en JUnit (sans dépendre d'un vrai process Android `:llm`).
 */
interface LocalLlmClient {
    suspend fun infer(request: LocalLlmRequest, timeoutMs: Long = 60_000L): LocalLlmResponse
    fun unload()
    fun isProcessAlive(): Boolean
}

/**
 * Client IPC résilient vers `LocalLlmService` (`android:process=":llm"`).
 * - Si `:llm` est tué par Android (Low Memory Killer / crash natif / `DeadObjectException`),
 *   toutes les requêtes en attente sont résolues immédiatement en `TUX-LOC-OOM` sans planter
 *   `MainActivity` ni `TuxQuickImeService`.
 */
class AndroidLocalLlmIpcClient(
    private val context: Context,
) : LocalLlmClient {

    private val seq = AtomicLong(1L)
    private val pending = ConcurrentHashMap<Long, CompletableDeferred<LocalLlmResponse>>()
    private val mainHandler = Handler(Looper.getMainLooper())

    private val replyMessenger = Messenger(
        Handler(Looper.getMainLooper()) { msg ->
            if (msg.what == LocalLlmProtocol.MSG_INFER_RESPONSE) {
                val resp = LocalLlmProtocol.responseFromBundle(msg.data)
                pending.remove(resp.requestId)?.complete(resp)
            }
            true
        }
    )

    private val bindLock = Any()

    @Volatile
    private var serviceMessenger: Messenger? = null

    @Volatile
    private var bound = false

    @Volatile
    private var bindRequested = false

    @Volatile
    private var connectDeferred: CompletableDeferred<Boolean>? = null

    private val deathRecipient = IBinder.DeathRecipient {
        handleRemoteDeath("Le processus IA local a été arrêté par le système (mémoire insuffisante).")
    }

    private val connection = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName?, service: IBinder?) {
            try {
                service?.linkToDeath(deathRecipient, 0)
            } catch (_: Throwable) {
            }
            val messenger = service?.let { Messenger(it) }
            val waiter: CompletableDeferred<Boolean>?
            synchronized(bindLock) {
                serviceMessenger = messenger
                bound = messenger != null
                waiter = connectDeferred
                connectDeferred = null
            }
            waiter?.complete(messenger != null)
        }

        override fun onServiceDisconnected(name: ComponentName?) {
            handleRemoteDeath("Le processus IA local s'est interrompu brutalement.")
        }

        override fun onBindingDied(name: ComponentName?) {
            handleRemoteDeath("Connexion perdue avec le processus IA local.")
            safeUnbind()
        }
    }

    private fun handleRemoteDeath(reason: String) {
        val waiter: CompletableDeferred<Boolean>?
        synchronized(bindLock) {
            serviceMessenger = null
            bound = false
            waiter = connectDeferred
            connectDeferred = null
        }
        waiter?.complete(false)
        failAllPending("TUX-LOC-OOM", reason)
    }

    private fun failAllPending(errorCode: String, message: String) {
        val entries = pending.entries.toList()
        entries.forEach { (id, deferred) ->
            if (pending.remove(id, deferred)) {
                deferred.complete(
                    LocalLlmResponse(
                        requestId = id,
                        ok = false,
                        errorCode = errorCode,
                        errorMessage = message,
                    )
                )
            }
        }
    }

    private suspend fun ensureBound(): Boolean {
        if (serviceMessenger != null && bound) return true
        val existing: CompletableDeferred<Boolean>?
        val created: CompletableDeferred<Boolean>?
        synchronized(bindLock) {
            if (serviceMessenger != null && bound) return true
            val cur = connectDeferred
            if (cur != null) {
                existing = cur
                created = null
            } else {
                val fresh = CompletableDeferred<Boolean>()
                connectDeferred = fresh
                bindRequested = true
                existing = null
                created = fresh
            }
        }
        if (existing != null) {
            return withTimeoutOrNull(8_000L) { existing.await() } == true
        }
        val deferred = created!!
        mainHandler.post {
            val stillNeeded = synchronized(bindLock) { connectDeferred === deferred }
            if (!stillNeeded) return@post
            try {
                val intent = Intent(context, LocalLlmService::class.java)
                val ok = context.bindService(intent, connection, Context.BIND_AUTO_CREATE)
                if (!ok) {
                    synchronized(bindLock) {
                        bindRequested = false
                        if (connectDeferred === deferred) connectDeferred = null
                    }
                    deferred.complete(false)
                }
            } catch (_: Throwable) {
                synchronized(bindLock) {
                    bindRequested = false
                    if (connectDeferred === deferred) connectDeferred = null
                }
                deferred.complete(false)
            }
        }
        val connected = withTimeoutOrNull(8_000L) { deferred.await() }
        if (connected == null) {
            synchronized(bindLock) {
                if (connectDeferred === deferred) connectDeferred = null
            }
            safeUnbind()
            return false
        }
        return connected
    }

    override suspend fun infer(request: LocalLlmRequest, timeoutMs: Long): LocalLlmResponse {
        val reqId = if (request.requestId > 0L) request.requestId else seq.getAndIncrement()
        val stamped = request.copy(requestId = reqId)
        if (!ensureBound()) {
            return LocalLlmResponse(
                requestId = reqId,
                ok = false,
                modelId = stamped.modelId,
                errorCode = "TUX-LOC-UNAVAIL",
                errorMessage = "Impossible de démarrer le processus IA local.",
            )
        }
        val target = serviceMessenger ?: return LocalLlmResponse(
            requestId = reqId,
            ok = false,
            modelId = stamped.modelId,
            errorCode = "TUX-LOC-OOM",
            errorMessage = "Le processus IA local n'est plus disponible.",
        )

        val deferred = CompletableDeferred<LocalLlmResponse>()
        pending[reqId] = deferred
        try {
            val msg = Message.obtain(null, LocalLlmProtocol.MSG_INFER_REQUEST).apply {
                data = stamped.toBundle()
                replyTo = replyMessenger
            }
            target.send(msg)
        } catch (_: DeadObjectException) {
            pending.remove(reqId)
            handleRemoteDeath("Le moteur IA local a été arrêté faute de mémoire.")
            return LocalLlmResponse(
                requestId = reqId,
                ok = false,
                modelId = stamped.modelId,
                errorCode = "TUX-LOC-OOM",
                errorMessage = "Mémoire insuffisante : le moteur IA local a été arrêté proprement.",
            )
        } catch (exc: RemoteException) {
            pending.remove(reqId)
            return LocalLlmResponse(
                requestId = reqId,
                ok = false,
                modelId = stamped.modelId,
                errorCode = "TUX-LOC-UNAVAIL",
                errorMessage = exc.message.orEmpty().ifBlank { "Communication locale interrompue." },
            )
        }

        val result = try {
            withTimeoutOrNull(timeoutMs) { deferred.await() }
        } finally {
            pending.remove(reqId)
        }
        if (result == null) {
            return LocalLlmResponse(
                requestId = reqId,
                ok = false,
                modelId = stamped.modelId,
                errorCode = "TUX-API-TIMEOUT",
                errorMessage = "Le moteur IA local a mis trop de temps à répondre.",
            )
        }
        return result
    }

    override fun unload() {
        val target = serviceMessenger ?: return
        try {
            target.send(Message.obtain(null, LocalLlmProtocol.MSG_UNLOAD))
        } catch (_: Throwable) {
            handleRemoteDeath("Déchargement forcé après interruption du processus local.")
        }
    }

    override fun isProcessAlive(): Boolean = serviceMessenger != null && bound

    private fun safeUnbind() {
        val shouldUnbind: Boolean
        synchronized(bindLock) {
            shouldUnbind = bindRequested || bound
            bindRequested = false
            bound = false
            serviceMessenger = null
        }
        if (!shouldUnbind) return
        try {
            context.unbindService(connection)
        } catch (_: Throwable) {
        }
    }
}
