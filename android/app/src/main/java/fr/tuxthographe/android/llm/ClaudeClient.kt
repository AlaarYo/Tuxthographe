package fr.tuxthographe.android.llm

import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.ModeConfig
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import kotlin.math.max

class ClaudeClient(
    apiKey: String = "",
    private val baseUrl: String = DEFAULT_BASE_URL,
    private val httpClient: OkHttpClient = GeminiClient.defaultHttpClient,
    private val clockMs: () -> Long = { System.currentTimeMillis() },
) : LlmEngine {

    override val providerId: String = LlmCommon.PROVIDER_CLAUDE

    private val lock = Any()
    private var apiKey: String = apiKey.trim()

    fun setApiKey(key: String) {
        synchronized(lock) { apiKey = key.trim() }
    }

    private fun currentKey(): String = synchronized(lock) {
        if (apiKey.isEmpty()) {
            throw RuntimeException("Clé API Anthropic manquante. Ajoute-la dans l'onglet API & Modes.")
        }
        apiKey
    }

    private fun postMessages(payload: JSONObject, timeoutS: Double, keyOverride: String? = null): JSONObject {
        val key = keyOverride?.trim()?.ifEmpty { null } ?: currentKey()
        val effectiveTimeoutMs = max(10_000L, (timeoutS * 1000.0).toLong())
        val client = httpClient.newBuilder()
            .callTimeout(effectiveTimeoutMs + 2_000L, TimeUnit.MILLISECONDS)
            .readTimeout(effectiveTimeoutMs, TimeUnit.MILLISECONDS)
            .build()
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/messages")
            .header("x-api-key", key)
            .header("anthropic-version", ANTHROPIC_VERSION)
            .header("Content-Type", "application/json")
            .post(payload.toString().toRequestBody(JSON_MEDIA_TYPE))
            .build()
        val resp = client.newCall(req).execute()
        val code = resp.code
        val body = resp.use { it.body?.string().orEmpty() }
        if (code >= 400) {
            throw LlmApiException(extractErrorDetail(code, body), code)
        }
        return JSONObject(body)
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
    ): CorrectionResult {
        val modelName = modeCfg.model.trim()
        if (modelName.isEmpty()) {
            throw RuntimeException("Aucun modèle Claude configuré pour ce mode.")
        }
        val effectiveTimeout = timeoutS ?: if (modeCfg.name == "reformulate") 35.0 else 15.0
        val fallbackModel = pickFallbackModel(modelName, modeCfg.name)
        var usedModel = modelName
        var fallbackNote = ""
        val startMs = clockMs()

        fun executeRequest(p: JSONObject): Pair<JSONObject?, SseStreamReader.StreamResult?> {
            if (ttftTimeoutMs == null || ttftTimeoutMs <= 0L) {
                return postMessages(p, effectiveTimeout, apiKeyOverride) to null
            }
            val attemptStartMs = clockMs()
            val key = apiKeyOverride?.trim()?.ifEmpty { null } ?: currentKey()
            val effectiveTimeoutMs = max(10_000L, (effectiveTimeout * 1000.0).toLong())
            val client = httpClient.newBuilder()
                .callTimeout(effectiveTimeoutMs + 2_000L, TimeUnit.MILLISECONDS)
                .readTimeout(max(ttftTimeoutMs, 1_500L).coerceAtMost(effectiveTimeoutMs), TimeUnit.MILLISECONDS)
                .build()
            val streamPayload = JSONObject(p.toString()).put("stream", true)
            val req = Request.Builder()
                .url("${baseUrl.trimEnd('/')}/messages")
                .header("x-api-key", key)
                .header("anthropic-version", ANTHROPIC_VERSION)
                .header("Accept", "text/event-stream, application/json")
                .header("Content-Type", "application/json")
                .post(streamPayload.toString().toRequestBody(JSON_MEDIA_TYPE))
                .build()
            val resp = client.newCall(req).execute()
            if (resp.code >= 400) {
                val code = resp.code
                val body = resp.use { it.body?.string().orEmpty() }
                throw LlmApiException(extractErrorDetail(code, body), code)
            }
            val ct = resp.header("Content-Type").orEmpty().lowercase()
            if (ct.contains("text/event-stream")) {
                val sb = StringBuilder()
                var inTok = 0
                var outTok = 0
                var actualModel = p.optString("model", modelName)
                val ttft = resp.use { r ->
                    SseStreamReader.readLinesWithTtft(r, attemptStartMs, ttftTimeoutMs, clockMs) { data, markFirst ->
                        val evt = try { JSONObject(data) } catch (_: Exception) { return@readLinesWithTtft }
                        when (evt.optString("type")) {
                            "message_start" -> {
                                evt.optJSONObject("message")?.let { m ->
                                    actualModel = m.optString("model", actualModel).ifBlank { actualModel }
                                    m.optJSONObject("usage")?.let { u -> inTok = max(inTok, u.optInt("input_tokens", 0)) }
                                }
                            }
                            "content_block_delta" -> {
                                val delta = evt.optJSONObject("delta")
                                if (delta?.optString("type") == "text_delta") {
                                    val chunk = delta.optString("text", "")
                                    if (chunk.isNotEmpty()) {
                                        markFirst()
                                        sb.append(chunk)
                                    }
                                } else if (delta?.optString("type") == "thinking_delta") {
                                    markFirst()
                                }
                            }
                            "message_delta" -> {
                                evt.optJSONObject("usage")?.let { u -> outTok = max(outTok, u.optInt("output_tokens", 0)) }
                            }
                        }
                    }
                }
                return null to SseStreamReader.StreamResult(sb.toString(), ttft, true, inTok, outTok, 0, actualModel)
            }
            val body = resp.use { it.body?.string().orEmpty() }
            return JSONObject(body) to null
        }

        val payload = buildClaudeRequestPayload(text, modeCfg, systemPrompt, includeThinking = true)
        val (data, sr) = try {
            executeRequest(payload)
        } catch (exc: Exception) {
            if (payload.has("thinking") && isThinkingParamError(exc)) {
                fallbackNote = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                val noThink = buildClaudeRequestPayload(text, modeCfg, systemPrompt, includeThinking = false)
                executeRequest(noThink)
            } else if (fallbackModel.isNotEmpty() && isTransientOverloadError(exc)) {
                val fbCfg = modeCfg.copy(model = fallbackModel, provider = LlmCommon.PROVIDER_CLAUDE)
                val fbPayload = buildClaudeRequestPayload(text, fbCfg, systemPrompt, includeThinking = true)
                usedModel = fallbackModel
                fallbackNote = "Bascule auto vers $fallbackModel (surcharge $modelName)"
                executeRequest(fbPayload)
            } else {
                throw exc
            }
        }

        val latencyMs = max(0L, clockMs() - startMs)
        val rawOutput = sr?.text ?: data?.let { extractClaudeText(it) }.orEmpty()
        if (rawOutput.isBlank()) {
            throw RuntimeException("Réponse vide renvoyée par Claude.")
        }
        val finalText = LlmCommon.finalizeLlmOutput(text, rawOutput)
        val usage = data?.optJSONObject("usage")
        val outDetails = usage?.optJSONObject("output_tokens_details")
        return CorrectionResult(
            text = finalText,
            model = sr?.model?.ifBlank { usedModel } ?: data?.optString("model", usedModel)?.ifBlank { usedModel } ?: usedModel,
            latencyMs = latencyMs,
            inputTokens = sr?.inputTokens ?: (usage?.optInt("input_tokens", 0) ?: 0),
            outputTokens = sr?.outputTokens ?: (usage?.optInt("output_tokens", 0) ?: 0),
            thoughtTokens = sr?.thoughtTokens ?: (outDetails?.optInt("thinking_tokens", 0) ?: 0),
            finalSystemPrompt = systemPrompt,
            fallbackNote = fallbackNote,
            provider = LlmCommon.PROVIDER_CLAUDE,
            rawOutput = rawOutput,
            ttftMs = sr?.ttftMs ?: 0L,
            streamed = sr?.streamed ?: false,
        )
    }

    override fun listAvailableModels(): List<String> {
        val key = currentKey()
        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/models?limit=100")
            .header("x-api-key", key)
            .header("anthropic-version", ANTHROPIC_VERSION)
            .get()
            .build()
        val resp = httpClient.newCall(req).execute()
        val code = resp.code
        val body = resp.use { it.body?.string().orEmpty() }
        if (code >= 400) {
            throw LlmApiException(extractErrorDetail(code, body), code)
        }
        val arr = JSONObject(body).optJSONArray("data") ?: JSONArray()
        val discovered = linkedSetOf<String>()
        for (i in 0 until arr.length()) {
            val mid = arr.optJSONObject(i)?.optString("id", "").orEmpty().trim()
            if (mid.isNotEmpty()) discovered.add(mid)
        }
        return discovered.toList()
    }

    override fun testConnection(model: String): Pair<Boolean, String> {
        return try {
            val models = listAvailableModels()
            if (model.isNotBlank() && models.contains(model)) {
                true to "Connexion Claude réussie (${models.size} modèles détectés, '$model' disponible)."
            } else {
                true to "Connexion Claude réussie (${models.size} modèles détectés)."
            }
        } catch (exc: Exception) {
            false to "Échec de connexion Claude : ${formatError(exc)}"
        }
    }

    companion object {
        const val DEFAULT_BASE_URL = "https://api.anthropic.com/v1"
        const val ANTHROPIC_VERSION = "2023-06-01"
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()

        private val EFFORT_MAP = mapOf(
            "low" to "low",
            "medium" to "medium",
            "high" to "high",
            "xhigh" to "max",
        )

        /**
         * Construit le payload Anthropic Messages API.
         * Règle critique : quand `thinking` (adaptive) + `output_config` sont actifs,
         * `temperature` est OBLIGATOIREMENT omis (sinon HTTP 400) et `max_tokens >= 4096`.
         */
        fun buildClaudeRequestPayload(
            text: String,
            modeCfg: ModeConfig,
            systemPrompt: String,
            includeThinking: Boolean = true,
        ): JSONObject {
            val power = modeCfg.powerLevel.trim().lowercase().ifEmpty { "minimal" }
            val effort = EFFORT_MAP[power]
            val useThinking = includeThinking && effort != null

            val payload = JSONObject()
                .put("model", modeCfg.model.trim())
                .put("system", systemPrompt)
                .put(
                    "messages",
                    JSONArray().put(
                        JSONObject()
                            .put("role", "user")
                            .put("content", LlmCommon.wrapUserText(text))
                    )
                )

            if (useThinking) {
                payload.put("max_tokens", max(4096, modeCfg.maxOutputTokens))
                payload.put("thinking", JSONObject().put("type", "adaptive"))
                payload.put("output_config", JSONObject().put("effort", effort))
            } else {
                payload.put("max_tokens", max(128, modeCfg.maxOutputTokens))
                payload.put("temperature", modeCfg.temperature.coerceIn(0.0, 1.0))
            }
            return payload
        }

        fun extractClaudeText(data: JSONObject): String {
            val content = data.optJSONArray("content") ?: return ""
            val sb = StringBuilder()
            for (i in 0 until content.length()) {
                val block = content.optJSONObject(i) ?: continue
                if (block.optString("type") == "text") {
                    sb.append(block.optString("text", ""))
                }
            }
            return sb.toString()
        }

        private fun extractErrorDetail(statusCode: Int, rawBody: String): String {
            return try {
                val err = JSONObject(rawBody).optJSONObject("error")
                if (err != null) {
                    "$statusCode ${err.optString("type")}: ${err.optString("message")}".trim()
                } else {
                    "$statusCode ${rawBody.take(240)}".trim()
                }
            } catch (_: Exception) {
                "$statusCode ${rawBody.take(240)}".trim()
            }
        }

        private fun pickFallbackModel(primaryModel: String, modeName: String): String {
            val primary = primaryModel.trim().lowercase()
            return if (modeName == "reformulate") {
                if (primary != "claude-sonnet-5-6") "claude-sonnet-5-6" else "claude-sonnet-4-6"
            } else {
                if (primary != "claude-haiku-5-5") "claude-haiku-5-5" else "claude-haiku-4-5"
            }
        }

        private fun isTransientOverloadError(exc: Exception): Boolean {
            if (exc is fr.tuxthographe.android.core.TtftTimeoutException) return true
            val status = (exc as? LlmApiException)?.statusCode ?: 0
            if (status in setOf(503, 504, 529)) return true
            val low = exc.message.orEmpty().lowercase()
            return listOf("529", "503", "504", "overloaded", "timed out", "timeout", "ttft").any { low.contains(it) }
        }

        private fun isThinkingParamError(exc: Exception): Boolean {
            val status = (exc as? LlmApiException)?.statusCode ?: 0
            if (status != 0 && status != 400) return false
            val low = exc.message.orEmpty().lowercase()
            return listOf("thinking", "output_config", "effort", "temperature").any { low.contains(it) }
        }

        fun formatError(exc: Exception): String {
            val raw = exc.message.orEmpty().trim()
            val low = raw.lowercase()
            return when {
                low.contains("credit balance") || low.contains("insufficient_quota") || low.contains("billing") ->
                    "Crédits Anthropic insuffisants — vérifie ta facturation sur console.anthropic.com."
                low.contains("429") || low.contains("rate_limit") ->
                    "Limite de requêtes Claude atteinte (429) — réessaie dans quelques secondes."
                low.contains("529") || low.contains("overloaded") || low.contains("503") || low.contains("504") ->
                    "Serveur Claude surchargé (529/503) — réessaie ou change de modèle."
                low.contains("401") || low.contains("403") || low.contains("authentication_error") ||
                    low.contains("invalid x-api-key") || low.contains("permission_error") ->
                    "Clé API Anthropic invalide ou refusée — vérifie-la dans API & Modes."
                low.contains("404") || low.contains("not_found") ->
                    "Modèle Claude introuvable (404) — recharge la liste des modèles."
                low.contains("timeout") || low.contains("timed out") ->
                    "Délai dépassé — vérifie ta connexion ou augmente le timeout."
                listOf("unable to resolve host", "unknownhost", "connection", "network", "unreachable", "ssl")
                    .any { low.contains(it) } ->
                    "Connexion internet impossible — vérifie ton réseau."
                else -> raw.lines().firstOrNull()?.take(140).orEmpty().ifEmpty { "Erreur inconnue" }
            }
        }
    }
}
