package fr.tuxthographe.android.llm

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.ModeConfig
import fr.tuxthographe.android.core.PrivacyBlacklist
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import kotlin.math.max

class OpenAICompatClient(
    apiKey: String = "",
    baseUrl: String = AppConfig.DEFAULT_OPENAI_BASE_URL,
    private val httpClient: OkHttpClient = GeminiClient.defaultHttpClient,
    private val clockMs: () -> Long = { System.currentTimeMillis() },
) : LlmEngine {

    override val providerId: String = LlmCommon.PROVIDER_OPENAI_COMPAT

    private val lock = Any()
    private var apiKey: String = apiKey.trim()
    private var baseUrl: String = baseUrl.trim().trimEnd('/').ifEmpty { AppConfig.DEFAULT_OPENAI_BASE_URL }

    fun setApiKey(key: String) {
        synchronized(lock) { apiKey = key.trim() }
    }

    fun setBaseUrl(url: String) {
        val clean = url.trim().trimEnd('/').ifEmpty { AppConfig.DEFAULT_OPENAI_BASE_URL }
        synchronized(lock) { baseUrl = clean }
    }

    private fun endpoint(suffix: String): String = synchronized(lock) { "$baseUrl$suffix" }

    private fun Request.Builder.applyAuth(): Request.Builder {
        val key = synchronized(lock) { apiKey }
        header("Content-Type", "application/json")
        if (key.isNotEmpty()) {
            header("Authorization", "Bearer $key")
        }
        return this
    }

    override fun processText(
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double?,
    ): CorrectionResult = processText(text, modeCfg, systemPrompt, timeoutS, ttftTimeoutMs = null)

    fun processText(
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double?,
        ttftTimeoutMs: Long?,
        apiKeyOverride: String? = null,
        baseUrlOverride: String? = null,
    ): CorrectionResult {
        val modelName = modeCfg.model.trim()
        if (modelName.isEmpty()) {
            throw RuntimeException("Aucun modèle configuré pour le fournisseur OpenAI / Local.")
        }
        val effectiveBaseUrl = (baseUrlOverride?.trim()?.trimEnd('/')?.ifEmpty { null }
            ?: synchronized(lock) { baseUrl })
        val effectiveKey = (apiKeyOverride?.trim() ?: synchronized(lock) { apiKey })
        if (effectiveBaseUrl.startsWith("http://", ignoreCase = true) &&
            !PrivacyBlacklist.isLocalOpenAiUrl(effectiveBaseUrl)
        ) {
            throw SecurityException("Connexion HTTP non chiffrée refusée hors réseau local : utilise https://.")
        }
        val useStream = ttftTimeoutMs != null && ttftTimeoutMs > 0L
        val effectiveTimeout = timeoutS ?: if (modeCfg.name == "reformulate") 35.0 else 15.0
        val effectiveTimeoutMs = max(10_000L, (effectiveTimeout * 1000.0).toLong())
        val readTimeoutMs = if (useStream) max(ttftTimeoutMs, 4_000L).coerceAtMost(effectiveTimeoutMs) else effectiveTimeoutMs
        val client = httpClient.newBuilder()
            .callTimeout(effectiveTimeoutMs + 2_000L, TimeUnit.MILLISECONDS)
            .readTimeout(readTimeoutMs, TimeUnit.MILLISECONDS)
            .build()

        val payload = JSONObject()
            .put("model", modelName)
            .put("temperature", modeCfg.temperature.coerceIn(0.0, 2.0))
            .put("max_tokens", max(64, modeCfg.maxOutputTokens))
            .put(
                "messages",
                JSONArray()
                    .put(JSONObject().put("role", "system").put("content", systemPrompt))
                    .put(JSONObject().put("role", "user").put("content", LlmCommon.wrapUserText(text)))
            )
        if (useStream) {
            payload.put("stream", true)
        }

        val startMs = clockMs()
        val reqBuilder = Request.Builder()
            .url("$effectiveBaseUrl/chat/completions")
            .header("Content-Type", "application/json")
            .apply {
                if (effectiveKey.isNotEmpty()) {
                    header("Authorization", "Bearer $effectiveKey")
                }
            }
            .post(payload.toString().toRequestBody(JSON_MEDIA_TYPE))
        if (useStream) {
            reqBuilder.header("Accept", "text/event-stream, application/json")
        }
        val resp = client.newCall(reqBuilder.build()).execute()
        val code = resp.code
        if (code >= 400) {
            val body = resp.use { it.body?.string().orEmpty() }
            throw LlmApiException("$code ${body.take(240)}", code)
        }

        val contentType = resp.header("Content-Type").orEmpty().lowercase()
        if (useStream && contentType.contains("text/event-stream")) {
            val sb = StringBuilder()
            var actualModel = modelName
            var inTok = 0
            var outTok = 0
            val ttft = resp.use { r ->
                SseStreamReader.readLinesWithTtft(r, startMs, ttftTimeoutMs ?: 4_000L, clockMs) { line, markFirst ->
                    val chunk = try { JSONObject(line) } catch (_: Exception) { return@readLinesWithTtft }
                    actualModel = chunk.optString("model", actualModel).ifBlank { actualModel }
                    val choices = chunk.optJSONArray("choices")
                    val delta = if (choices != null && choices.length() > 0) {
                        choices.optJSONObject(0)?.optJSONObject("delta")
                    } else null
                    val content = if (delta != null && !delta.isNull("content")) delta.optString("content", "") else ""
                    if (content.isNotEmpty()) {
                        markFirst()
                        sb.append(content)
                    }
                    chunk.optJSONObject("usage")?.let { u ->
                        inTok = max(inTok, u.optInt("prompt_tokens", 0))
                        outTok = max(outTok, u.optInt("completion_tokens", 0))
                    }
                }
            }
            val latencyMs = max(0L, clockMs() - startMs)
            val rawOutput = sb.toString()
            if (rawOutput.isBlank()) {
                throw RuntimeException("Réponse vide renvoyée par le serveur OpenAI-compatible.")
            }
            return CorrectionResult(
                text = LlmCommon.finalizeLlmOutput(text, rawOutput),
                model = actualModel,
                latencyMs = latencyMs,
                inputTokens = inTok,
                outputTokens = outTok,
                finalSystemPrompt = systemPrompt,
                provider = LlmCommon.PROVIDER_OPENAI_COMPAT,
                rawOutput = rawOutput,
                ttftMs = ttft,
                streamed = true,
            )
        }

        val body = resp.use { it.body?.string().orEmpty() }
        val latencyMs = max(0L, clockMs() - startMs)
        val data = JSONObject(body)
        val choices = data.optJSONArray("choices") ?: JSONArray()
        val msg = if (choices.length() > 0) choices.optJSONObject(0)?.optJSONObject("message") else null
        val rawOutput = msg?.optString("content", "").orEmpty()
        if (rawOutput.isBlank()) {
            throw RuntimeException("Réponse vide renvoyée par le serveur OpenAI-compatible.")
        }
        val finalText = LlmCommon.finalizeLlmOutput(text, rawOutput)
        val usage = data.optJSONObject("usage")
        return CorrectionResult(
            text = finalText,
            model = data.optString("model", modelName).ifBlank { modelName },
            latencyMs = latencyMs,
            inputTokens = usage?.optInt("prompt_tokens", 0) ?: 0,
            outputTokens = usage?.optInt("completion_tokens", 0) ?: 0,
            finalSystemPrompt = systemPrompt,
            provider = LlmCommon.PROVIDER_OPENAI_COMPAT,
            rawOutput = rawOutput,
        )
    }

    override fun listAvailableModels(): List<String> {
        val req = Request.Builder()
            .url(endpoint("/models"))
            .applyAuth()
            .get()
            .build()
        val resp = httpClient.newCall(req).execute()
        val code = resp.code
        val body = resp.use { it.body?.string().orEmpty() }
        if (code >= 400) {
            throw LlmApiException("$code ${body.take(240)}", code)
        }
        val arr = JSONObject(body).optJSONArray("data") ?: JSONArray()
        val discovered = linkedSetOf<String>()
        for (i in 0 until arr.length()) {
            val mid = arr.optJSONObject(i)?.optString("id", "").orEmpty().trim()
            if (mid.isNotEmpty()) discovered.add(mid)
        }
        return discovered.toList().sorted()
    }

    override fun testConnection(model: String): Pair<Boolean, String> {
        return try {
            val models = listAvailableModels()
            if (model.isNotBlank() && models.contains(model)) {
                true to "Connexion API réussie (${models.size} modèles, '$model' disponible)."
            } else {
                true to "Connexion API réussie (${models.size} modèles détectés)."
            }
        } catch (exc: Exception) {
            false to "Échec de connexion API : ${formatError(exc)}"
        }
    }

    companion object {
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()

        fun formatError(exc: Exception): String {
            val raw = exc.message.orEmpty().trim()
            val low = raw.lowercase()
            return when {
                low.contains("429") || low.contains("rate limit") || low.contains("quota") ->
                    "Limite de requêtes / quota atteint (429)."
                low.contains("401") || low.contains("403") || low.contains("invalid api key") || low.contains("unauthorized") ->
                    "Clé API invalide ou refusée — vérifie-la dans API & Modes."
                low.contains("404") || low.contains("not found") ->
                    "Endpoint ou modèle introuvable (404) — vérifie l'URL de base et le modèle."
                low.contains("timeout") || low.contains("timed out") ->
                    "Délai dépassé — vérifie la connexion ou le serveur local."
                listOf("connection refused", "connectexception", "unable to resolve host", "unknownhost", "unreachable")
                    .any { low.contains(it) } ->
                    "Impossible de joindre le serveur API — vérifie l'URL et le réseau."
                else -> raw.lines().firstOrNull()?.take(140).orEmpty().ifEmpty { "Erreur inconnue" }
            }
        }
    }
}
