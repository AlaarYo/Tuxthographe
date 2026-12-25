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
