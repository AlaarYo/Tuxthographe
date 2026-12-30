package fr.tuxthographe.android.core

import org.json.JSONObject
import java.io.File

/**
 * Garde-fou global de crash écrivant atomiquement `last_crash.json` (schéma v2 sanitisé, 100 % anonyme).
 * Ne conserve ni texte rédigé, ni clé API, ni prénom/contact (`Q4.1`).
 */
class CrashGuard(
    private val storageDir: File,
    private val appVersion: String,
    private val platformSlug: String = "android",
    private val osDetail: String = "Android",
    private val breadcrumbs: BreadcrumbRecorder = BreadcrumbRecorder(),
    private val secretsProvider: () -> Collection<String> = { emptyList() },
) {
    private var previousHandler: Thread.UncaughtExceptionHandler? = null
    private var installed = false

    val crashFile: File
        get() = File(storageDir, CRASH_FILE_NAME)

    fun install() {
        if (installed) return
        previousHandler = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            try {
                writeCrash(throwable, threadName = thread.name)
            } catch (_: Throwable) {
                // Never mask original crash
            }
            previousHandler?.uncaughtException(thread, throwable)
        }
        installed = true
    }

    fun writeCrash(throwable: Throwable, threadName: String = "main"): File {
        val secrets = try {
            secretsProvider()
        } catch (_: Throwable) {
            emptyList()
        }
        val stack = buildStacktrace(throwable)
        val desc = ErrorCatalog.classifyException(throwable)
        val summary = "Crash (${throwable.javaClass.simpleName}) sur $threadName : ${throwable.message.orEmpty().take(300)}"
        val payload = BugReporter.buildV2Payload(
            appVersion = appVersion,
            platformSlug = platformSlug,
            osDetail = osDetail,
            reportType = "crash",
            severity = "bloquant",
            area = if (threadName.contains("ime", ignoreCase = true)) "ime" else "ui",
            errorCode = desc.code,
            summary = summary,
            stacktrace = stack,
            breadcrumbs = breadcrumbs.snapshot(),
            triggerSource = "crash_guard",
            extraSecrets = secrets,
        )
        storageDir.mkdirs()
        val tmp = File(storageDir, "$CRASH_FILE_NAME.tmp")
        tmp.writeText(payload.toString(2), Charsets.UTF_8)
        if (!tmp.renameTo(crashFile)) {
            crashFile.writeText(payload.toString(2), Charsets.UTF_8)
            tmp.delete()
        }
        return crashFile
    }

    fun hasPendingCrash(): Boolean = crashFile.exists() && crashFile.length() > 2L

    fun readPendingCrash(): JSONObject? {
        if (!hasPendingCrash()) return null
        return try {
            JSONObject(crashFile.readText(Charsets.UTF_8))
        } catch (_: Exception) {
            null
        }
    }

    fun dismissPendingCrash() {
        try {
            if (crashFile.exists()) crashFile.delete()
        } catch (_: Exception) {
        }
    }

    private fun buildStacktrace(throwable: Throwable): String {
        val sw = java.io.StringWriter()
        throwable.printStackTrace(java.io.PrintWriter(sw))
        return sw.toString()
    }

    companion object {
        const val CRASH_FILE_NAME = "last_crash.json"
    }
}
