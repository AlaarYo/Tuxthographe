package fr.tuxthographe.android.llm

import fr.tuxthographe.android.core.AppContext
import fr.tuxthographe.android.core.AppDefaults
import fr.tuxthographe.android.core.ContextProfile
import fr.tuxthographe.android.core.ContextResolver
import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.HistoryEntry
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.data.ConfigRepository
import fr.tuxthographe.android.data.SecretStore
import fr.tuxthographe.android.data.UndoStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

sealed class RouteOutcome {
    data class Success(
        val result: CorrectionResult,
        val context: AppContext,
        val modeName: String,
    ) : RouteOutcome()

    data class Skipped(val reason: String) : RouteOutcome()
    data class Failure(val userMessage: String, val rawError: String) : RouteOutcome()
}

class LlmRouter(
    private val configRepo: ConfigRepository,
    private val secretStore: SecretStore,
) {
    private val geminiClient = GeminiClient()
    private val claudeClient = ClaudeClient()
    private val openAiClient = OpenAICompatClient()

    private fun engineFor(provider: String): LlmEngine {
        val pid = LlmCommon.normalizeProviderId(provider)
        val cfg = configRepo.loadConfig()
        val key = secretStore.getApiKey(pid)
        return when (pid) {
            LlmCommon.PROVIDER_CLAUDE -> claudeClient.also { it.setApiKey(key) }
            LlmCommon.PROVIDER_OPENAI_COMPAT -> openAiClient.also {
                it.setApiKey(key)
                it.setBaseUrl(cfg.openaiBaseUrl)
            }
            else -> geminiClient.also { it.setApiKey(key) }
        }
    }

    fun formatProviderError(provider: String, exc: Exception): String {
        return when (LlmCommon.normalizeProviderId(provider)) {
            LlmCommon.PROVIDER_CLAUDE -> ClaudeClient.formatError(exc)
            LlmCommon.PROVIDER_OPENAI_COMPAT -> OpenAICompatClient.formatError(exc)
            else -> GeminiClient.formatError(exc)
        }
    }

    suspend fun process(
        text: String,
        modeName: String = "fast",
        sourcePackage: String = "",
        sourceAppLabel: String = "",
        overrideProfileId: String? = null,
        extraContextHint: String = "",
    ): RouteOutcome = withContext(Dispatchers.IO) {
        val skip = LlmCommon.shouldSkipText(text)
        if (skip.shouldSkip) {
            return@withContext RouteOutcome.Skipped(skip.reason)
        }
        val config = configRepo.loadConfig()
        val modeCfg = config.getMode(modeName)
        val provider = config.getModeProvider(modeName)
        val isLocalOpenAi = provider == LlmCommon.PROVIDER_OPENAI_COMPAT &&
            (config.openaiBaseUrl.contains("127.0.0.1") ||
                config.openaiBaseUrl.contains("localhost") ||
                config.openaiBaseUrl.contains("192.168.") ||
                config.openaiBaseUrl.contains("10.") ||
                config.openaiBaseUrl.contains("172."))
        if (secretStore.getApiKey(provider).isBlank() && !isLocalOpenAi) {
            val label = LlmCommon.getProviderLabel(provider, short = true)
            return@withContext RouteOutcome.Failure(
                userMessage = "Clé API $label manquante — configure-la dans l'onglet API & Modes.",
                rawError = "Missing API key for $provider",
            )
        }

        val resolvedCtx: AppContext
        val profile: ContextProfile
        if (!overrideProfileId.isNullOrBlank()) {
            profile = config.getProfileById(overrideProfileId)
            resolvedCtx = AppContext(
                packageName = sourcePackage,
                appLabel = sourceAppLabel,
                profileId = profile.id,
                profileLabel = profile.label,
                profileInstruction = profile.instruction,
                matchedKeyword = "manuel",
            )
        } else {
            resolvedCtx = ContextResolver.buildContext(
                sourcePackage,
                sourceAppLabel,
                config.profiles,
                extraHint = extraContextHint,
            )
            profile = config.getProfileById(resolvedCtx.profileId)
        }

        val systemPrompt = AppDefaults.renderSystemPrompt(
            modeCfg = modeCfg,
            profile = profile,
            personalDictionary = config.personalDictionary,
            appName = resolvedCtx.displaySource,
            includeWindowTitle = false,
        )

        return@withContext try {
            val result = engineFor(provider).processText(
                text = text,
                modeCfg = modeCfg,
                systemPrompt = systemPrompt,
                timeoutS = config.getTimeoutS(modeName).toDouble(),
            )
            if (config.persistHistory) {
                configRepo.addHistoryEntry(
                    HistoryEntry(
                        timestampMs = System.currentTimeMillis(),
                        modeName = modeCfg.name,
                        modeLabel = modeCfg.label,
                        appSource = resolvedCtx.displaySource,
                        profileId = resolvedCtx.profileId,
                        profileLabel = resolvedCtx.profileLabel,
                        provider = provider,
                        model = result.model,
                        latencyMs = result.latencyMs,
                        inputTokens = result.inputTokens,
                        outputTokens = result.outputTokens,
                        originalText = text.take(500),
                        correctedText = result.text.take(500),
                        fallbackNote = result.fallbackNote,
                    )
                )
            }
            if (sourcePackage.isNotBlank() && result.text != text) {
                UndoStore.save(sourcePackage, text, result.text)
            }
            RouteOutcome.Success(result, resolvedCtx, modeCfg.name)
        } catch (exc: Exception) {
            RouteOutcome.Failure(
                userMessage = formatProviderError(provider, exc),
                rawError = exc.message.orEmpty(),
            )
        }
    }

    private fun buildEphemeralEngine(
        provider: String,
        tempKey: String?,
        tempBaseUrl: String?,
    ): LlmEngine {
        val pid = LlmCommon.normalizeProviderId(provider)
        val cfg = configRepo.loadConfig()
        val key = tempKey ?: secretStore.getApiKey(pid)
        val baseUrl = tempBaseUrl ?: cfg.openaiBaseUrl
        return when (pid) {
            LlmCommon.PROVIDER_CLAUDE -> ClaudeClient(apiKey = key)
            LlmCommon.PROVIDER_OPENAI_COMPAT -> OpenAICompatClient(apiKey = key, baseUrl = baseUrl)
            else -> GeminiClient(apiKey = key)
        }
    }

    suspend fun testConnection(provider: String, model: String, tempKey: String? = null, tempBaseUrl: String? = null): Pair<Boolean, String> =
        withContext(Dispatchers.IO) {
            val pid = LlmCommon.normalizeProviderId(provider)
            val engine = if (tempKey != null || tempBaseUrl != null) {
                buildEphemeralEngine(pid, tempKey, tempBaseUrl)
            } else {
                engineFor(pid)
            }
            engine.testConnection(model)
        }

    suspend fun listModels(provider: String, tempKey: String? = null, tempBaseUrl: String? = null): Result<List<String>> =
        withContext(Dispatchers.IO) {
            try {
                val pid = LlmCommon.normalizeProviderId(provider)
                val engine = if (tempKey != null || tempBaseUrl != null) {
                    buildEphemeralEngine(pid, tempKey, tempBaseUrl)
                } else {
                    engineFor(pid)
                }
                Result.success(engine.listAvailableModels())
            } catch (exc: Exception) {
                Result.failure(exc)
            }
        }
}
