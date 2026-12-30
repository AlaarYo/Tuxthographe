package fr.tuxthographe.android.local

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import fr.tuxthographe.android.TuxApplication

/**
 * Gère les boutons Pause / Annuler depuis la notification de téléchargement `WorkManager`.
 */
class DownloadActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val modelId = intent?.getStringExtra(ModelDownloadWorker.KEY_MODEL_ID).orEmpty()
        if (modelId.isBlank()) return
        when (intent?.action) {
            ACTION_PAUSE -> ModelDownloadScheduler.pause(context, modelId)
            ACTION_CANCEL -> {
                val app = context.applicationContext as? TuxApplication
                val cfg = app?.configRepo?.loadConfig()
                val modelsDir = ModelStorageManager.resolveActiveModelsDir(context, cfg?.localModelsDir.orEmpty())
                val entry = LocalModelCatalog.findById(LocalModelCatalog.loadFromAssets(context), modelId)
                if (entry != null) {
                    ModelDownloadScheduler.cancel(context, entry, modelsDir)
                } else {
                    ModelDownloadFlags.requestCancel(modelId)
                }
            }
        }
    }

    companion object {
        const val ACTION_PAUSE = "fr.tuxthographe.android.action.DOWNLOAD_PAUSE"
        const val ACTION_CANCEL = "fr.tuxthographe.android.action.DOWNLOAD_CANCEL"
    }
}
