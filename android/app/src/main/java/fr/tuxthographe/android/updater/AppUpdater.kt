package fr.tuxthographe.android.updater

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import fr.tuxthographe.android.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.URI
import java.util.concurrent.TimeUnit

data class ReleaseInfo(
    val source: String,
    val versionName: String,
    val versionCode: Int,
    val apkUrl: String,
    val changelog: String = "",
    val builtAt: String = "",
    val isUpdateAvailable: Boolean = false,
)

class AppUpdater(
    private val context: Context,
    private val httpClient: OkHttpClient = defaultHttpClient,
) {
    suspend fun checkLanManifest(manifestUrl: String): Result<ReleaseInfo> = withContext(Dispatchers.IO) {
        try {
            val cleanUrl = manifestUrl.trim()
            if (cleanUrl.isEmpty()) {
                return@withContext Result.failure(IllegalArgumentException("URL du serveur Wi-Fi vide."))
            }
            val req = Request.Builder().url(cleanUrl).get().build()
            val resp = httpClient.newCall(req).execute()
            val code = resp.code
            val body = resp.use { it.body?.string().orEmpty() }
            if (code >= 400) {
                return@withContext Result.failure(RuntimeException("Serveur Wi-Fi HTTP $code"))
            }
            val info = parseLanManifest(
                manifestUrl = cleanUrl,
                json = body,
                currentVersionCode = BuildConfig.VERSION_CODE,
                currentVersionName = BuildConfig.VERSION_NAME,
            )
            Result.success(info)
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    suspend fun checkGitHubReleases(
        repo: String,
        preferBulleEdition: Boolean = BuildConfig.HAS_BUBBLE,
    ): Result<ReleaseInfo> = withContext(Dispatchers.IO) {
        try {
            val cleanRepo = repo.trim().trim('/')
            if (!cleanRepo.contains('/')) {
                return@withContext Result.failure(IllegalArgumentException("Format de dépôt attendu : propriétaire/dépôt"))
            }
            val req = Request.Builder()
                .url("https://api.github.com/repos/$cleanRepo/releases?per_page=10")
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", "Tuxthographe-Android/${BuildConfig.VERSION_NAME}")
                .get()
                .build()
            val resp = httpClient.newCall(req).execute()
            val code = resp.code
            val body = resp.use { it.body?.string().orEmpty() }
            if (code >= 400) {
                return@withContext Result.failure(RuntimeException("GitHub API HTTP $code"))
            }
            val info = parseGitHubReleases(
                json = body,
                currentVersionCode = BuildConfig.VERSION_CODE,
                currentVersionName = BuildConfig.VERSION_NAME,
                preferBulleEdition = preferBulleEdition,
            ) ?: return@withContext Result.failure(RuntimeException("Aucune release contenant un fichier .apk trouvée sur $cleanRepo."))
            Result.success(info)
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    suspend fun downloadApk(
        apkUrl: String,
        onProgress: (Int) -> Unit,
    ): Result<File> = withContext(Dispatchers.IO) {
        try {
            val updatesDir = File(context.cacheDir, "updates").apply { mkdirs() }
            val apkFile = File(updatesDir, "tuxthographe-update.apk")
            if (apkFile.exists()) apkFile.delete()

            val req = Request.Builder()
                .url(apkUrl)
                .header("User-Agent", "Tuxthographe-Android/${BuildConfig.VERSION_NAME}")
                .get()
                .build()
            val resp = httpClient.newCall(req).execute()
            if (resp.code >= 400) {
                val code = resp.code
                resp.close()
                return@withContext Result.failure(RuntimeException("Téléchargement APK impossible (HTTP $code)"))
            }
            resp.use { r ->
                val body = r.body ?: return@withContext Result.failure(RuntimeException("Réponse APK vide."))
                val total = body.contentLength()
                var downloaded = 0L
                val buf = ByteArray(16 * 1024)
                body.byteStream().use { input ->
                    apkFile.outputStream().use { output ->
                        while (true) {
                            val read = input.read(buf)
                            if (read <= 0) break
                            output.write(buf, 0, read)
                            downloaded += read
                            if (total > 0) {
                                onProgress(((downloaded * 100L) / total).toInt().coerceIn(0, 100))
                            }
                        }
                    }
                }
            }
            onProgress(100)
            Result.success(apkFile)
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    /**
     * Retourne `true` si l'installateur système a été ouvert,
     * `false` si l'utilisateur doit d'abord autoriser les sources inconnues.
     */
    fun triggerInstall(apkFile: File): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !context.packageManager.canRequestPackageInstalls()) {
            val settingsIntent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES).apply {
                data = Uri.parse("package:${context.packageName}")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(settingsIntent)
            return false
        }
        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile,
        )
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(installIntent)
        return true
    }

    companion object {
        private val VERSION_CODE_RE = Regex("versionCode\\s*[:=]\\s*(\\d+)", RegexOption.IGNORE_CASE)

        val defaultHttpClient: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(60, TimeUnit.SECONDS)
                .followRedirects(true)
                .build()
        }

        fun resolveUrl(baseUrl: String, candidate: String): String {
            return if (candidate.startsWith("http://", true) || candidate.startsWith("https://", true)) {
                candidate
            } else {
                URI(baseUrl).resolve(candidate).toString()
            }
        }

        fun isUpdateAvailable(
            remoteVersionCode: Int,
            remoteVersionName: String,
            currentVersionCode: Int,
            currentVersionName: String,
        ): Boolean {
            if (remoteVersionCode > 0) {
                return remoteVersionCode > currentVersionCode
            }
            val cleanRemote = remoteVersionName.trim().removePrefix("android-").removePrefix("v")
            val cleanCurrent = currentVersionName.trim().removePrefix("android-").removePrefix("v")
            return cleanRemote.isNotEmpty() && cleanRemote != cleanCurrent
        }

        fun parseLanManifest(
            manifestUrl: String,
            json: String,
            currentVersionCode: Int,
            currentVersionName: String,
        ): ReleaseInfo {
            val obj = JSONObject(json)
            val versionCode = obj.optInt("versionCode", 0)
            val versionName = obj.optString("versionName", "inconnue")
            val rawApkUrl = obj.optString("apkUrl", "tuxthographe-android.apk")
            val resolvedApkUrl = resolveUrl(manifestUrl, rawApkUrl)
            val changelog = obj.optString("changelog", "")
            val builtAt = obj.optString("builtAt", "")
            return ReleaseInfo(
                source = "Wi-Fi local",
                versionName = versionName,
                versionCode = versionCode,
                apkUrl = resolvedApkUrl,
                changelog = changelog,
                builtAt = builtAt,
                isUpdateAvailable = isUpdateAvailable(versionCode, versionName, currentVersionCode, currentVersionName),
            )
        }

        fun parseGitHubReleases(
            json: String,
            currentVersionCode: Int,
            currentVersionName: String,
            preferBulleEdition: Boolean = false,
        ): ReleaseInfo? {
            val arr = JSONArray(json)
            for (i in 0 until arr.length()) {
                val rel = arr.optJSONObject(i) ?: continue
                if (rel.optBoolean("draft", false)) continue
                val assets = rel.optJSONArray("assets") ?: continue
                val apkAssets = mutableListOf<Pair<String, String>>()
                for (j in 0 until assets.length()) {
                    val asset = assets.optJSONObject(j) ?: continue
                    val name = asset.optString("name", "")
                    val url = asset.optString("browser_download_url", "")
                    if (name.endsWith(".apk", ignoreCase = true) && url.isNotBlank()) {
                        apkAssets.add(name to url)
                    }
                }
                if (apkAssets.isEmpty()) continue
                val chosen = if (preferBulleEdition) {
                    apkAssets.firstOrNull { it.first.contains("bulle", ignoreCase = true) }
                        ?: apkAssets.first()
                } else {
                    apkAssets.firstOrNull { !it.first.contains("bulle", ignoreCase = true) }
                        ?: apkAssets.first()
                }
                val apkUrl = chosen.second
                val tag = rel.optString("tag_name", "").ifBlank { rel.optString("name", "release") }
                val body = rel.optString("body", "")
                val published = rel.optString("published_at", "")
                val codeMatch = VERSION_CODE_RE.find(body)?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 0
                return ReleaseInfo(
                    source = "GitHub Releases",
                    versionName = tag,
                    versionCode = codeMatch,
                    apkUrl = apkUrl,
                    changelog = body.take(800),
                    builtAt = published,
                    isUpdateAvailable = isUpdateAvailable(codeMatch, tag, currentVersionCode, currentVersionName),
                )
            }
            return null
        }
    }
}
