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
import kotlin.math.min

class GeminiClient(
    apiKey: String = "",
    private val baseUrl: String = DEFAULT_BASE_URL,
    private val httpClient: OkHttpClient = defaultHttpClient,
    private val clockMs: () -> Long = { System.currentTimeMillis() },
) : LlmEngine {

    override val providerId: String = LlmCommon.PROVIDER_GEMINI

    private val lock = Any()
    private var apiKey: String = apiKey.trim()
    private val notFoundModels = mutableSetOf<String>()
    private val noThinkingModels = mutableSetOf<String>()
    private val modelCooldowns = mutableMapOf<String, Pair<Long, String>>()
    private val fastCache = object : LinkedHashMap<CacheKey, CacheEntry>(32, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<CacheKey, CacheEntry>?): Boolean {
            return size > FAST_CACHE_MAX_ENTRIES
        }
    }

    private data class CacheKey(
        val model: String,
        val powerLevel: String,
        val systemPrompt: String,
        val cleanedInput: String,
    )

    private data class CacheEntry(
        val expiresAtMs: Long,
        val usedModel: String,
        val coreText: String,
    )

    fun setApiKey(key: String) {
        val clean = key.trim()
        synchronized(lock) {
            if (clean != apiKey) {
                apiKey = clean
                notFoundModels.clear()
                noThinkingModels.clear()
                modelCooldowns.clear()
                fastCache.clear()
            }
        }
    }

    fun clearCaches() {
        synchronized(lock) {
            notFoundModels.clear()
            noThinkingModels.clear()
            modelCooldowns.clear()
            fastCache.clear()
        }
    }

    private fun currentKey(): String = synchronized(lock) { apiKey }

    private fun shouldIncludeThinking(modelName: String): Boolean {
        val low = modelName.trim().lowercase()
        return synchronized(lock) { low !in noThinkingModels }
    }

    private fun markNoThinking(modelName: String) {
        val low = modelName.trim().lowercase()
        if (low.isNotEmpty()) synchronized(lock) { noThinkingModels.add(low) }
    }

    private fun markModelNotFound(modelName: String) {
        val low = modelName.trim().lowercase()
        if (low.isNotEmpty()) {
            synchronized(lock) {
                notFoundModels.add(low)
                modelCooldowns.remove(low)
            }
        }
    }

    private fun markModelCooldown(modelName: String, exc: Exception) {
        val low = modelName.trim().lowercase()
        if (low.isEmpty()) return
        val ttlMs = if (isQuotaError(exc)) COOLDOWN_QUOTA_MS else COOLDOWN_TRANSIENT_MS
        val reason = fallbackReasonLabel(exc)
        synchronized(lock) {
            modelCooldowns[low] = (clockMs() + ttlMs) to reason
        }
    }

    private fun clearModelCooldown(modelName: String) {
        val low = modelName.trim().lowercase()
        if (low.isNotEmpty()) synchronized(lock) { modelCooldowns.remove(low) }
    }

    private fun getSkipReasonLocked(modelName: String, nowMs: Long): String? {
        val low = modelName.trim().lowercase()
        if (low.isEmpty()) return null
        if (low in notFoundModels) return "modèle introuvable"
        val entry = modelCooldowns[low] ?: return null
        return if (nowMs < entry.first) {
            entry.second
        } else {
            modelCooldowns.remove(low)
            null
        }
    }

    private fun planAttemptOrder(primary: String, fallbacks: List<String>): Triple<String, List<String>, String> {
        synchronized(lock) {
            val now = clockMs()
            val healthy = fallbacks.filter { getSkipReasonLocked(it, now) == null }
            val non404 = fallbacks.filter { it.trim().lowercase() !in notFoundModels }
            val primaryReason = getSkipReasonLocked(primary, now)
            if (primaryReason != null && healthy.isNotEmpty()) {
                val chosen = healthy.first()
                val note = "Routage direct vers $chosen ($primaryReason récente sur $primary)"
                return Triple(chosen, healthy.drop(1), note)
            }
            val ordered = when {
                healthy.isNotEmpty() -> healthy
                non404.isNotEmpty() -> non404
                else -> fallbacks
            }
            return Triple(primary, ordered, "")
        }
    }

    private fun cacheKey(modeCfg: ModeConfig, systemPrompt: String, cleanedInput: String): CacheKey? {
        if (modeCfg.name != "fast" || modeCfg.temperature > 0.2) return null
        return CacheKey(
            model = modeCfg.model.trim().lowercase(),
            powerLevel = modeCfg.powerLevel.trim().lowercase(),
            systemPrompt = systemPrompt,
            cleanedInput = cleanedInput,
        )
    }

    private fun lookupCache(modeCfg: ModeConfig, systemPrompt: String, cleanedInput: String): Pair<String, String>? {
        val key = cacheKey(modeCfg, systemPrompt, cleanedInput) ?: return null
        val now = clockMs()
        synchronized(lock) {
            val entry = fastCache[key] ?: return null
            return if (now < entry.expiresAtMs) {
                entry.usedModel to entry.coreText
            } else {
                fastCache.remove(key)
                null
            }
        }
    }

    private fun storeCache(
        modeCfg: ModeConfig,
        systemPrompt: String,
        cleanedInput: String,
        usedModel: String,
        coreText: String,
    ) {
        if (coreText.isBlank()) return
        val key = cacheKey(modeCfg, systemPrompt, cleanedInput) ?: return
        synchronized(lock) {
            fastCache[key] = CacheEntry(clockMs() + FAST_CACHE_TTL_MS, usedModel, coreText)
        }
    }

    private fun postOnce(
        key: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        wrappedContents: String,
        timeoutS: Double,
    ): Pair<JSONObject, String> {
        val modelName = modeCfg.model.trim()
        val effectiveTimeoutMs = max(10_000L, (timeoutS * 1000.0).toLong())
        val client = httpClient.newBuilder()
            .callTimeout(effectiveTimeoutMs + 2_000L, TimeUnit.MILLISECONDS)
            .readTimeout(effectiveTimeoutMs, TimeUnit.MILLISECONDS)
            .build()
        val url = "${baseUrl.trimEnd('/')}/models/$modelName:generateContent"

        fun execute(includeThinking: Boolean): okhttp3.Response {
            val payload = buildGeminiPayload(modeCfg, systemPrompt, wrappedContents, includeThinking)
            val body = payload.toString().toRequestBody(JSON_MEDIA_TYPE)
            val req = Request.Builder()
                .url(url)
                .header("x-goog-api-key", key)
                .header("Content-Type", "application/json")
                .post(body)
                .build()
            return client.newCall(req).execute()
        }

        val includeThinking = shouldIncludeThinking(modelName)
        var thinkingNote = ""
        val firstResp = execute(includeThinking)
        val firstCode = firstResp.code
        val firstBody = firstResp.use { it.body?.string().orEmpty() }
        val hasThinking = includeThinking && buildRestThinkingConfig(modelName, modeCfg.powerLevel) != null

        val finalBody: String
        if (firstCode == 400 && hasThinking && isThinkingConfigError(firstBody)) {
            markNoThinking(modelName)
            thinkingNote = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
            val retryResp = execute(false)
            val retryCode = retryResp.code
            val retryBody = retryResp.use { it.body?.string().orEmpty() }
            if (retryCode >= 400) {
                throw LlmApiException("$retryCode ${retryBody.take(240)}", retryCode)
            }
            finalBody = retryBody
        } else if (firstCode >= 400) {
            throw LlmApiException("$firstCode ${firstBody.take(240)}", firstCode)
        } else {
            finalBody = firstBody
        }
        return JSONObject(finalBody) to thinkingNote
    }

    override fun processText(
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double?,
    ): CorrectionResult = processText(text, modeCfg, systemPrompt, timeoutS, ttftTimeoutMs = null, skipModelFallbackOn429 = false)

    fun processText(
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double?,
        ttftTimeoutMs: Long?,
        skipModelFallbackOn429: Boolean = false,
        apiKeyOverride: String? = null,
    ): CorrectionResult {
        val key = apiKeyOverride?.trim() ?: currentKey()
        if (key.isEmpty()) {
            throw RuntimeException("Clé API Gemini manquante. Ajoute-la dans Moteur & Clés.")
        }
        val modelName = modeCfg.model.trim()
        if (modelName.isEmpty()) {
            throw RuntimeException("Aucun modèle Gemini configuré pour ce mode.")
        }

        val cleanedInput = text.trim()
        val cached = lookupCache(modeCfg, systemPrompt, cleanedInput)
        if (cached != null) {
            return CorrectionResult(
                text = LlmCommon.preserveSurroundingWhitespace(text, cached.second),
                model = cached.first,
                latencyMs = 0L,
                finalSystemPrompt = systemPrompt,
                fallbackNote = "Cache local (0 jeton)",
                provider = LlmCommon.PROVIDER_GEMINI,
                rawOutput = cached.second,
            )
        }

        val effectiveTimeout = timeoutS ?: if (modeCfg.name == "reformulate") 35.0 else 12.0
        val wrapped = LlmCommon.wrapUserText(cleanedInput)
        val fallbackModels = pickFallbackModels(modelName, modeCfg.name)
        val (firstModel, remainingFallbacks, directNote) = planAttemptOrder(modelName, fallbackModels)
        val firstCfg = if (directNote.isNotEmpty()) {
            modeCfg.copy(
                model = firstModel,
                powerLevel = capFallbackPower(modeCfg.powerLevel, firstModel, modeCfg.name),
            )
        } else {
            modeCfg
        }
        val firstTimeout = if (directNote.isNotEmpty()) {
            computeFallbackTimeout(modeCfg, effectiveTimeout)
        } else {
            computePrimaryTimeout(modeCfg, effectiveTimeout, remainingFallbacks.isNotEmpty())
        }

        var usedModel = firstModel
        var fallbackNote = ""
        val startMs = clockMs()
        var streamResult: SseStreamReader.StreamResult? = null
        var data: JSONObject? = null

        fun callModel(cfg: ModeConfig, tOut: Double): Triple<JSONObject?, SseStreamReader.StreamResult?, String> {
            return if (ttftTimeoutMs != null && ttftTimeoutMs > 0L) {
                postStreamingOrJson(key, cfg, systemPrompt, wrapped, tOut, ttftTimeoutMs)
            } else {
                val (respData, thinkingNote) = postOnce(key, cfg, systemPrompt, wrapped, tOut)
                Triple(respData, null, thinkingNote)
            }
        }

        try {
            val (respData, sr, thinkingNote) = callModel(firstCfg, firstTimeout)
            data = respData
            streamResult = sr
            fallbackNote = when {
                directNote.isNotEmpty() && thinkingNote.isNotEmpty() -> "$directNote — $thinkingNote"
                directNote.isNotEmpty() -> directNote
                else -> thinkingNote
            }
        } catch (exc: Exception) {
            val notFound = isModelNotFoundError(exc)
            val isQuota = isQuotaError(exc)
            val transient = isTransientOverloadError(exc)
            if (notFound) {
                markModelNotFound(firstModel)
            } else if (transient && !(skipModelFallbackOn429 && isQuota)) {
                markModelCooldown(firstModel, exc)
            }
            if ((skipModelFallbackOn429 && isQuota) || remainingFallbacks.isEmpty() || (!notFound && !transient)) {
                throw exc
            }
            val primaryReason = fallbackReasonLabel(exc)
            var lastExc: Exception = exc
            val fbTimeout = computeFallbackTimeout(modeCfg, effectiveTimeout)
            for (fbModel in remainingFallbacks) {
                val fbCfg = modeCfg.copy(
                    model = fbModel,
                    powerLevel = capFallbackPower(modeCfg.powerLevel, fbModel, modeCfg.name),
                )
                try {
                    val (fbData, fbSr, thinkingNote) = callModel(fbCfg, fbTimeout)
                    data = fbData
                    streamResult = fbSr
                    usedModel = fbModel
                    fallbackNote = buildString {
                        append("Bascule auto vers $fbModel ($primaryReason $firstModel)")
                        if (thinkingNote.isNotEmpty()) append(" — $thinkingNote")
                    }
                    break
                } catch (fbExc: Exception) {
                    when {
                        isModelNotFoundError(fbExc) -> {
                            markModelNotFound(fbModel)
                            lastExc = fbExc
                        }
                        isTransientOverloadError(fbExc) -> {
                            markModelCooldown(fbModel, fbExc)
                            lastExc = fbExc
                        }
                        else -> throw fbExc
                    }
                }
            }
            if (data == null && streamResult == null) throw lastExc
        }

        val latencyMs = max(0L, clockMs() - startMs)
        val rawOutput = streamResult?.text ?: data?.let { extractGeminiText(it) }.orEmpty()
        if (rawOutput.isBlank()) {
            throw RuntimeException("Réponse vide renvoyée par Gemini.")
        }

        val finalText = LlmCommon.finalizeLlmOutput(text, rawOutput)
        clearModelCooldown(usedModel)
        storeCache(modeCfg, systemPrompt, cleanedInput, usedModel, finalText.trim())
        val usage = data?.optJSONObject("usageMetadata")
        return CorrectionResult(
            text = finalText,
            model = usedModel,
            latencyMs = latencyMs,
            inputTokens = streamResult?.inputTokens ?: (usage?.optInt("promptTokenCount", 0) ?: 0),
            outputTokens = streamResult?.outputTokens ?: (usage?.optInt("candidatesTokenCount", 0) ?: 0),
            thoughtTokens = streamResult?.thoughtTokens ?: (usage?.optInt("thoughtsTokenCount", 0) ?: 0),
            finalSystemPrompt = systemPrompt,
            fallbackNote = fallbackNote,
            provider = LlmCommon.PROVIDER_GEMINI,
            rawOutput = rawOutput,
            ttftMs = streamResult?.ttftMs ?: 0L,
            streamed = streamResult?.streamed ?: false,
        )
    }

    private fun postStreamingOrJson(
        key: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        wrappedContents: String,
        timeoutS: Double,
        ttftTimeoutMs: Long,
    ): Triple<JSONObject?, SseStreamReader.StreamResult?, String> {
        val attemptStartMs = clockMs()
        val modelName = modeCfg.model.trim()
        val effectiveTimeoutMs = max(10_000L, (timeoutS * 1000.0).toLong())
        val client = httpClient.newBuilder()
            .callTimeout(effectiveTimeoutMs + 2_000L, TimeUnit.MILLISECONDS)
            .readTimeout(max(ttftTimeoutMs, 1_500L).coerceAtMost(effectiveTimeoutMs), TimeUnit.MILLISECONDS)
            .build()
        val url = "${baseUrl.trimEnd('/')}/models/$modelName:streamGenerateContent?alt=sse"

        fun execute(includeThinking: Boolean): okhttp3.Response {
            val payload = buildGeminiPayload(modeCfg, systemPrompt, wrappedContents, includeThinking)
            val body = payload.toString().toRequestBody(JSON_MEDIA_TYPE)
            val req = Request.Builder()
                .url(url)
                .header("x-goog-api-key", key)
                .header("Accept", "text/event-stream, application/json")
                .header("Content-Type", "application/json")
                .post(body)
                .build()
            return client.newCall(req).execute()
        }

        val includeThinking = shouldIncludeThinking(modelName)
        var thinkingNote = ""
        var resp = execute(includeThinking)
        val hasThinking = includeThinking && buildRestThinkingConfig(modelName, modeCfg.powerLevel) != null

        if (resp.code == 400 && hasThinking) {
            val errBody = resp.use { it.body?.string().orEmpty() }
            if (isThinkingConfigError(errBody)) {
                markNoThinking(modelName)
                thinkingNote = "Paramètre de réflexion ignoré (non supporté par ce modèle)."
                resp = execute(false)
            } else {
                throw LlmApiException("400 ${errBody.take(240)}", 400)
            }
        }
        if (resp.code >= 400) {
            val code = resp.code
            val errBody = resp.use { it.body?.string().orEmpty() }
            throw LlmApiException("$code ${errBody.take(240)}", code)
        }
        val contentType = resp.header("Content-Type").orEmpty().lowercase()
        if (contentType.contains("text/event-stream")) {
            val sb = StringBuilder()
            var inTok = 0
            var outTok = 0
            var thTok = 0
            val ttft = resp.use { r ->
                SseStreamReader.readLinesWithTtft(r, attemptStartMs, ttftTimeoutMs, clockMs) { jsonStr, markFirst ->
                    val chunk = try { JSONObject(jsonStr) } catch (_: Exception) { return@readLinesWithTtft }
                    val txt = extractGeminiText(chunk)
                    if (txt.isNotEmpty()) {
                        markFirst()
                        sb.append(txt)
                    } else if (hasGeminiThoughtPart(chunk)) {
                        markFirst()
                    }
                    chunk.optJSONObject("usageMetadata")?.let { u ->
                        inTok = max(inTok, u.optInt("promptTokenCount", 0))
                        outTok = max(outTok, u.optInt("candidatesTokenCount", 0))
                        thTok = max(thTok, u.optInt("thoughtsTokenCount", 0))
                    }
                }
            }
            return Triple(
                null,
                SseStreamReader.StreamResult(sb.toString(), ttft, true, inTok, outTok, thTok, modelName),
                thinkingNote,
            )
        }
        val rawBody = resp.use { it.body?.string().orEmpty() }
        return Triple(JSONObject(rawBody), null, thinkingNote)
    }

    override fun listAvailableModels(): List<String> {
        val key = currentKey()
        if (key.isEmpty()) {
            throw RuntimeException("Clé API Gemini manquante. Ajoute-la dans l'onglet API & Modes.")
        }
        val url = "${baseUrl.trimEnd('/')}/models?pageSize=100"
        val req = Request.Builder()
            .url(url)
            .header("x-goog-api-key", key)
            .get()
            .build()
        val resp = httpClient.newCall(req).execute()
        val code = resp.code
        val body = resp.use { it.body?.string().orEmpty() }
        if (code >= 400) {
            throw LlmApiException("$code ${body.take(240)}", code)
        }
        val json = JSONObject(body)
        val models = json.optJSONArray("models") ?: JSONArray()
        val discovered = linkedSetOf<String>()
        for (i in 0 until models.length()) {
            val item = models.optJSONObject(i) ?: continue
            val methods = item.optJSONArray("supportedGenerationMethods")
            if (methods != null && methods.length() > 0) {
                var supportsGenerate = false
                for (j in 0 until methods.length()) {
                    if (methods.optString(j) == "generateContent") {
                        supportsGenerate = true
                        break
                    }
                }
                if (!supportsGenerate) continue
            }
            val rawName = item.optString("name", "").removePrefix("models/").trim()
            val low = rawName.lowercase()
            if (rawName.isNotEmpty() && EXCLUDED_MODEL_TOKENS.none { low.contains(it) }) {
                discovered.add(rawName)
            }
        }
        return discovered.toList().sorted()
    }

    override fun testConnection(model: String): Pair<Boolean, String> {
        return try {
            val models = listAvailableModels()
            if (model.isNotBlank() && models.contains(model)) {
                true to "Connexion Gemini réussie (${models.size} modèles détectés, '$model' disponible)."
            } else {
                true to "Connexion Gemini réussie (${models.size} modèles détectés)."
            }
        } catch (exc: Exception) {
            false to "Échec de connexion Gemini : ${formatError(exc)}"
        }
    }

    companion object {
        const val DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
        private val JSON_MEDIA_TYPE = "application/json; charset=utf-8".toMediaType()
        private const val COOLDOWN_QUOTA_MS = 90_000L
        private const val COOLDOWN_TRANSIENT_MS = 45_000L
        private const val FAST_CACHE_TTL_MS = 180_000L
        private const val FAST_CACHE_MAX_ENTRIES = 32

        private val EXCLUDED_MODEL_TOKENS = listOf(
            "embedding", "imagen", "image", "nano-banana", "omni",
            "veo", "tts", "audio", "robotics", "computer-use", "aqa",
        )

        val defaultHttpClient: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(35, TimeUnit.SECONDS)
                .writeTimeout(15, TimeUnit.SECONDS)
                .build()
        }

        fun buildRestThinkingConfig(modelName: String, powerLevel: String): JSONObject? {
            val name = modelName.trim().lowercase()
            val level = powerLevel.trim().lowercase().ifEmpty { "minimal" }
            if (name.contains("gemini-3") || name.contains("gemini-4") || name.contains("helium")) {
                val mapped = when (level) {
                    "off", "minimal" -> "MINIMAL"
                    "low" -> "LOW"
                    "medium" -> "MEDIUM"
                    "high" -> "HIGH"
                    "xhigh" -> "XHIGH"
                    else -> "MINIMAL"
                }
                return JSONObject()
                    .put("thinkingLevel", mapped)
                    .put("includeThoughts", false)
            }
            if (name.contains("gemini-2.5")) {
                val isPro = name.contains("pro")
                val budget = when (level) {
                    "off", "minimal" -> if (isPro) 128 else 0
                    "low" -> 1024
                    "medium" -> 4096
                    "high" -> 8192
                    "xhigh" -> 16384
                    else -> if (isPro) 128 else 0
                }
                return JSONObject()
                    .put("thinkingBudget", budget)
                    .put("includeThoughts", false)
            }
            return null
        }

        fun buildGeminiPayload(
            modeCfg: ModeConfig,
            systemPrompt: String,
            wrappedContents: String,
            includeThinking: Boolean = true,
        ): JSONObject {
            val tcfg = if (includeThinking) {
                buildRestThinkingConfig(modeCfg.model, modeCfg.powerLevel)
            } else {
                null
            }
            var maxOut = max(64, modeCfg.maxOutputTokens)
            val lowLevel = modeCfg.powerLevel.trim().lowercase()
            if (tcfg != null && lowLevel in setOf("low", "medium", "high", "xhigh")) {
                maxOut = max(2048, maxOut)
            }
            val genCfg = JSONObject()
                .put("temperature", modeCfg.temperature.coerceIn(0.0, 2.0))
                .put("maxOutputTokens", maxOut)
            if (tcfg != null) {
                genCfg.put("thinkingConfig", tcfg)
            }
            return JSONObject()
                .put("systemInstruction", JSONObject().put("parts", JSONArray().put(JSONObject().put("text", systemPrompt))))
                .put(
                    "contents",
                    JSONArray().put(
                        JSONObject()
                            .put("role", "user")
                            .put("parts", JSONArray().put(JSONObject().put("text", wrappedContents)))
                    )
                )
                .put("generationConfig", genCfg)
        }

        fun extractGeminiText(data: JSONObject): String {
            val candidates = data.optJSONArray("candidates") ?: return ""
            if (candidates.length() == 0) return ""
            val content = candidates.optJSONObject(0)?.optJSONObject("content") ?: return ""
            val parts = content.optJSONArray("parts") ?: return ""
            val sb = StringBuilder()
            for (i in 0 until parts.length()) {
                val p = parts.optJSONObject(i) ?: continue
                if (p.optBoolean("thought", false)) continue
                sb.append(p.optString("text", ""))
            }
            return sb.toString()
        }

        fun hasGeminiThoughtPart(data: JSONObject): Boolean {
            val candidates = data.optJSONArray("candidates") ?: return false
            if (candidates.length() == 0) return false
            val content = candidates.optJSONObject(0)?.optJSONObject("content") ?: return false
            val parts = content.optJSONArray("parts") ?: return false
            for (i in 0 until parts.length()) {
                val p = parts.optJSONObject(i) ?: continue
                if (p.optBoolean("thought", false)) return true
            }
            return false
        }

        fun pickFallbackModels(primaryModel: String, modeName: String, maxFallbacks: Int = 2): List<String> {
            val primary = primaryModel.trim().lowercase()
            val candidates = if (modeName == "reformulate") {
                listOf("gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
            } else {
                listOf("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.6-flash")
            }
            return candidates.filter { it.lowercase() != primary }.take(maxFallbacks)
        }

        fun capFallbackPower(powerLevel: String, fallbackModel: String, modeName: String): String {
            val lvl = powerLevel.trim().lowercase().ifEmpty { "minimal" }
            if (modeName != "reformulate" || fallbackModel.lowercase().contains("flash-lite")) {
                return if (lvl == "off") "off" else "minimal"
            }
            return if (lvl == "off" || lvl == "minimal") lvl else "low"
        }

        private fun computePrimaryTimeout(modeCfg: ModeConfig, effectiveTimeout: Double, hasFallback: Boolean): Double {
            if (!hasFallback) return effectiveTimeout
            val cap = if (modeCfg.name == "reformulate") {
                val lvl = modeCfg.powerLevel.trim().lowercase()
                if (lvl in setOf("low", "medium", "high", "xhigh")) 25.0 else 18.0
            } else {
                12.0
            }
            return min(effectiveTimeout, cap)
        }

        private fun computeFallbackTimeout(modeCfg: ModeConfig, effectiveTimeout: Double): Double {
            val cap = if (modeCfg.name == "reformulate") 20.0 else 12.0
            return min(effectiveTimeout, cap)
        }

        fun isThinkingConfigError(message: String): Boolean {
            val low = message.lowercase()
            return low.contains("thinking") ||
                low.contains("thinking_level") ||
                low.contains("thinking_budget") ||
                low.contains("thinkingconfig")
        }

        fun isQuotaError(exc: Exception): Boolean {
            val low = exc.message.orEmpty().lowercase()
            val code = (exc as? LlmApiException)?.statusCode ?: 0
            return code == 429 || low.contains("429") || low.contains("resource_exhausted") || low.contains("quota")
        }

        fun isTimeoutError(exc: Exception): Boolean {
            val low = exc.message.orEmpty().lowercase()
            val code = (exc as? LlmApiException)?.statusCode ?: 0
            return code == 504 || low.contains("504") || low.contains("deadline") || low.contains("timed out") || low.contains("timeout")
        }

        fun isModelNotFoundError(exc: Exception): Boolean {
            val low = exc.message.orEmpty().lowercase()
            val code = (exc as? LlmApiException)?.statusCode ?: 0
            return code == 404 || low.contains("404") || low.contains("not found")
        }

        fun isTransientOverloadError(exc: Exception): Boolean {
            if (exc is fr.tuxthographe.android.core.TtftTimeoutException) return true
            val code = (exc as? LlmApiException)?.statusCode ?: 0
            if (code in setOf(429, 500, 503, 504)) return true
            val low = exc.message.orEmpty().lowercase()
            return listOf("503", "504", "unavailable", "deadline", "timed out", "timeout", "ttft", "overloaded", "500", "internal", "429", "resource_exhausted", "quota")
                .any { low.contains(it) }
        }

        private fun fallbackReasonLabel(exc: Exception): String = when {
            isModelNotFoundError(exc) -> "modèle introuvable"
            isQuotaError(exc) -> "quota"
            isTimeoutError(exc) -> "délai dépassé"
            else -> "surcharge"
        }

        fun formatError(exc: Exception): String {
            val raw = exc.message.orEmpty().trim()
            val low = raw.lowercase()
            return when {
                low.contains("429") || low.contains("resource_exhausted") || low.contains("quota") ->
                    "Quota Gemini atteint (429) — réessaie dans quelques secondes ou change de modèle."
                low.contains("504") || low.contains("deadline_exceeded") ->
                    "Délai dépassé côté Gemini (504) — réessaie ou baisse la puissance."
                low.contains("503") || low.contains("unavailable") ->
                    "Serveur Gemini surchargé (503) — réessaie ou change de modèle."
                low.contains("401") || low.contains("403") || low.contains("api_key_invalid") ||
                    low.contains("api key not valid") || low.contains("unauthenticated") ->
                    "Clé API Gemini invalide ou refusée — vérifie-la dans API & Modes."
                low.contains("404") || low.contains("not found") ->
                    "Modèle Gemini introuvable (404) — recharge la liste des modèles."
                low.contains("timeout") || low.contains("timed out") || low.contains("deadline") ->
                    "Délai dépassé — vérifie ta connexion ou augmente le timeout."
                listOf("unable to resolve host", "unknownhost", "connection", "network", "unreachable", "ssl")
                    .any { low.contains(it) } ->
                    "Connexion internet impossible — vérifie ton réseau."
                else -> raw.lines().firstOrNull()?.take(140).orEmpty().ifEmpty { "Erreur inconnue" }
            }
        }
    }
}
