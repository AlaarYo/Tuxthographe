package fr.tuxthographe.android.llm

import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.ModeConfig

interface LlmEngine {
    val providerId: String

    fun processText(
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double? = null,
    ): CorrectionResult

    fun listAvailableModels(): List<String>

    fun testConnection(model: String = ""): Pair<Boolean, String>
}

class LlmApiException(
    message: String,
    val statusCode: Int = 0,
) : RuntimeException(message)

/**
 * Assistant léger de lecture SSE incrémentale avec mesure du TTFT.
 * Utilisé par Gemini, Claude et OpenAI-compat quand le serveur répond en `text/event-stream`.
 */
object SseStreamReader {
    data class StreamResult(
        val text: String,
        val ttftMs: Long,
        val streamed: Boolean,
        val inputTokens: Int = 0,
        val outputTokens: Int = 0,
        val thoughtTokens: Int = 0,
        val model: String = "",
    )

    fun readLinesWithTtft(
        response: okhttp3.Response,
        startMs: Long,
        ttftLimitMs: Long,
        clockMs: () -> Long,
        onDataLine: (data: String, onFirstUsefulContent: () -> Unit) -> Unit,
    ): Long {
        val body = response.body ?: return 0L
        var ttftMs = 0L
        val markFirst: () -> Unit = {
            if (ttftMs == 0L) {
                ttftMs = maxOf(1L, clockMs() - startMs)
            }
        }
        val reader = body.byteStream().bufferedReader(Charsets.UTF_8)
        while (true) {
            if (ttftMs == 0L && ttftLimitMs > 0L && (clockMs() - startMs) > ttftLimitMs) {
                throw fr.tuxthographe.android.core.TtftTimeoutException(
                    "Aucun premier octet reçu en ${ttftLimitMs} ms.",
                    ttftLimitMs = ttftLimitMs,
                )
            }
            val line = reader.readLine() ?: break
            val trimmed = line.trim()
            if (trimmed.startsWith("data:")) {
                val data = trimmed.substring(5).trim()
                if (data.isNotEmpty() && data != "[DONE]") {
                    onDataLine(data, markFirst)
                }
            }
        }
        return ttftMs
    }
}
