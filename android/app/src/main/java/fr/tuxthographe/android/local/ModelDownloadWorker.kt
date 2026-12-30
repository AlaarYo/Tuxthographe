package fr.tuxthographe.android.local

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkInfo
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import fr.tuxthographe.android.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Worker de téléchargement en arrière-plan (`WorkManager` + `ForegroundService(dataSync)`).
 * - Ne se fait jamais tuer écran verrouillé
 * - Reprise automatique sur coupure Wi-Fi si `NetworkType.UNMETERED`
 * - Boutons Pause / Annuler dans la notification Android
 */
class ModelDownloadWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    private val core = ModelDownloadCore()

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val modelId = inputData.getString(KEY_MODEL_ID).orEmpty()
        val targetDirPath = inputData.getString(KEY_TARGET_DIR).orEmpty()
        val allowMetered = inputData.getBoolean(KEY_ALLOW_METERED, false)
        val catalog = LocalModelCatalog.loadFromAssets(applicationContext)
        val entry = LocalModelCatalog.findById(catalog, modelId)
            ?: return@withContext Result.failure(Data.Builder().putString(KEY_ERROR, "Modèle introuvable : $modelId").build())
        val modelsDir = ModelStorageManager.resolveActiveModelsDir(applicationContext, targetDirPath)

        ensureChannel(applicationContext)
        val notifId = notifIdFor(modelId)
        val pauseFlag = ModelDownloadFlags.getOrCreatePauseFlag(modelId)
        val cancelFlag = ModelDownloadFlags.getOrCreateCancelFlag(modelId)
        pauseFlag.set(false)
        cancelFlag.set(false)

        try {
            setForeground(createForegroundInfo(notifId, entry.name, 0, "Préparation…", modelId))
        } catch (ce: CancellationException) {
            throw ce
        } catch (_: Exception) {
            // Android 12+ peut refuser startForeground lors d'une reprise arrière-plan : le téléchargement continue.
        }

        return@withContext try {
            val file = core.downloadModel(
                entry = entry,
                modelsDir = modelsDir,
                isPaused = { pauseFlag.get() || isStopped },
                isCancelled = { cancelFlag.get() },
                onProgress = { progress ->
                    val statusText = when (progress.status) {
                        DownloadProgress.STATUS_VERIFYING -> "Vérification d'intégrité…"
                        DownloadProgress.STATUS_EXTRACTING -> "Installation…"
                        else -> {
                            val speedTxt = if (progress.speedBytesPerSec > 0L) {
                                " · ${ModelStorageManager.formatBytes(progress.speedBytesPerSec)}/s"
                            } else {
                                ""
                            }
                            "${progress.percent} %$speedTxt"
                        }
                    }
                    setProgressAsync(
                        Data.Builder()
                            .putString(KEY_MODEL_ID, modelId)
                            .putInt(KEY_PERCENT, progress.percent)
                            .putLong(KEY_DOWNLOADED, progress.bytesDownloaded)
                            .putLong(KEY_TOTAL, progress.totalBytes)
                            .putLong(KEY_SPEED, progress.speedBytesPerSec)
                            .putLong(KEY_ETA, progress.etaSeconds)
                            .putString(KEY_STATUS, progress.status)
                            .build()
                    )
                    updateNotification(notifId, entry.name, progress.percent, statusText, modelId)
                },
            )
            // En cas de perte du Wi-Fi en cours de route (mode Wi-Fi seul), on ne notifie pas d'échec
            @Suppress("UNUSED_VARIABLE")
            val _ignore = allowMetered
            showDoneNotification(notifId + 1, entry.name)
            ModelDownloadFlags.clear(modelId)
            Result.success(
                Data.Builder()
                    .putString(KEY_MODEL_ID, modelId)
                    .putString(KEY_RESULT_PATH, file.absolutePath)
                    .putString(KEY_STATUS, DownloadProgress.STATUS_DONE)
                    .build()
            )
        } catch (_: DownloadCancelledException) {
            ModelDownloadFlags.clear(modelId)
            cancelNotification(notifId)
            Result.failure(
                Data.Builder()
                    .putString(KEY_MODEL_ID, modelId)
                    .putString(KEY_STATUS, DownloadProgress.STATUS_CANCELLED)
                    .build()
            )
        } catch (_: DownloadPausedException) {
            ModelDownloadFlags.clear(modelId)
            cancelNotification(notifId)
            Result.success(
                Data.Builder()
                    .putString(KEY_MODEL_ID, modelId)
                    .putString(KEY_STATUS, DownloadProgress.STATUS_PAUSED)
                    .build()
            )
        } catch (ce: CancellationException) {
            ModelDownloadFlags.clear(modelId)
            cancelNotification(notifId)
            throw ce
        } catch (exc: Exception) {
            val isTransient = exc !is InsufficientStorageException && exc !is IntegrityCheckException && exc !is SecurityException
            if (isTransient && runAttemptCount < 5) {
                Result.retry()
            } else {
                ModelDownloadFlags.clear(modelId)
                showErrorNotification(notifId + 1, entry.name, exc.message.orEmpty())
                Result.failure(
                    Data.Builder()
                        .putString(KEY_MODEL_ID, modelId)
                        .putString(KEY_STATUS, DownloadProgress.STATUS_ERROR)
                        .putString(KEY_ERROR, exc.message.orEmpty().ifBlank { "Échec du téléchargement." })
                        .build()
                )
            }
        }
    }

    private fun createForegroundInfo(
        notifId: Int,
        title: String,
        percent: Int,
        subtitle: String,
        modelId: String,
    ): ForegroundInfo {
        val notif = buildProgressNotification(title, percent, subtitle, modelId)
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            ForegroundInfo(notifId, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            ForegroundInfo(notifId, notif)
        }
    }

    private fun buildProgressNotification(
        title: String,
        percent: Int,
        subtitle: String,
        modelId: String,
    ): Notification {
        val pauseIntent = Intent(applicationContext, DownloadActionReceiver::class.java).apply {
            action = DownloadActionReceiver.ACTION_PAUSE
            putExtra(KEY_MODEL_ID, modelId)
        }
        val cancelIntent = Intent(applicationContext, DownloadActionReceiver::class.java).apply {
            action = DownloadActionReceiver.ACTION_CANCEL
            putExtra(KEY_MODEL_ID, modelId)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        val pausePi = PendingIntent.getBroadcast(applicationContext, (modelId.hashCode() * 2), pauseIntent, flags)
        val cancelPi = PendingIntent.getBroadcast(applicationContext, (modelId.hashCode() * 2 + 1), cancelIntent, flags)

        return NotificationCompat.Builder(applicationContext, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_tux_professor)
            .setContentTitle("Téléchargement : $title")
            .setContentText(subtitle)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setProgress(100, percent.coerceIn(0, 100), percent <= 0)
            .addAction(0, "Pause", pausePi)
            .addAction(0, "Annuler", cancelPi)
            .build()
    }

    private fun updateNotification(notifId: Int, title: String, percent: Int, subtitle: String, modelId: String) {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        nm.notify(notifId, buildProgressNotification(title, percent, subtitle, modelId))
    }

    private fun cancelNotification(notifId: Int) {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        nm.cancel(notifId)
    }

    private fun showDoneNotification(notifId: Int, title: String) {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        val notif = NotificationCompat.Builder(applicationContext, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_tux_professor)
            .setContentTitle("Prêt à l'emploi ✓")
            .setContentText("$title est installé et utilisable hors-ligne.")
            .setAutoCancel(true)
            .build()
        nm.notify(notifId, notif)
    }

    private fun showErrorNotification(notifId: Int, title: String, error: String) {
        val nm = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
        val notif = NotificationCompat.Builder(applicationContext, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_tux_professor)
            .setContentTitle("Téléchargement interrompu")
            .setContentText("$title : ${error.take(100)}")
            .setAutoCancel(true)
            .build()
        nm.notify(notifId, notif)
    }

    companion object {
        const val CHANNEL_ID = "tux_downloads"
        const val KEY_MODEL_ID = "model_id"
        const val KEY_TARGET_DIR = "target_dir"
        const val KEY_ALLOW_METERED = "allow_metered"
        const val KEY_PERCENT = "percent"
        const val KEY_DOWNLOADED = "downloaded"
        const val KEY_TOTAL = "total"
        const val KEY_SPEED = "speed"
        const val KEY_ETA = "eta"
        const val KEY_STATUS = "status"
        const val KEY_ERROR = "error"
        const val KEY_RESULT_PATH = "result_path"

        fun uniqueWorkName(modelId: String): String = "tux_dl_$modelId"

        fun notifIdFor(modelId: String): Int = 5000 + ((modelId.hashCode() and 0x7FFF) % 500) * 2

        fun ensureChannel(context: Context) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
                if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                    val channel = NotificationChannel(
                        CHANNEL_ID,
                        "Téléchargements hors-ligne",
                        NotificationManager.IMPORTANCE_LOW,
                    ).apply {
                        description = "Progression des téléchargements de correction hors-ligne Tuxthographe."
                    }
                    nm.createNotificationChannel(channel)
                }
            }
        }
    }
}

object ModelDownloadFlags {
    private val pauseFlags = ConcurrentHashMap<String, AtomicBoolean>()
    private val cancelFlags = ConcurrentHashMap<String, AtomicBoolean>()

    fun getOrCreatePauseFlag(modelId: String): AtomicBoolean =
        pauseFlags.getOrPut(modelId) { AtomicBoolean(false) }

    fun getOrCreateCancelFlag(modelId: String): AtomicBoolean =
        cancelFlags.getOrPut(modelId) { AtomicBoolean(false) }

    fun requestPause(modelId: String) {
        getOrCreatePauseFlag(modelId).set(true)
    }

    fun requestCancel(modelId: String) {
        getOrCreateCancelFlag(modelId).set(true)
    }

    fun clear(modelId: String) {
        pauseFlags.remove(modelId)
        cancelFlags.remove(modelId)
    }
}

object ModelDownloadScheduler {
    fun enqueue(
        context: Context,
        entry: LocalModelEntry,
        targetDir: File,
        allowMetered: Boolean,
    ) {
        val networkType = if (allowMetered) NetworkType.CONNECTED else NetworkType.UNMETERED
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(networkType)
            .build()
        val data = Data.Builder()
            .putString(ModelDownloadWorker.KEY_MODEL_ID, entry.id)
            .putString(ModelDownloadWorker.KEY_TARGET_DIR, targetDir.absolutePath)
            .putBoolean(ModelDownloadWorker.KEY_ALLOW_METERED, allowMetered)
            .build()
        val req = OneTimeWorkRequestBuilder<ModelDownloadWorker>()
            .setConstraints(constraints)
            .setInputData(data)
            .addTag(ModelDownloadWorker.uniqueWorkName(entry.id))
            .build()
        WorkManager.getInstance(context)
            .enqueueUniqueWork(ModelDownloadWorker.uniqueWorkName(entry.id), ExistingWorkPolicy.REPLACE, req)
    }

    fun pause(context: Context, modelId: String) {
        ModelDownloadFlags.requestPause(modelId)
        WorkManager.getInstance(context).cancelUniqueWork(ModelDownloadWorker.uniqueWorkName(modelId))
    }

    fun cancel(context: Context, entry: LocalModelEntry, modelsDir: File) {
        ModelDownloadFlags.requestCancel(entry.id)
        WorkManager.getInstance(context).cancelUniqueWork(ModelDownloadWorker.uniqueWorkName(entry.id))
        File(modelsDir, "${entry.filename}.part").delete()
    }

    fun observeDownload(context: Context, modelId: String): Flow<List<WorkInfo>> {
        return WorkManager.getInstance(context)
            .getWorkInfosForUniqueWorkFlow(ModelDownloadWorker.uniqueWorkName(modelId))
    }
}
