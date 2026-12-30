package fr.tuxthographe.android.core

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID
import java.util.concurrent.TimeUnit

data class BugReportSendResult(
    val ok: Boolean,
    val statusCode: Int = 0,
    val issueNumber: Int? = null,
    val reportId: String = "",
    val offlineFallback: Boolean = false,
    val message: String = "",
    val fallbackMarkdown: String = "",
    val githubIssuesUrl: String = BugReporter.DEFAULT_GITHUB_ISSUES_URL,
)

/**
 * Générateur et client HTTP de rapports de bug schéma v2 (`AlaarYo/Tuxthographe-reports`).
 * 100 % anonyme (`Q4.1`), 100 % sanitisé, cap strict `<= 128 KiB`.
 */
object BugReporter {
    const val SCHEMA_VERSION = 2
    const val MAX_REPORT_BYTES = 128 * 1024
    const val MAX_BREADCRUMBS = 40
    const val DEFAULT_WORKER_URL = "https://tuxthographe-reports.alaaryo.workers.dev/report"
    const val DEFAULT_GITHUB_ISSUES_URL = "https://github.com/AlaarYo/Tuxthographe/issues/new"

    fun resolveWorkerUrl(configUrl: String = ""): String {
        val cleanCfg = configUrl.trim()
        return if (cleanCfg.isNotEmpty()) cleanCfg else DEFAULT_WORKER_URL.trim()
    }

    private val ALLOWED_PLATFORMS = setOf("windows", "linux", "nixos", "android", "android-bulle")
    private val ALLOWED_TYPES = setOf("crash", "bug", "latency", "ux", "context", "local-ai")
    private val ALLOWED_SEVERITIES = setOf("bloquant", "genant", "mineur")
    private val ALLOWED_AREAS = setOf("ime", "llm-routing", "ui", "updater", "uia-win32", "wayland")
    private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()

    private fun utcIsoNow(): String {
        val sdf = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
        sdf.timeZone = TimeZone.getTimeZone("UTC")
        return sdf.format(Date())
    }

    private fun normalizeSeverity(raw: String): String {
        val low = raw.trim().lowercase().replace('ê', 'e').replace('é', 'e')
        return if (low in ALLOWED_SEVERITIES) low else "genant"
    }

    fun buildV2Payload(
        appVersion: String,
        platformSlug: String = "android",
        osDetail: String = "Android",
        reportType: String = "bug",
        severity: String = "genant",
        area: String = "ui",
        errorCode: String = "",
        summary: String = "",
        stacktrace: String = "",
        breadcrumbs: List<String> = emptyList(),
        config: AppConfig? = null,
        keysConfiguredCounts: Map<String, Int> = emptyMap(),
        keysInCooldown: Int = 0,
        online: Boolean = true,
        meteredOr4g: Boolean = false,
        transport: String = "unknown",
        androidImeEnabled: Boolean = false,
        androidImeIsDefault: Boolean = false,
        androidHasAccessibility: Boolean = false,
        offlineTier: Int = -1,
        ramTotalMb: Int = 0,
        ramAvailableMb: Int = 0,
        localeStr: String = Locale.getDefault().toString(),
        targetApp: String = "",
        profileId: String = "",
        attempts: List<AttemptMetric> = emptyList(),
        finalProvider: String = "",
        finalModel: String = "",
        modeName: String = "",
        triggerSource: String = "feedback",
        extraSecrets: Collection<String> = emptyList(),
    ): JSONObject {
        val normPlat = if (platformSlug in ALLOWED_PLATFORMS) platformSlug else "android"
        val normType = if (reportType in ALLOWED_TYPES) reportType else "bug"
        val normSev = normalizeSeverity(severity)
        val normArea = if (area in ALLOWED_AREAS) area else "ui"
        val reportId = UUID.randomUUID().toString().replace("-", "").take(10)

        val keysObj = JSONObject()
        LlmCommon.PROVIDER_ORDER.forEach { pid ->
            keysObj.put(pid, keysConfiguredCounts[pid] ?: 0)
        }

        val attemptsArr = JSONArray()
        attempts.take(20).forEach { att ->
            attemptsArr.put(
                JSONObject()
                    .put("provider", att.provider)
                    .put("key_index", att.keyIndex)
                    .put("model", att.model)
                    .put("status_code", att.httpStatus)
                    .put("ttft_ms", att.ttftMs)
                    .put("latency_ms", att.latencyMs)
                    .put("error_code", att.errorCode)
                    .put("error", TelemetrySanitizer.sanitizeString(att.errorDetail, extraSecrets).take(120))
            )
        }

        val crumbsArr = JSONArray()
        breadcrumbs.takeLast(MAX_BREADCRUMBS).forEach { crumb ->
            crumbsArr.put(TelemetrySanitizer.sanitizeString(crumb, extraSecrets).take(240))
        }

        val payload = JSONObject()
            .put("schema_version", SCHEMA_VERSION)
            .put("report_id", reportId)
            .put("created_at", utcIsoNow())
            .put("app_version", appVersion)
            .put("platform", normPlat)
            .put("os_detail", TelemetrySanitizer.sanitizeString(osDetail, extraSecrets).take(140))
            .put("type", normType)
            .put("severity", normSev)
            .put("area", normArea)
            .put("error_code", errorCode.take(32))
            .put("summary", TelemetrySanitizer.sanitizeString(summary.ifBlank { "Rapport utilisateur" }, extraSecrets).take(1200))
            .put(
                "system",
                JSONObject()
                    .put("arch", System.getProperty("os.arch").orEmpty().ifBlank { "arm64" })
                    .put("python_or_sdk", TelemetrySanitizer.sanitizeString(osDetail, extraSecrets).take(40))
                    .put("ram_total_mb", ramTotalMb)
                    .put("ram_available_mb", ramAvailableMb)
                    .put("locale", localeStr)
                    .put("theme_mode", config?.themeMode ?: "system")
            )
            .put(
                "network",
                JSONObject()
                    .put("online", online)
                    .put("metered_or_4g", meteredOr4g)
                    .put("transport", transport)
            )
            .put(
                "config_snapshot",
                JSONObject()
                    .put("simple_mode", config?.advancedMode?.not() ?: true)
                    .put("active_provider", config?.activeProvider ?: LlmCommon.PROVIDER_GEMINI)
                    .put("keys_configured_counts", keysObj)
                    .put("keys_in_cooldown", keysInCooldown)
                    .put("offline_tier", offlineTier)
                    .put("blacklist_count", (config?.privacyBlacklistPackages?.size ?: 0) + (config?.privacyBlacklistKeywords?.size ?: 0))
                    .put("android_usage_mode", config?.androidUsageMode ?: AppConfig.USAGE_MODE_COMPANION_IME)
                    .put("android_ime_enabled", androidImeEnabled)
                    .put("android_ime_is_default", androidImeIsDefault)
                    .put("android_has_accessibility", androidHasAccessibility)
            )
            .put(
                "incident",
                JSONObject()
                    .put("trigger_source", triggerSource.take(32))
                    .put("target_app", TelemetrySanitizer.sanitizeString(targetApp, extraSecrets).take(80))
                    .put("profile_id", profileId.take(40))
            )
            .put(
                "routing",
                JSONObject()
                    .put("mode", modeName.take(24))
                    .put("final_provider", finalProvider.take(32))
                    .put("final_model", finalModel.take(80))
                    .put("fallback_used", attempts.size > 1)
                    .put("attempts", attemptsArr)
            )
            .put("breadcrumbs", crumbsArr)
            .put("stacktrace", TelemetrySanitizer.sanitizeString(stacktrace, extraSecrets))
            .put("log_tail", JSONArray())

        return enforcePayloadSizeLimit(payload, MAX_REPORT_BYTES)
    }

    fun enforcePayloadSizeLimit(payload: JSONObject, maxBytes: Int = MAX_REPORT_BYTES): JSONObject {
        val data = JSONObject(payload.toString())
        fun byteLen(): Int = data.toString().toByteArray(Charsets.UTF_8).size
        if (byteLen() <= maxBytes) return data

        // 1. Reduce log_tail
        var logs = data.optJSONArray("log_tail")
        while (logs != null && logs.length() > 0 && byteLen() > maxBytes) {
            val next = JSONArray()
            val start = (logs.length() / 2).coerceAtLeast(1)
            for (i in start until logs.length()) next.put(logs.get(i))
            data.put("log_tail", next)
            logs = next
        }

        // 2. Reduce breadcrumbs
        var crumbs = data.optJSONArray("breadcrumbs")
        while (crumbs != null && crumbs.length() > 0 && byteLen() > maxBytes) {
            val next = JSONArray()
            val start = (crumbs.length() / 2).coerceAtLeast(1)
            for (i in start until crumbs.length()) next.put(crumbs.get(i))
            data.put("breadcrumbs", next)
            crumbs = next
        }

        // 3. Truncate stacktrace
        var stack = data.optString("stacktrace", "")
        for (limit in listOf(16000, 8000, 4000, 2000, 1000, 400, 120)) {
            if (byteLen() <= maxBytes) break
            if (stack.length > limit) {
                stack = stack.take(limit) + "\n...[tronqué]"
                data.put("stacktrace", stack)
            }
        }

        // 4. Truncate summary
        val summary = data.optString("summary", "")
        if (byteLen() > maxBytes && summary.length > 120) {
            data.put("summary", summary.take(120) + "...[tronqué]")
        }

        // 5. Reduce routing.attempts
        val routing = data.optJSONObject("routing")
        if (routing != null) {
            var attempts = routing.optJSONArray("attempts")
            while (attempts != null && attempts.length() > 0 && byteLen() > maxBytes) {
                val next = JSONArray()
                val keep = (attempts.length() / 2)
                for (i in 0 until keep) next.put(attempts.get(i))
                routing.put("attempts", next)
                attempts = next
            }
        }

        return data
    }

    fun formatReadablePreview(payload: JSONObject): String {
        val net = payload.optJSONObject("network")
        val cfg = payload.optJSONObject("config_snapshot")
        val routing = payload.optJSONObject("routing")
        return buildString {
            appendLine("Rapport #${payload.optString("report_id", "?")} — Tuxthographe ${payload.optString("app_version", "?")}")
            appendLine("Type : ${payload.optString("type", "bug")} · Gravité : ${payload.optString("severity", "genant")} · Zone : ${payload.optString("area", "ui")}")
            appendLine("Appareil : ${payload.optString("os_detail", "Android")}")
            appendLine("Réseau : ${if (net?.optBoolean("online", true) == true) "en ligne" else "hors-ligne"} (${net?.optString("transport", "?") ?: "?"})")
            val errCode = payload.optString("error_code", "")
            if (errCode.isNotBlank()) appendLine("Code erreur : $errCode")
            if (cfg != null) {
                val usageMode = cfg.optString("android_usage_mode", "")
                val isFull = usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD ||
                    usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD_FUTURE
                val isDef = cfg.optBoolean("android_ime_is_default")
                val defaultSuffix = when {
                    isDef && isFull -> " (clavier principal)"
                    isDef -> " (ATTENTION : défini par défaut)"
                    else -> ""
                }
                appendLine("Clavier Tuxthographe : ${if (cfg.optBoolean("android_ime_enabled")) "activé" else "désactivé"}$defaultSuffix")
            }
            val model = routing?.optString("final_model", "").orEmpty()
            if (model.isNotBlank()) appendLine("Moteur : ${routing?.optString("final_provider", "?")} / $model")
            appendLine()
            appendLine("Résumé :")
            appendLine(payload.optString("summary", "(vide)"))
            appendLine()
            append("Confidentialité (100 % anonyme) : aucun prénom, aucun contact, aucune clé API ni texte rédigé n'est inclus.")
        }
    }

    fun formatOfflineMarkdown(payload: JSONObject): String {
        val code = payload.optString("error_code", "")
        val prefix = if (code.isNotBlank()) "[$code] " else ""
        val firstLine = payload.optString("summary", "Rapport utilisateur").lines().firstOrNull().orEmpty().take(80)
        return buildString {
            appendLine("## Rapport Tuxthographe Android — $prefix$firstLine")
            appendLine()
            appendLine("- **ID :** `${payload.optString("report_id", "")}`")
            appendLine("- **Version :** `${payload.optString("app_version", "")}`")
            appendLine("- **Plateforme :** `${payload.optString("platform", "android")}` (${payload.optString("os_detail", "")})")
            appendLine("- **Type / Gravité / Zone :** `${payload.optString("type", "")}` / `${payload.optString("severity", "")}` / `${payload.optString("area", "")}`")
            appendLine()
            appendLine("### Résumé")
            appendLine(payload.optString("summary", ""))
            appendLine()
            appendLine("<details><summary>Données structurées (JSON sanitisé v2)</summary>")
            appendLine()
            appendLine("```json")
            appendLine(payload.toString(2))
            appendLine("```")
            appendLine()
            appendLine("</details>")
        }
    }
}

class BugReportClient(
    private val httpClient: OkHttpClient = defaultClient,
    private val appVersion: String = "0.5.0",
) {
    fun reportEndpoint(workerUrl: String): String {
        val clean = workerUrl.trim().trimEnd('/')
        if (clean.isEmpty()) return ""
        return if (clean.endsWith("/report")) clean else "$clean/report"
    }

    fun sendReport(
        workerUrl: String,
        payload: JSONObject,
        extraSecrets: Collection<String> = emptyList(),
    ): BugReportSendResult {
        val safePayload = try {
            val sanitizedRaw = TelemetrySanitizer.sanitizeString(payload.toString(), extraSecrets)
            BugReporter.enforcePayloadSizeLimit(JSONObject(sanitizedRaw), BugReporter.MAX_REPORT_BYTES)
        } catch (_: Exception) {
            BugReporter.enforcePayloadSizeLimit(payload, BugReporter.MAX_REPORT_BYTES)
        }
        val fallbackMd = BugReporter.formatOfflineMarkdown(safePayload)
        val reportId = safePayload.optString("report_id", "")
        val endpoint = reportEndpoint(workerUrl)
        if (endpoint.isEmpty()) {
            return BugReportSendResult(
                ok = false,
                reportId = reportId,
                offlineFallback = true,
                message = "Le relais d'envoi automatique n'est pas encore configuré. Tu peux copier ou partager le rapport.",
                fallbackMarkdown = fallbackMd,
            )
        }
        return try {
            val req = Request.Builder()
                .url(endpoint)
                .header("Content-Type", "application/json; charset=utf-8")
                .header("User-Agent", "Tuxthographe-Android/$appVersion")
                .post(safePayload.toString().toRequestBody("application/json; charset=utf-8".toMediaType()))
                .build()
            val resp = httpClient.newCall(req).execute()
            val code = resp.code
            val body = resp.use { it.body?.string().orEmpty() }
            if (code in 200..299) {
                val issueNum = try {
                    JSONObject(body).optInt("issue_number", -1).takeIf { it >= 0 }
                } catch (_: Exception) {
                    null
                }
                val suffix = if (issueNum != null) " (n°$issueNum)" else ""
                BugReportSendResult(
                    ok = true,
                    statusCode = code,
                    issueNumber = issueNum,
                    reportId = reportId,
                    offlineFallback = false,
                    message = "Merci ! Ton rapport a bien été transmis$suffix.",
                    fallbackMarkdown = fallbackMd,
                )
            } else {
                BugReportSendResult(
                    ok = false,
                    statusCode = code,
                    reportId = reportId,
                    offlineFallback = true,
                    message = "Le serveur n'a pas pu enregistrer le rapport (code $code). Copie ou partage le rapport.",
                    fallbackMarkdown = fallbackMd,
                )
            }
        } catch (_: Exception) {
            BugReportSendResult(
                ok = false,
                reportId = reportId,
                offlineFallback = true,
                message = "Impossible d'envoyer le rapport (hors-ligne ou serveur inaccessible). Copie ou partage le rapport.",
                fallbackMarkdown = fallbackMd,
            )
        }
    }

    companion object {
        val defaultClient: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(5, TimeUnit.SECONDS)
                .readTimeout(10, TimeUnit.SECONDS)
                .followRedirects(false)
                .build()
        }
    }
}
