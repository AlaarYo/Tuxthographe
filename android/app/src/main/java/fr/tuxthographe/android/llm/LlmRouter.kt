package fr.tuxthographe.android.llm

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.AppContext
import fr.tuxthographe.android.core.AppDefaults
import fr.tuxthographe.android.core.AttemptMetric
import fr.tuxthographe.android.core.ContextProfile
import fr.tuxthographe.android.core.ContextResolver
import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.ErrorCatalog
import fr.tuxthographe.android.core.HistoryEntry
import fr.tuxthographe.android.core.KeyPoolManager
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.ModeConfig
import fr.tuxthographe.android.core.NaturalStyle
import fr.tuxthographe.android.core.PrivacyBlacklist
import fr.tuxthographe.android.data.ApiKeyStore
import fr.tuxthographe.android.data.ConfigRepository
import fr.tuxthographe.android.data.UndoStore
import fr.tuxthographe.android.local.GrammalecteRunner
import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.HardwareProfile
import fr.tuxthographe.android.local.LocalLlmClient
import fr.tuxthographe.android.local.LocalLlmRequest
import fr.tuxthographe.android.local.LocalModelCatalog
import fr.tuxthographe.android.local.LocalModelEntry
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

sealed class RouteOutcome {
    data class Success(
        val result: CorrectionResult,
        val context: AppContext,
        val modeName: String,
    ) : RouteOutcome()

    data class Skipped(val reason: String) : RouteOutcome()

    data class Failure(
        val userMessage: String,
        val rawError: String,
        val errorCode: String = "TUX-UNKNOWN",
        val attempts: List<AttemptMetric> = emptyList(),
    ) : RouteOutcome()
}

data class InstalledLocalModel(
    val entry: LocalModelEntry,
    val file: File,
)

/**
 * Routeur hybride v0.5 (Paliers 6 + 7, 100 % rétrocompatible).
 * Ordre de priorité inviolable :
 * 1. Textes vides / URLs seules
 * 2. Liste noire Confidentialité (0 requête Cloud garantie → SLM local → Grammalecte → `TUX-PRIV-BLOCK`)
 * 3. Politique `private_strict` (0 requête Cloud garantie → SLM local → Grammalecte → `TUX-LOC-UNAVAIL`)
 * 4. Batterie faible / mode économie OS (jamais de SLM lourd → Cloud avec avertissement hors liste noire, ou Grammalecte)
 * 5. `local_first` → SLM local → Relais PC (LAN/Tailscale) → Grammalecte / Cloud
 * 6. `auto` / `cloud_first` → Cloud (multi-clés/modèles/fournisseurs) → repli SLM local → Grammalecte
 * 7. Crash/OOM `:llm` (`TUX-LOC-OOM`) → repli transparent Grammalecte si dispo, sinon erreur propre
 */
class LlmRouter(
    private val configProvider: () -> AppConfig,
    private val secretStore: ApiKeyStore,
    private val historyRecorder: (HistoryEntry) -> Unit = {},
    val keyPool: KeyPoolManager = KeyPoolManager(),
    private val networkChecker: () -> Boolean = { true },
    private val geminiClient: GeminiClient = GeminiClient(),
    private val claudeClient: ClaudeClient = ClaudeClient(),
    private val openAiClient: OpenAICompatClient = OpenAICompatClient(),
    private val hardwareProbe: (() -> HardwareProfile)? = null,
    private val grammalecteEngine: GrammalecteRunner? = null,
    private val localLlmClient: LocalLlmClient? = null,
    private val installedLocalModelProvider: ((AppConfig) -> InstalledLocalModel?)? = null,
) {
    constructor(
        configRepo: ConfigRepository,
        secretStore: ApiKeyStore,
        keyPool: KeyPoolManager = KeyPoolManager(),
        networkChecker: () -> Boolean = { true },
        geminiClient: GeminiClient = GeminiClient(),
        claudeClient: ClaudeClient = ClaudeClient(),
        openAiClient: OpenAICompatClient = OpenAICompatClient(),
        hardwareProbe: (() -> HardwareProfile)? = null,
        grammalecteEngine: GrammalecteRunner? = null,
        localLlmClient: LocalLlmClient? = null,
        installedLocalModelProvider: ((AppConfig) -> InstalledLocalModel?)? = null,
    ) : this(
        configProvider = { configRepo.loadConfig() },
        secretStore = secretStore,
        historyRecorder = { configRepo.addHistoryEntry(it) },
        keyPool = keyPool,
        networkChecker = networkChecker,
        geminiClient = geminiClient,
        claudeClient = claudeClient,
        openAiClient = openAiClient,
        hardwareProbe = hardwareProbe,
        grammalecteEngine = grammalecteEngine,
        localLlmClient = localLlmClient,
        installedLocalModelProvider = installedLocalModelProvider,
    )

    private fun configureClient(provider: String, key: String, cfg: AppConfig): LlmEngine {
        val pid = LlmCommon.normalizeProviderId(provider)
        return when (pid) {
            LlmCommon.PROVIDER_CLAUDE -> claudeClient.also { it.setApiKey(key) }
            LlmCommon.PROVIDER_OPENAI_COMPAT -> openAiClient.also {
                it.setApiKey(key)
                it.setBaseUrl(cfg.openaiBaseUrl)
            }
            else -> geminiClient.also { it.setApiKey(key) }
        }
    }

    private fun engineFor(provider: String): LlmEngine {
        val cfg = configProvider()
        val pid = LlmCommon.normalizeProviderId(provider)
        return configureClient(pid, secretStore.getApiKey(pid), cfg)
    }

    fun formatProviderError(provider: String, exc: Throwable): String {
        val asExc = exc as? Exception ?: RuntimeException(exc.message ?: exc::class.java.simpleName, exc)
        return ErrorCatalog.formatCatalogError(asExc, provider = provider)
    }

    private fun adaptModeForProvider(modeCfg: ModeConfig, provider: String, config: AppConfig): ModeConfig {
        val pid = LlmCommon.normalizeProviderId(provider)
        val (fastDef, refDef) = LlmCommon.defaultModelsForProvider(pid)
        val defaultModel = if (modeCfg.name == "reformulate") refDef else fastDef
        val guessed = LlmCommon.modelLooksLikeProvider(modeCfg.model)
        val needsDefault = modeCfg.model.isBlank() ||
            (guessed.isNotEmpty() && guessed != pid) ||
            (pid != config.getModeProvider(modeCfg.name) && guessed != pid)
        return modeCfg.copy(
            model = if (needsDefault) defaultModel else modeCfg.model,
            provider = pid,
        )
    }

    private fun resolveContextAndPrompt(
        config: AppConfig,
        modeCfg: ModeConfig,
        sourcePackage: String,
        sourceAppLabel: String,
        overrideProfileId: String?,
        extraContextHint: String,
    ): Pair<AppContext, String> {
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
            naturalStyleEnabled = config.naturalStyleEnabled,
        )
        return resolvedCtx to systemPrompt
    }

    private fun finalizeSuccess(
        config: AppConfig,
        modeCfg: ModeConfig,
        resolvedCtx: AppContext,
        sourcePackage: String,
        originalText: String,
        rawResult: CorrectionResult,
        notes: List<String>,
        attempts: List<AttemptMetric>,
    ): RouteOutcome.Success {
        val styledText = if (config.naturalStyleEnabled && rawResult.engineKind != LocalModelCatalog.ENGINE_CLASSIC_NO_AI) {
            LlmCommon.preserveSurroundingWhitespace(
                originalText,
                NaturalStyle.cleanLlmTypography(originalText.trim(), rawResult.text.trim(), enabled = true),
            )
        } else {
            rawResult.text
        }
        val mergedNotes = buildList {
            addAll(notes.filter { it.isNotBlank() })
            if (rawResult.fallbackNote.isNotBlank() && rawResult.fallbackNote !in this) {
                add(rawResult.fallbackNote)
            }
        }
        val finalResult = rawResult.copy(
            text = styledText,
            fallbackNote = mergedNotes.joinToString(" · "),
            attempts = attempts.toList(),
        )
        if (config.persistHistory) {
            historyRecorder(
                HistoryEntry(
                    timestampMs = System.currentTimeMillis(),
                    modeName = modeCfg.name,
                    modeLabel = modeCfg.label,
                    appSource = resolvedCtx.displaySource,
                    profileId = resolvedCtx.profileId,
                    profileLabel = resolvedCtx.profileLabel,
                    provider = finalResult.provider,
                    model = finalResult.model,
                    latencyMs = finalResult.latencyMs,
                    inputTokens = finalResult.inputTokens,
                    outputTokens = finalResult.outputTokens,
                    originalText = originalText.take(500),
                    correctedText = finalResult.text.take(500),
                    fallbackNote = finalResult.fallbackNote,
                )
            )
        }
        if (sourcePackage.isNotBlank() && finalResult.text != originalText) {
            UndoStore.save(sourcePackage, originalText, finalResult.text)
        }
        return RouteOutcome.Success(finalResult, resolvedCtx, modeCfg.name)
    }

    private fun tryGrammalecte(
        config: AppConfig,
        modeCfg: ModeConfig,
        resolvedCtx: AppContext,
        sourcePackage: String,
        text: String,
        notes: List<String>,
        attempts: MutableList<AttemptMetric>,
    ): RouteOutcome.Success? {
        val engine = grammalecteEngine ?: return null
        if (!engine.isInstalled()) return null
        val startMs = System.currentTimeMillis()
        return try {
            val res = engine.correct(text, modeCfg.name, config.personalDictionary)
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_LOCAL_GRAMMALECTE,
                    model = res.model,
                    latencyMs = res.latencyMs,
                    outcome = "success",
                )
            )
            finalizeSuccess(config, modeCfg, resolvedCtx, sourcePackage, text, res, notes, attempts)
        } catch (exc: Exception) {
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_LOCAL_GRAMMALECTE,
                    model = "grammalecte-fr-2.3",
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(0L),
                    outcome = "error",
                    errorCode = "TUX-LOC-UNAVAIL",
                    errorDetail = exc.message.orEmpty().take(120),
                )
            )
            null
        }
    }

    private suspend fun tryLocalLlm(
        config: AppConfig,
        modeCfg: ModeConfig,
        resolvedCtx: AppContext,
        sourcePackage: String,
        text: String,
        systemPrompt: String,
        notes: MutableList<String>,
        attempts: MutableList<AttemptMetric>,
        hw: HardwareProfile?,
    ): Pair<RouteOutcome.Success?, String?> {
        val client = localLlmClient ?: return null to null
        val installed = installedLocalModelProvider?.invoke(config) ?: return null to null
        val startMs = System.currentTimeMillis()
        val req = LocalLlmRequest(
            requestId = 0L,
            modelPath = installed.file.absolutePath,
            modelId = installed.entry.id,
            systemPrompt = systemPrompt,
            userText = text,
            temperature = if (modeCfg.name == "reformulate") 0.35 else 0.1,
            maxTokens = modeCfg.maxOutputTokens.coerceIn(128, 2048),
            disableThinking = installed.entry.supportsNoThink,
            preferGpu = hw?.hasVulkan == true,
            idleUnloadMs = (config.localIdleUnloadS.coerceIn(30, 1800) * 1000L),
        )
        val resp = try {
            client.infer(req, timeoutMs = 60_000L)
        } catch (ce: CancellationException) {
            throw ce
        } catch (oom: OutOfMemoryError) {
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_LOCAL_LLM,
                    model = installed.entry.id,
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(0L),
                    outcome = "error",
                    errorCode = "TUX-LOC-OOM",
                    errorDetail = oom.message.orEmpty().take(120),
                )
            )
            return null to "TUX-LOC-OOM"
        } catch (exc: Exception) {
            val code = ErrorCatalog.classifyException(exc).code
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_LOCAL_LLM,
                    model = installed.entry.id,
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(0L),
                    outcome = "error",
                    errorCode = code,
                    errorDetail = exc.message.orEmpty().take(120),
                )
            )
            return null to code
        }

        if (resp.ok && resp.text.isNotBlank()) {
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_LOCAL_LLM,
                    model = resp.modelId.ifBlank { installed.entry.id },
                    latencyMs = resp.latencyMs,
                    outcome = "success",
                )
            )
            val result = CorrectionResult(
                text = LlmCommon.finalizeLlmOutput(text, resp.text, naturalStyleCleanup = false),
                model = resp.modelId.ifBlank { installed.entry.id },
                latencyMs = resp.latencyMs,
                provider = LlmCommon.PROVIDER_LOCAL_LLM,
                fallbackNote = resp.fallbackNote,
                rawOutput = resp.text,
                engineKind = LocalModelCatalog.ENGINE_LOCAL_LLM,
            )
            return finalizeSuccess(config, modeCfg, resolvedCtx, sourcePackage, text, result, notes, attempts) to null
        }

        val errCode = resp.errorCode.ifBlank { "TUX-LOC-UNAVAIL" }
        attempts.add(
            AttemptMetric(
                provider = LlmCommon.PROVIDER_LOCAL_LLM,
                model = installed.entry.id,
                latencyMs = resp.latencyMs,
                outcome = "error",
                errorCode = errCode,
                errorDetail = resp.errorMessage.take(120),
            )
        )
        return null to errCode
    }

    private fun tryPcRelay(
        config: AppConfig,
        modeCfg: ModeConfig,
        resolvedCtx: AppContext,
        sourcePackage: String,
        text: String,
        systemPrompt: String,
        notes: MutableList<String>,
        attempts: MutableList<AttemptMetric>,
    ): RouteOutcome.Success? {
        val relayUrl = config.pcRelayUrl.trim()
        if (relayUrl.isEmpty() || !PrivacyBlacklist.isLocalOpenAiUrl(relayUrl) || !networkChecker()) return null
        val startMs = System.currentTimeMillis()
        return try {
            val relayMode = adaptModeForProvider(modeCfg, LlmCommon.PROVIDER_OPENAI_COMPAT, config)
            val raw = openAiClient.processText(
                text = text,
                modeCfg = relayMode,
                systemPrompt = systemPrompt,
                timeoutS = 20.0,
                ttftTimeoutMs = 10_000L,
                apiKeyOverride = secretStore.getApiKey(LlmCommon.PROVIDER_OPENAI_COMPAT),
                baseUrlOverride = relayUrl,
            )
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_OPENAI_COMPAT,
                    model = raw.model,
                    httpStatus = 200,
                    latencyMs = raw.latencyMs,
                    outcome = "success",
                )
            )
            notes.add("Relais PC")
            finalizeSuccess(
                config, modeCfg, resolvedCtx, sourcePackage, text,
                raw.copy(provider = LlmCommon.PROVIDER_OPENAI_COMPAT, engineKind = LocalModelCatalog.ENGINE_LOCAL_LLM),
                notes, attempts,
            )
        } catch (exc: Exception) {
            attempts.add(
                AttemptMetric(
                    provider = LlmCommon.PROVIDER_OPENAI_COMPAT,
                    model = "pc_relay",
                    latencyMs = (System.currentTimeMillis() - startMs).coerceAtLeast(0L),
                    outcome = "error",
                    errorCode = ErrorCatalog.classifyException(exc).code,
                    errorDetail = exc.message.orEmpty().take(120),
                )
            )
            null
        }
    }

    private fun tryCloudCascade(
        config: AppConfig,
        modeCfg: ModeConfig,
        resolvedCtx: AppContext,
        sourcePackage: String,
        text: String,
        systemPrompt: String,
        notes: MutableList<String>,
        attempts: MutableList<AttemptMetric>,
    ): Pair<RouteOutcome.Success?, RouteOutcome.Failure?> {
        val primaryProvider = config.getModeProvider(modeCfg.name)
        val isLocalPrimary = primaryProvider == LlmCommon.PROVIDER_OPENAI_COMPAT &&
            PrivacyBlacklist.isLocalOpenAiUrl(config.openaiBaseUrl)
        if (!isLocalPrimary && !networkChecker()) {
            val desc = ErrorCatalog.getDescriptor("TUX-NET-OFF")
            return null to RouteOutcome.Failure(
                userMessage = "[${desc.code}] ${desc.title} : ${desc.message}",
                rawError = "network_offline",
                errorCode = desc.code,
                attempts = attempts.toList(),
            )
        }

        val candidateProviders = buildList {
            add(primaryProvider)
            if (config.autoProviderFallback) {
                LlmCommon.PROVIDER_ORDER.filter { it != primaryProvider }.forEach { add(it) }
            }
        }
        val availableProviders = candidateProviders.filter { pid ->
            val keys = secretStore.getApiKeys(pid)
            val isLocal = pid == LlmCommon.PROVIDER_OPENAI_COMPAT && PrivacyBlacklist.isLocalOpenAiUrl(config.openaiBaseUrl)
            keys.isNotEmpty() || isLocal
        }
        if (availableProviders.isEmpty()) {
            val desc = ErrorCatalog.getDescriptor("TUX-API-KEY-MISSING")
            val label = LlmCommon.getProviderLabel(primaryProvider, short = true)
            return null to RouteOutcome.Failure(
                userMessage = "[${desc.code}] Clé API $label manquante — ajoute-la dans Moteur & Clés ou scanne le QR code du PC.",
                rawError = "Missing API key for $primaryProvider",
                errorCode = desc.code,
                attempts = attempts.toList(),
            )
        }

        var lastException: Exception? = null
        var lastProvider = primaryProvider
        var lastErrorCode = "TUX-UNKNOWN"
        var cooldownFallbackCode: String? = null

        for (pid in availableProviders) {
            val isLocal = pid == LlmCommon.PROVIDER_OPENAI_COMPAT && PrivacyBlacklist.isLocalOpenAiUrl(config.openaiBaseUrl)
            val allKeys = secretStore.getApiKeys(pid)
            val keyCandidates: List<Pair<Int, String>> = if (allKeys.isEmpty() && isLocal) {
                listOf(0 to "")
            } else {
                val healthy = keyPool.getAvailableKeys(pid, allKeys)
                if (healthy.isNotEmpty()) {
                    healthy
                } else {
                    if (allKeys.isNotEmpty()) {
                        val allAuthInvalid = allKeys.all { keyPool.getKeyStatus(pid, it).status == "auth_invalid" }
                        cooldownFallbackCode = if (allAuthInvalid) "TUX-API-401" else "TUX-API-429"
                        lastProvider = pid
                    }
                    continue
                }
            }

            val adaptedMode = adaptModeForProvider(modeCfg, pid, config)
            for ((keyIdx, apiKey) in keyCandidates) {
                val client: LlmEngine = when (pid) {
                    LlmCommon.PROVIDER_CLAUDE -> claudeClient
                    LlmCommon.PROVIDER_OPENAI_COMPAT -> openAiClient
                    else -> geminiClient
                }
                val attemptStartMs = System.currentTimeMillis()
                try {
                    val rawResult = invokeClient(
                        client = client,
                        text = text,
                        modeCfg = adaptedMode,
                        systemPrompt = systemPrompt,
                        timeoutS = config.getTimeoutS(modeCfg.name).toDouble(),
                        ttftTimeoutS = config.ttftTimeoutS,
                        skipModelFallbackOn429 = keyCandidates.size > 1 || availableProviders.size > 1,
                        apiKeyOverride = apiKey,
                        baseUrlOverride = if (pid == LlmCommon.PROVIDER_OPENAI_COMPAT) config.openaiBaseUrl else null,
                    )
                    if (apiKey.isNotEmpty()) keyPool.markSuccess(pid, apiKey)
                    attempts.add(
                        AttemptMetric(
                            provider = pid,
                            model = rawResult.model,
                            keyIndex = keyIdx,
                            httpStatus = 200,
                            ttftMs = rawResult.ttftMs,
                            latencyMs = rawResult.latencyMs,
                            outcome = "success",
                            streamed = rawResult.streamed,
                        )
                    )
                    val localNotes = notes.toMutableList()
                    if (pid != primaryProvider) {
                        val targetLabel = LlmCommon.getProviderLabel(pid, short = true)
                        localNotes.add(0, "Bascule auto vers $targetLabel")
                    }
                    if (keyIdx > 0) localNotes.add("Clé de secours #${keyIdx + 1}")
                    val res = finalizeSuccess(
                        config, modeCfg, resolvedCtx, sourcePackage, text,
                        rawResult.copy(provider = pid), localNotes, attempts,
                    )
                    return res to null
                } catch (exc: Exception) {
                    val status = (exc as? LlmApiException)?.statusCode ?: 0
                    val desc = ErrorCatalog.classifyException(exc, provider = pid, statusCodeHint = status)
                    lastException = exc
                    lastProvider = pid
                    lastErrorCode = desc.code
                    attempts.add(
                        AttemptMetric(
                            provider = pid,
                            model = adaptedMode.model,
                            keyIndex = keyIdx,
                            httpStatus = status,
                            latencyMs = maxOf(0L, System.currentTimeMillis() - attemptStartMs),
                            outcome = "error",
                            errorCode = desc.code,
                            errorDetail = exc.message.orEmpty().take(120),
                        )
                    )
                    val isKeyError = desc.code in setOf("TUX-API-429", "TUX-API-401", "TUX-API-402")
                    if (isKeyError && apiKey.isNotEmpty()) {
                        val isSingleKey = keyCandidates.size == 1 && availableProviders.size == 1
                        val (kind, _) = KeyPoolManager.classifyQuotaKind(status, exc.message.orEmpty())
                        if (!(isSingleKey && kind == "rpm")) {
                            keyPool.markQuotaError(pid, apiKey, status, exc.message.orEmpty())
                        }
                        continue
                    }
                    break
                }
            }
        }

        val resolvedErrorCode = if (lastException == null && cooldownFallbackCode != null) {
            cooldownFallbackCode!!
        } else {
            lastErrorCode
        }
        val finalDesc = ErrorCatalog.getDescriptor(resolvedErrorCode)
        val userMsg = if (lastException != null) {
            ErrorCatalog.formatCatalogError(lastException, provider = lastProvider)
        } else {
            "[${finalDesc.code}] ${finalDesc.title} : ${finalDesc.message}"
        }
        return null to RouteOutcome.Failure(
            userMessage = userMsg,
            rawError = lastException?.message.orEmpty(),
            errorCode = finalDesc.code,
            attempts = attempts.toList(),
        )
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
        if (skip.shouldSkip) return@withContext RouteOutcome.Skipped(skip.reason)

        val config = configProvider()
        val modeCfg = config.getMode(modeName)
        val (resolvedCtx, systemPrompt) = resolveContextAndPrompt(
            config, modeCfg, sourcePackage, sourceAppLabel, overrideProfileId, extraContextHint,
        )
        val attempts = mutableListOf<AttemptMetric>()
        val notes = mutableListOf<String>()
        val hw = hardwareProbe?.invoke()
        val batteryLow = hw != null && HardwareProbe.isBatterySaverTriggered(
            profile = hw,
            enabled = config.batterySaverEnabled,
            osOnly = config.batterySaverOsOnly,
            thresholdPct = config.batterySaverThresholdPct,
        )

        // 1. Liste noire Confidentialité : 0 requête Cloud garantie !
        val privacy = PrivacyBlacklist.evaluate(
            packageName = sourcePackage,
            appLabel = sourceAppLabel,
            extraHint = extraContextHint,
            blacklistPackages = config.privacyBlacklistPackages,
            blacklistKeywords = config.privacyBlacklistKeywords,
            enabled = config.privacyBlacklistEnabled,
        )
        if (privacy.blocked) {
            if (!batteryLow) {
                val (localOk, localErr) = tryLocalLlm(
                    config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts, hw,
                )
                if (localOk != null) return@withContext localOk
                if (localErr == "TUX-LOC-OOM") {
                    notes.add("IA locale interrompue (mémoire) · repli Grammalecte sans IA")
                }
            } else {
                notes.add("Batterie faible · Grammalecte hors-ligne")
            }
            val gramOk = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
            if (gramOk != null) return@withContext gramOk
            val desc = ErrorCatalog.getDescriptor("TUX-PRIV-BLOCK")
            return@withContext RouteOutcome.Failure(
                userMessage = "[${desc.code}] ${privacy.reason} : rien n'a été envoyé sur internet. Installe Grammalecte (~7 Mo) dans Moteur & Clés.",
                rawError = "privacy_blacklist:${privacy.matchedRule}",
                errorCode = desc.code,
                attempts = attempts.toList(),
            )
        }

        // 2. Politique hors-ligne stricte : 0 requête Cloud garantie !
        if (config.routingPolicy == AppConfig.POLICY_PRIVATE_STRICT) {
            if (!batteryLow) {
                val (localOk, localErr) = tryLocalLlm(
                    config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts, hw,
                )
                if (localOk != null) return@withContext localOk
                if (localErr == "TUX-LOC-OOM") {
                    notes.add("IA locale interrompue (mémoire) · repli Grammalecte sans IA")
                    val gramOom = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
                    if (gramOom != null) return@withContext gramOom
                    val descOom = ErrorCatalog.getDescriptor("TUX-LOC-OOM")
                    return@withContext RouteOutcome.Failure(
                        userMessage = "[${descOom.code}] ${descOom.title} : ${descOom.message}",
                        rawError = "local_llm_oom",
                        errorCode = descOom.code,
                        attempts = attempts.toList(),
                    )
                }
            }
            val gramOk = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
            if (gramOk != null) return@withContext gramOk
            val desc = ErrorCatalog.getDescriptor("TUX-LOC-UNAVAIL")
            return@withContext RouteOutcome.Failure(
                userMessage = "[${desc.code}] ${desc.title} : ${desc.message}",
                rawError = "private_strict_no_local_engine",
                errorCode = desc.code,
                attempts = attempts.toList(),
            )
        }

        // 3. Politique Local prioritaire
        if (config.routingPolicy == AppConfig.POLICY_LOCAL_FIRST) {
            if (batteryLow) {
                if (config.batterySaverFallback == "cloud" && networkChecker()) {
                    notes.add("Batterie faible : bascule temporaire vers le Cloud")
                    val (cloudOk, cloudErr) = tryCloudCascade(
                        config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts,
                    )
                    if (cloudOk != null) return@withContext cloudOk
                    val gramBat = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
                    return@withContext gramBat ?: cloudErr!!
                }
                val gramBat = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
                if (gramBat != null) return@withContext gramBat
            } else {
                val (localOk, localErr) = tryLocalLlm(
                    config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts, hw,
                )
                if (localOk != null) return@withContext localOk
                if (localErr == "TUX-LOC-OOM") {
                    notes.add("IA locale interrompue (mémoire) · repli hors-ligne")
                }
                val relayOk = tryPcRelay(config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts)
                if (relayOk != null) return@withContext relayOk
                val gramOk = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, notes, attempts)
                if (gramOk != null) return@withContext gramOk
                if (localErr == "TUX-LOC-OOM") {
                    val descOom = ErrorCatalog.getDescriptor("TUX-LOC-OOM")
                    return@withContext RouteOutcome.Failure(
                        userMessage = "[${descOom.code}] ${descOom.title} : ${descOom.message}",
                        rawError = "local_llm_oom",
                        errorCode = descOom.code,
                        attempts = attempts.toList(),
                    )
                }
            }
            val (cloudOk, cloudErr) = tryCloudCascade(
                config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts,
            )
            return@withContext cloudOk ?: cloudErr!!
        }

        // 4. Politique Automatique / Cloud prioritaire (repli local si hors-ligne ou échec Cloud)
        val (cloudOk, cloudErr) = tryCloudCascade(
            config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt, notes, attempts,
        )
        if (cloudOk != null) return@withContext cloudOk

        if (config.routingPolicy == AppConfig.POLICY_AUTO) {
            if (!batteryLow) {
                val (localOk, localErr) = tryLocalLlm(
                    config, modeCfg, resolvedCtx, sourcePackage, text, systemPrompt,
                    notes.toMutableList().apply { add("Repli hors-ligne") }, attempts, hw,
                )
                if (localOk != null) return@withContext localOk
                if (localErr == "TUX-LOC-OOM") {
                    notes.add("IA locale interrompue (mémoire) · repli Grammalecte")
                }
            }
            val gramNotes = notes.toMutableList().apply { add("Repli hors-ligne") }
            val gramOk = tryGrammalecte(config, modeCfg, resolvedCtx, sourcePackage, text, gramNotes, attempts)
            if (gramOk != null) return@withContext gramOk
        }

        cloudErr!!
    }

    private fun invokeClient(
        client: LlmEngine,
        text: String,
        modeCfg: ModeConfig,
        systemPrompt: String,
        timeoutS: Double,
        ttftTimeoutS: Double,
        skipModelFallbackOn429: Boolean = false,
        apiKeyOverride: String? = null,
        baseUrlOverride: String? = null,
    ): CorrectionResult {
        val ttftMs = (ttftTimeoutS.coerceIn(1.5, 30.0) * 1000.0).toLong()
        return when (client) {
            is GeminiClient -> client.processText(text, modeCfg, systemPrompt, timeoutS, ttftMs, skipModelFallbackOn429, apiKeyOverride)
            is ClaudeClient -> client.processText(text, modeCfg, systemPrompt, timeoutS, ttftMs, apiKeyOverride)
            is OpenAICompatClient -> client.processText(text, modeCfg, systemPrompt, timeoutS, ttftMs, apiKeyOverride, baseUrlOverride)
            else -> client.processText(text, modeCfg, systemPrompt, timeoutS)
        }
    }

    private fun buildEphemeralEngine(
        provider: String,
        tempKey: String?,
        tempBaseUrl: String?,
    ): LlmEngine {
        val pid = LlmCommon.normalizeProviderId(provider)
        val cfg = configProvider()
        val key = tempKey ?: secretStore.getApiKey(pid)
        val baseUrl = tempBaseUrl ?: cfg.openaiBaseUrl
        return when (pid) {
            LlmCommon.PROVIDER_CLAUDE -> ClaudeClient(apiKey = key)
            LlmCommon.PROVIDER_OPENAI_COMPAT -> OpenAICompatClient(apiKey = key, baseUrl = baseUrl)
            else -> GeminiClient(apiKey = key)
        }
    }

    suspend fun testConnection(
        provider: String,
        model: String,
        tempKey: String? = null,
        tempBaseUrl: String? = null,
    ): Pair<Boolean, String> = withContext(Dispatchers.IO) {
        val pid = LlmCommon.normalizeProviderId(provider)
        val engine = if (tempKey != null || tempBaseUrl != null) {
            buildEphemeralEngine(pid, tempKey, tempBaseUrl)
        } else {
            engineFor(pid)
        }
        engine.testConnection(model)
    }

    suspend fun listModels(
        provider: String,
        tempKey: String? = null,
        tempBaseUrl: String? = null,
    ): Result<List<String>> = withContext(Dispatchers.IO) {
        try {
            val pid = LlmCommon.normalizeProviderId(provider)
            val engine = if (tempKey != null || tempBaseUrl != null) {
                buildEphemeralEngine(pid, tempKey, tempBaseUrl)
            } else {
                engineFor(pid)
            }
            Result.success(engine.listAvailableModels())
        } catch (ce: CancellationException) {
            throw ce
        } catch (exc: Exception) {
            Result.failure(exc)
        }
    }
}
