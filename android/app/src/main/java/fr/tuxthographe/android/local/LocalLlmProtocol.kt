package fr.tuxthographe.android.local

import android.os.Bundle

/**
 * Protocole IPC pur entre le processus principal / IME et le processus isolé `:llm`.
 * Aucune préférence partagée : tout le nécessaire transite dans le `Bundle`.
 */
data class LocalLlmRequest(
    val requestId: Long,
    val modelPath: String,
    val modelId: String,
    val systemPrompt: String,
    val userText: String,
    val temperature: Double = 0.1,
    val maxTokens: Int = 1024,
    val disableThinking: Boolean = true,
    val preferGpu: Boolean = true,
    val idleUnloadMs: Long = 120_000L,
)

data class LocalLlmResponse(
    val requestId: Long,
    val ok: Boolean,
    val text: String = "",
    val modelId: String = "",
    val backendUsed: String = "",
    val latencyMs: Long = 0L,
    val fallbackNote: String = "",
    val errorCode: String = "",
    val errorMessage: String = "",
)

object LocalLlmProtocol {
    const val MSG_PING = 1
    const val MSG_PONG = 2
    const val MSG_INFER_REQUEST = 3
    const val MSG_INFER_RESPONSE = 4
    const val MSG_UNLOAD = 5

    const val KEY_REQUEST_ID = "req_id"
    const val KEY_MODEL_PATH = "model_path"
    const val KEY_MODEL_ID = "model_id"
    const val KEY_SYSTEM_PROMPT = "system_prompt"
    const val KEY_USER_TEXT = "user_text"
    const val KEY_TEMPERATURE = "temperature"
    const val KEY_MAX_TOKENS = "max_tokens"
    const val KEY_DISABLE_THINKING = "disable_thinking"
    const val KEY_PREFER_GPU = "prefer_gpu"
    const val KEY_IDLE_UNLOAD_MS = "idle_unload_ms"

    const val KEY_OK = "ok"
    const val KEY_TEXT = "text"
    const val KEY_BACKEND_USED = "backend_used"
    const val KEY_LATENCY_MS = "latency_ms"
    const val KEY_FALLBACK_NOTE = "fallback_note"
    const val KEY_ERROR_CODE = "error_code"
    const val KEY_ERROR_MESSAGE = "error_message"

    fun LocalLlmRequest.toBundle(): Bundle = Bundle().apply {
        putLong(KEY_REQUEST_ID, requestId)
        putString(KEY_MODEL_PATH, modelPath)
        putString(KEY_MODEL_ID, modelId)
        putString(KEY_SYSTEM_PROMPT, systemPrompt)
        putString(KEY_USER_TEXT, userText)
        putDouble(KEY_TEMPERATURE, temperature)
        putInt(KEY_MAX_TOKENS, maxTokens)
        putBoolean(KEY_DISABLE_THINKING, disableThinking)
        putBoolean(KEY_PREFER_GPU, preferGpu)
        putLong(KEY_IDLE_UNLOAD_MS, idleUnloadMs)
    }

    fun requestFromBundle(bundle: Bundle?): LocalLlmRequest? {
        if (bundle == null) return null
        val modelPath = bundle.getString(KEY_MODEL_PATH).orEmpty()
        val userText = bundle.getString(KEY_USER_TEXT).orEmpty()
        if (modelPath.isBlank() || userText.isBlank()) return null
        return LocalLlmRequest(
            requestId = bundle.getLong(KEY_REQUEST_ID, 0L),
            modelPath = modelPath,
            modelId = bundle.getString(KEY_MODEL_ID).orEmpty(),
            systemPrompt = bundle.getString(KEY_SYSTEM_PROMPT).orEmpty(),
            userText = userText,
            temperature = bundle.getDouble(KEY_TEMPERATURE, 0.1),
            maxTokens = bundle.getInt(KEY_MAX_TOKENS, 1024).coerceIn(64, 4096),
            disableThinking = bundle.getBoolean(KEY_DISABLE_THINKING, true),
            preferGpu = bundle.getBoolean(KEY_PREFER_GPU, true),
            idleUnloadMs = bundle.getLong(KEY_IDLE_UNLOAD_MS, 120_000L).coerceAtLeast(15_000L),
        )
    }

    fun LocalLlmResponse.toBundle(): Bundle = Bundle().apply {
        putLong(KEY_REQUEST_ID, requestId)
        putBoolean(KEY_OK, ok)
        putString(KEY_TEXT, text)
        putString(KEY_MODEL_ID, modelId)
        putString(KEY_BACKEND_USED, backendUsed)
        putLong(KEY_LATENCY_MS, latencyMs)
        putString(KEY_FALLBACK_NOTE, fallbackNote)
        putString(KEY_ERROR_CODE, errorCode)
        putString(KEY_ERROR_MESSAGE, errorMessage)
    }

    fun responseFromBundle(bundle: Bundle?): LocalLlmResponse {
        if (bundle == null) {
            return LocalLlmResponse(
                requestId = 0L,
                ok = false,
                errorCode = "TUX-LOC-OOM",
                errorMessage = "Réponse vide du moteur local isolé.",
            )
        }
        return LocalLlmResponse(
            requestId = bundle.getLong(KEY_REQUEST_ID, 0L),
            ok = bundle.getBoolean(KEY_OK, false),
            text = bundle.getString(KEY_TEXT).orEmpty(),
            modelId = bundle.getString(KEY_MODEL_ID).orEmpty(),
            backendUsed = bundle.getString(KEY_BACKEND_USED).orEmpty(),
            latencyMs = bundle.getLong(KEY_LATENCY_MS, 0L),
            fallbackNote = bundle.getString(KEY_FALLBACK_NOTE).orEmpty(),
            errorCode = bundle.getString(KEY_ERROR_CODE).orEmpty(),
            errorMessage = bundle.getString(KEY_ERROR_MESSAGE).orEmpty(),
        )
    }

    fun stripThinkTags(raw: String): String {
        return raw.replace(Regex("<think>[\\s\\S]*?</think>\\s*", RegexOption.IGNORE_CASE), "").trim()
    }
}
