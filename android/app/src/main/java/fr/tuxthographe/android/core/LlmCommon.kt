package fr.tuxthographe.android.core

data class ProviderSpec(
    val id: String,
    val label: String,
    val shortLabel: String,
    val keyHelp: String,
    val defaultFastModel: String,
    val defaultReformulateModel: String,
    val presetModels: List<String>,
)

data class OpenAiCompatPreset(
    val id: String,
    val label: String,
    val shortLabel: String,
    val baseUrl: String,
    val defaultFastModel: String,
    val defaultReformulateModel: String,
    val keyUrl: String,
    val privacyNote: String,
    val keyHint: String,
)

data class CorrectionResult(
    val text: String,
    val model: String,
    val latencyMs: Long,
    val inputTokens: Int = 0,
    val outputTokens: Int = 0,
    val thoughtTokens: Int = 0,
    val finalSystemPrompt: String = "",
    val fallbackNote: String = "",
    val provider: String = "",
    val rawOutput: String = "",
    val ttftMs: Long = 0L,
    val attempts: List<AttemptMetric> = emptyList(),
    val errorCode: String = "",
    val streamed: Boolean = false,
    val engineKind: String = "cloud",
)

data class SkipDecision(
    val shouldSkip: Boolean,
    val reason: String = "",
)

object LlmCommon {
    const val PROVIDER_GEMINI = "gemini"
    const val PROVIDER_CLAUDE = "claude"
    const val PROVIDER_OPENAI_COMPAT = "openai_compatible"
    const val PROVIDER_LOCAL_GRAMMALECTE = "local_grammalecte"
    const val PROVIDER_LOCAL_LLM = "local_llm"

    val PROVIDER_ORDER: List<String> = listOf(
        PROVIDER_GEMINI,
        PROVIDER_CLAUDE,
        PROVIDER_OPENAI_COMPAT,
    )

    val PRESET_GEMINI_MODELS: List<String> = listOf(
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-4-hydrogen",
        "gemini-4-helium",
        "gemini-helium",
        "gemini-3.1-flash-lite",
        "gemini-3.8-flash",
    )

    val PRESET_CLAUDE_MODELS: List<String> = listOf(
        "claude-haiku-5-5",
        "claude-sonnet-5-6",
        "claude-opus-5-6",
        "claude-haiku-4-5",
        "claude-sonnet-4-6",
        "claude-opus-4-6",
    )

    val PRESET_OPENAI_COMPAT_MODELS: List<String> = listOf(
        "mistral-small-latest",
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "qwen/qwen3-32b",
        "gpt-4o-mini",
        "gpt-4o",
        "gpt-4.1-mini",
        "gpt-4.1",
        "llama3.2",
    )

    val OPENAI_COMPAT_PRESETS: Map<String, OpenAiCompatPreset> = linkedMapOf(
        "mistral" to OpenAiCompatPreset(
            id = "mistral",
            label = "Mistral AI (gratuit · RGPD)",
            shortLabel = "Mistral",
            baseUrl = "https://api.mistral.ai/v1",
            defaultFastModel = "mistral-small-latest",
            defaultReformulateModel = "mistral-small-latest",
            keyUrl = "https://console.mistral.ai/api-keys",
            privacyNote = "Français (RGPD). Offre gratuite : pense à désactiver le partage anonyme dans Admin → Privacy.",
            keyHint = "Colle ta clé Mistral",
        ),
        "groq" to OpenAiCompatPreset(
            id = "groq",
            label = "Groq (gratuit · vie privée)",
            shortLabel = "Groq",
            baseUrl = "https://api.groq.com/openai/v1",
            defaultFastModel = "llama-3.1-8b-instant",
            defaultReformulateModel = "llama-3.3-70b-versatile",
            keyUrl = "https://console.groq.com/keys",
            privacyNote = "Gratuit sans carte. N'entraîne pas sur tes textes (option zéro conservation dispo).",
            keyHint = "Colle ta clé Groq (gsk_…)",
        ),
        "openai" to OpenAiCompatPreset(
            id = "openai",
            label = "OpenAI (payant)",
            shortLabel = "OpenAI",
            baseUrl = "https://api.openai.com/v1",
            defaultFastModel = "gpt-4o-mini",
            defaultReformulateModel = "gpt-4o",
            keyUrl = "https://platform.openai.com/api-keys",
            privacyNote = "Payant (carte bancaire requise).",
            keyHint = "Colle ta clé OpenAI (sk-…)",
        ),
    )

    fun detectCompatPresetFromApiKey(rawKey: String?): String? {
        val key = rawKey.orEmpty().trim()
        return when {
            key.startsWith("gsk_") -> "groq"
            else -> null
        }
    }

    val PROVIDER_SPECS: Map<String, ProviderSpec> = linkedMapOf(
        PROVIDER_GEMINI to ProviderSpec(
            id = PROVIDER_GEMINI,
            label = "Google Gemini",
            shortLabel = "Gemini",
            keyHelp = "1. Touche « Obtenir une clé » → connecte ton compte Google.\n2. Touche « Create API key » puis copie la clé (AIza…).\n3. Reviens ici et touche « Coller ».",
            defaultFastModel = "gemini-3.5-flash-lite",
            defaultReformulateModel = "gemini-3.6-flash",
            presetModels = PRESET_GEMINI_MODELS,
        ),
        PROVIDER_CLAUDE to ProviderSpec(
            id = PROVIDER_CLAUDE,
            label = "Anthropic Claude",
            shortLabel = "Claude",
            keyHelp = "Payant (carte bancaire requise). 1. Ouvre console.anthropic.com.\n2. Ajoute un crédit et crée une clé (sk-ant-…).\n3. Reviens ici et touche « Coller ».",
            defaultFastModel = "claude-haiku-5-5",
            defaultReformulateModel = "claude-sonnet-5-6",
            presetModels = PRESET_CLAUDE_MODELS,
        ),
        PROVIDER_OPENAI_COMPAT to ProviderSpec(
            id = PROVIDER_OPENAI_COMPAT,
            label = "OpenAI / Local",
            shortLabel = "OpenAI-compat",
            keyHelp = "Compatible Mistral, Groq, OpenAI, OpenRouter ou Ollama (clé optionnelle en local).",
            defaultFastModel = "gpt-4o-mini",
            defaultReformulateModel = "gpt-4o",
            presetModels = PRESET_OPENAI_COMPAT_MODELS,
        ),
    )

    val POWER_LEVELS: List<Pair<String, String>> = listOf(
        "off" to "Désactivé (ultra-rapide)",
        "minimal" to "Minimal (rapide)",
        "low" to "Faible",
        "medium" to "Équilibré",
        "high" to "Profond (précis)",
        "xhigh" to "Ultra-profond (maximum)",
    )

    private val BARE_URL_RE = Regex("^(https?://|www\\.)\\S+$", RegexOption.IGNORE_CASE)
    private val WRAP_TAG_START_RE = Regex("^\\s*<texte>\\s*\\r?\\n?", RegexOption.IGNORE_CASE)
    private val WRAP_TAG_END_RE = Regex("\\r?\\n?\\s*</texte>\\s*$", RegexOption.IGNORE_CASE)

    fun normalizeProviderId(provider: String?): String {
        val raw = provider.orEmpty().trim().lowercase()
        return when (raw) {
            "claude", "anthropic" -> PROVIDER_CLAUDE
            "openai_compatible", "openai", "ollama", "local", "compat" -> PROVIDER_OPENAI_COMPAT
            else -> PROVIDER_GEMINI
        }
    }

    fun getProviderSpec(provider: String?): ProviderSpec {
        return PROVIDER_SPECS[normalizeProviderId(provider)] ?: PROVIDER_SPECS.getValue(PROVIDER_GEMINI)
    }

    fun getProviderLabel(provider: String?, short: Boolean = false): String {
        val spec = getProviderSpec(provider)
        return if (short) spec.shortLabel else spec.label
    }

    fun defaultModelsForProvider(provider: String?): Pair<String, String> {
        val spec = getProviderSpec(provider)
        return spec.defaultFastModel to spec.defaultReformulateModel
    }

    fun presetModelsForProvider(provider: String?): List<String> {
        return getProviderSpec(provider).presetModels.toList()
    }

    fun modelLooksLikeProvider(modelName: String?): String {
        val low = modelName.orEmpty().trim().lowercase()
        if (low.isEmpty()) return ""
        if (low.startsWith("gemini")) return PROVIDER_GEMINI
        if (low.startsWith("claude")) return PROVIDER_CLAUDE
        if (
            low.startsWith("gpt-") ||
            low.startsWith("o1") ||
            low.startsWith("o3") ||
            low.startsWith("o4") ||
            low.startsWith("mistral") ||
            low.startsWith("llama") ||
            low.startsWith("qwen") ||
            low.startsWith("deepseek")
        ) {
            return PROVIDER_OPENAI_COMPAT
        }
        return ""
    }

    fun shouldSkipText(text: String?): SkipDecision {
        val stripped = text.orEmpty().trim()
        if (stripped.isEmpty()) {
            return SkipDecision(true, "Texte vide")
        }
        if (BARE_URL_RE.matches(stripped)) {
            return SkipDecision(true, "URL seule — rien à corriger")
        }
        val alphaCount = stripped.count { it.isLetter() }
        if (alphaCount < 2) {
            return SkipDecision(true, "Pas assez de texte à corriger")
        }
        return SkipDecision(false, "")
    }

    fun stripOuterCodeFence(original: String, output: String): String {
        val origStripped = original.trim()
        val outStripped = output.trim()
        if (origStripped.startsWith("```") || !outStripped.startsWith("```")) {
            return output
        }
        val lines = outStripped.lines()
        return if (lines.size >= 3 && lines.last().trim() == "```") {
            lines.subList(1, lines.size - 1).joinToString("\n")
        } else {
            output
        }
    }

    fun stripWrapperTags(original: String, output: String): String {
        val origLow = original.lowercase()
        if (!origLow.contains("<texte>") &&
            WRAP_TAG_START_RE.containsMatchIn(output) &&
            WRAP_TAG_END_RE.containsMatchIn(output)
        ) {
            val noStart = WRAP_TAG_START_RE.replaceFirst(output, "")
            return WRAP_TAG_END_RE.replaceFirst(noStart, "")
        }
        return output
    }

    fun preserveSurroundingWhitespace(original: String, corrected: String): String {
        if (original.isEmpty()) return corrected
        if (original.trim().isEmpty()) return original
        val leadingEnd = original.indexOfFirst { !it.isWhitespace() }.coerceAtLeast(0)
        val trailingStart = (original.indexOfLast { !it.isWhitespace() } + 1).coerceAtMost(original.length)
        val leading = original.substring(0, leadingEnd)
        val trailing = original.substring(trailingStart)
        return "$leading${corrected.trim()}$trailing"
    }

    fun detectProviderFromApiKey(rawKey: String?): String? {
        val key = rawKey.orEmpty().trim()
        if (key.length < 8) return null
        return when {
            key.startsWith("AIza") || key.startsWith("AQ.") -> PROVIDER_GEMINI
            key.startsWith("sk-ant-") -> PROVIDER_CLAUDE
            key.startsWith("gsk_") || key.startsWith("sk-") || key.startsWith("xai-") -> PROVIDER_OPENAI_COMPAT
            else -> null
        }
    }

    fun finalizeLlmOutput(
        originalText: String,
        rawOutput: String,
        naturalStyleCleanup: Boolean = false,
    ): String {
        val cleanedInput = originalText.trim()
        val unwrapped = stripWrapperTags(cleanedInput, rawOutput)
        val unfenced = stripOuterCodeFence(cleanedInput, unwrapped)
        val cleaned = stripWrapperTags(cleanedInput, unfenced)
        val styled = if (naturalStyleCleanup) {
            NaturalStyle.cleanLlmTypography(cleanedInput, cleaned, enabled = true, normalizeApostrophes = false)
        } else {
            cleaned
        }
        return preserveSurroundingWhitespace(originalText, styled)
    }

    fun wrapUserText(text: String): String {
        return "<texte>\n${text.trim()}\n</texte>"
    }
}
