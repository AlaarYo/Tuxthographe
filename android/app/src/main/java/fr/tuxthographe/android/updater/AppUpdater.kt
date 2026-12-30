package fr.tuxthographe.android.updater

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import fr.tuxthographe.android.BuildConfig
import fr.tuxthographe.android.core.PrivacyBlacklist
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

data class ReleaseInfo(
    val source: String,
    val versionName: String,
    val versionCode: Int,
    val apkUrl: String,
    val changelog: String = "",
    val builtAt: String = "",
    val isUpdateAvailable: Boolean = false,
    val sha256Expected: String = "",
    val sha256SumsUrl: String = "",
    val apkAssetName: String = "",
    val isPrerelease: Boolean = false,
    val notModified: Boolean = false,
)

class AppUpdater(
    private val context: Context,
    private val httpClient: OkHttpClient = defaultHttpClient,
    private val silentHttpClient: OkHttpClient = defaultSilentHttpClient,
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
        } catch (ce: CancellationException) {
            throw ce
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    suspend fun checkGitHubReleases(
        repo: String,
        preferBulleEdition: Boolean = BuildConfig.HAS_BUBBLE,
        includePrereleases: Boolean = false,
        ignoredVersion: String = "",
    ): Result<ReleaseInfo> = withContext(Dispatchers.IO) {
        try {
            val cleanRepo = repo.trim().trim('/')
            if (!cleanRepo.contains('/')) {
                return@withContext Result.failure(IllegalArgumentException("Format de dépôt attendu : propriétaire/dépôt"))
            }
            val req = Request.Builder()
                .url("https://api.github.com/repos/$cleanRepo/releases?per_page=15")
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
                includePrereleases = includePrereleases,
                ignoredVersion = ignoredVersion,
            ) ?: return@withContext Result.failure(RuntimeException("Aucune release contenant un fichier .apk trouvée sur $cleanRepo."))
            Result.success(info)
        } catch (ce: CancellationException) {
            throw ce
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    /**
     * Vérification silencieuse au démarrage : timeout court (4 s), cache `ETag` (`304 Not Modified`),
     * garde anti-rafale (300 s) isolée par `repo + includePrereleases`. Retourne `null` hors-ligne ou erreur.
     */
    suspend fun checkGitHubReleasesSilent(
        repo: String,
        preferBulleEdition: Boolean = BuildConfig.HAS_BUBBLE,
        includePrereleases: Boolean = false,
        ignoredVersion: String = "",
        force: Boolean = false,
        apiBaseUrl: String = "https://api.github.com",
    ): ReleaseInfo? = withContext(Dispatchers.IO) {
        try {
            val cleanRepo = repo.trim().trim('/')
            if (!cleanRepo.contains('/')) return@withContext null
            val cachePrefs = context.getSharedPreferences(UPDATE_CACHE_PREFS, Context.MODE_PRIVATE)
            val cacheScope = "${cleanRepo.lowercase()}|beta=$includePrereleases"
            val lastCheckMs = cachePrefs.getLong("last_check_$cacheScope", 0L)
            val nowMs = System.currentTimeMillis()
            if (!force && lastCheckMs > 0L && (nowMs - lastCheckMs) < ANTI_BURST_INTERVAL_MS) {
                return@withContext null
            }
            val etag = cachePrefs.getString("etag_$cacheScope", null).orEmpty()
            val url = "${apiBaseUrl.trimEnd('/')}/repos/$cleanRepo/releases?per_page=15"
            val reqBuilder = Request.Builder()
                .url(url)
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", "Tuxthographe-Android/${BuildConfig.VERSION_NAME}")
                .get()
            if (etag.isNotEmpty()) {
                reqBuilder.header("If-None-Match", etag)
            }
            val resp = silentHttpClient.newCall(reqBuilder.build()).execute()
            val code = resp.code
            val newEtag = resp.header("ETag").orEmpty()
            if (code == 304) {
                resp.close()
                cachePrefs.edit().putLong("last_check_$cacheScope", nowMs).apply()
                val cachedBody = cachePrefs.getString("body_$cacheScope", null).orEmpty()
                if (cachedBody.isEmpty()) return@withContext null
                val info = parseGitHubReleases(
                    json = cachedBody,
                    currentVersionCode = BuildConfig.VERSION_CODE,
                    currentVersionName = BuildConfig.VERSION_NAME,
                    preferBulleEdition = preferBulleEdition,
                    includePrereleases = includePrereleases,
                    ignoredVersion = ignoredVersion,
                ) ?: return@withContext null
                return@withContext if (info.isUpdateAvailable) info else null
            }
            val body = resp.use { it.body?.string().orEmpty() }
            if (code != 200) return@withContext null

            cachePrefs.edit().apply {
                putLong("last_check_$cacheScope", nowMs)
                if (newEtag.isNotEmpty()) putString("etag_$cacheScope", newEtag)
                putString("body_$cacheScope", body)
            }.apply()

            val info = parseGitHubReleases(
                json = body,
                currentVersionCode = BuildConfig.VERSION_CODE,
                currentVersionName = BuildConfig.VERSION_NAME,
                preferBulleEdition = preferBulleEdition,
                includePrereleases = includePrereleases,
                ignoredVersion = ignoredVersion,
            ) ?: return@withContext null
            if (info.isUpdateAvailable) info else null
        } catch (ce: CancellationException) {
            throw ce
        } catch (_: Exception) {
            null
        }
    }

    suspend fun downloadApk(
        apkUrl: String,
        expectedSha256: String = "",
        sha256SumsUrl: String = "",
        apkAssetName: String = "",
        onProgress: (Int) -> Unit,
    ): Result<File> = withContext(Dispatchers.IO) {
        try {
            var resolvedSha = expectedSha256.trim().lowercase()
            if (resolvedSha.isEmpty() && sha256SumsUrl.isNotBlank() && apkAssetName.isNotBlank()) {
                resolvedSha = fetchExpectedSha256(sha256SumsUrl, apkAssetName)
                if (resolvedSha.isEmpty()) {
                    return@withContext Result.failure(
                        SecurityException("Impossible de vérifier l'empreinte SHA-256 de la release.")
                    )
                }
            }
            if (resolvedSha.isEmpty() && !PrivacyBlacklist.isLocalOpenAiUrl(apkUrl)) {
                return@withContext Result.failure(
                    SecurityException("Empreinte SHA-256 absente : téléchargement distant refusé par sécurité.")
                )
            }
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
                            currentCoroutineContext().ensureActive()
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
            if (resolvedSha.isNotEmpty()) {
                if (!verifyFileSha256(apkFile, resolvedSha)) {
                    apkFile.delete()
                    return@withContext Result.failure(
                        SecurityException("Vérification SHA-256 échouée — fichier supprimé par sécurité.")
                    )
                }
            }
            onProgress(100)
            Result.success(apkFile)
        } catch (ce: CancellationException) {
            throw ce
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }

    private fun fetchExpectedSha256(sumsUrl: String, assetName: String): String {
        return try {
            val req = Request.Builder()
                .url(sumsUrl)
                .header("User-Agent", "Tuxthographe-Android/${BuildConfig.VERSION_NAME}")
                .get()
                .build()
            val resp = silentHttpClient.newCall(req).execute()
            val code = resp.code
            val body = resp.use { it.body?.string().orEmpty() }
            if (code != 200) return ""
            val map = parseSha256Sums(body)
            map[assetName] ?: map[File(assetName).name].orEmpty()
        } catch (_: Exception) {
            ""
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
        private const val UPDATE_CACHE_PREFS = "tux_update_cache"
        private const val ANTI_BURST_INTERVAL_MS = 300_000L // 5 min
        private val VERSION_CODE_RE = Regex("versionCode\\s*[:=]\\s*(\\d+)", RegexOption.IGNORE_CASE)
        private val SHA256_LINE_RE = Regex("^\\s*([0-9a-fA-F]{64})\\s+\\*?(.+?)\\s*$")

        val defaultHttpClient: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(60, TimeUnit.SECONDS)
                .followRedirects(true)
                .build()
        }

        val defaultSilentHttpClient: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(4, TimeUnit.SECONDS)
                .readTimeout(4, TimeUnit.SECONDS)
                .callTimeout(6, TimeUnit.SECONDS)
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

        fun parseSha256Sums(content: String): Map<String, String> {
            val map = linkedMapOf<String, String>()
            content.lines().forEach { line ->
                val m = SHA256_LINE_RE.matchEntire(line) ?: return@forEach
                val hash = m.groupValues[1].lowercase()
                val name = m.groupValues[2].trim()
                if (name.isNotEmpty()) map[name] = hash
            }
            return map
        }

        fun computeFileSha256(file: File): String {
            val digest = MessageDigest.getInstance("SHA-256")
            file.inputStream().use { input ->
                val buf = ByteArray(16 * 1024)
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    digest.update(buf, 0, read)
                }
            }
            return digest.digest().joinToString("") { "%02x".format(it) }
        }

        fun verifyFileSha256(file: File, expectedHex: String): Boolean {
            val cleanExpected = expectedHex.trim().lowercase()
            if (cleanExpected.length != 64 || !cleanExpected.all { it in '0'..'9' || it in 'a'..'f' }) {
                return false
            }
            return try {
                computeFileSha256(file).equals(cleanExpected, ignoreCase = true)
            } catch (_: Exception) {
                false
            }
        }

        fun isUpdateAvailable(
            remoteVersionCode: Int,
            remoteVersionName: String,
            currentVersionCode: Int,
            currentVersionName: String,
            ignoredVersion: String = "",
        ): Boolean {
            val cleanIgnored = ignoredVersion.trim()
            if (cleanIgnored.isNotEmpty() && cleanIgnored.equals(remoteVersionName.trim(), ignoreCase = true)) {
                return false
            }
            val normalizedCurrentName = currentVersionName.trim().removeSuffix("-bulle")
            val semverCmp = SemVer.compare(remoteVersionName, normalizedCurrentName)
            if (remoteVersionCode > 0 && currentVersionCode > 0) {
                if (remoteVersionCode > currentVersionCode) return true
                if (remoteVersionCode < currentVersionCode) return false
                // Equal versionCode: allow strictly newer SemVer only
                return semverCmp != null && semverCmp > 0
            }
            if (semverCmp != null) {
                return semverCmp > 0
            }
            val cleanRemote = remoteVersionName.trim().removePrefix("android-").removePrefix("v")
            val cleanCurrent = normalizedCurrentName.removePrefix("android-").removePrefix("v")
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
            val sha256 = obj.optString("sha256", "").trim().lowercase()
            return ReleaseInfo(
                source = "Wi-Fi local",
                versionName = versionName,
                versionCode = versionCode,
                apkUrl = resolvedApkUrl,
                changelog = changelog,
                builtAt = builtAt,
                isUpdateAvailable = isUpdateAvailable(versionCode, versionName, currentVersionCode, currentVersionName),
                sha256Expected = sha256,
            )
        }

        fun parseGitHubReleases(
            json: String,
            currentVersionCode: Int,
            currentVersionName: String,
            preferBulleEdition: Boolean = false,
            includePrereleases: Boolean = false,
            ignoredVersion: String = "",
        ): ReleaseInfo? {
            val arr = JSONArray(json)
            val candidates = mutableListOf<ReleaseInfo>()
            for (i in 0 until arr.length()) {
                val rel = arr.optJSONObject(i) ?: continue
                if (rel.optBoolean("draft", false)) continue
                val isPre = rel.optBoolean("prerelease", false)
                if (isPre && !includePrereleases) continue
                val assets = rel.optJSONArray("assets") ?: continue
                val apkAssets = mutableListOf<Pair<String, String>>()
                var shaSumsUrl = ""
                for (j in 0 until assets.length()) {
                    val asset = assets.optJSONObject(j) ?: continue
                    val name = asset.optString("name", "")
                    val url = asset.optString("browser_download_url", "")
                    if (name.endsWith(".apk", ignoreCase = true) && url.isNotBlank()) {
                        apkAssets.add(name to url)
                    } else if (name.equals("SHA256SUMS.txt", ignoreCase = true) && url.isNotBlank()) {
                        shaSumsUrl = url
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
                val tag = rel.optString("tag_name", "").ifBlank { rel.optString("name", "release") }
                val body = rel.optString("body", "")
                val published = rel.optString("published_at", "")
                val codeMatch = VERSION_CODE_RE.find(body)?.groupValues?.getOrNull(1)?.toIntOrNull() ?: 0
                candidates.add(
                    ReleaseInfo(
                        source = "GitHub Releases",
                        versionName = tag,
                        versionCode = codeMatch,
                        apkUrl = chosen.second,
                        changelog = body.take(800),
                        builtAt = published,
                        isUpdateAvailable = isUpdateAvailable(
                            remoteVersionCode = codeMatch,
                            remoteVersionName = tag,
                            currentVersionCode = currentVersionCode,
                            currentVersionName = currentVersionName,
                            ignoredVersion = ignoredVersion,
                        ),
                        sha256SumsUrl = shaSumsUrl,
                        apkAssetName = chosen.first,
                        isPrerelease = isPre,
                    )
                )
            }
            if (candidates.isEmpty()) return null
            // Pick highest version when multiple releases exist
            return candidates.maxWithOrNull { a, b ->
                val sv = SemVer.compare(a.versionName, b.versionName)
                when {
                    sv != null && sv != 0 -> sv
                    a.versionCode != b.versionCode -> a.versionCode.compareTo(b.versionCode)
                    else -> 0
                }
            }
        }
    }
}
