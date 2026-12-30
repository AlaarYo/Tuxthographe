package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.CorrectionResult
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.PrivacyBlacklist
import fr.tuxthographe.android.core.SimpleModePolicy
import fr.tuxthographe.android.data.InMemoryApiKeyStore
import fr.tuxthographe.android.ime.ImeSafetyGuard
import fr.tuxthographe.android.llm.GeminiClient
import fr.tuxthographe.android.llm.InstalledLocalModel
import fr.tuxthographe.android.llm.LlmRouter
import fr.tuxthographe.android.llm.RouteOutcome
import fr.tuxthographe.android.local.GrammalecteRunner
import fr.tuxthographe.android.local.HardwareProbe
import fr.tuxthographe.android.local.LocalLlmClient
import fr.tuxthographe.android.local.LocalLlmProtocol
import fr.tuxthographe.android.local.LocalLlmRequest
import fr.tuxthographe.android.local.LocalLlmResponse
import fr.tuxthographe.android.local.LocalModelCatalog
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

class LocalLlmResilienceAndRoutingTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private class FakeGrammalecte(private val installed: Boolean = true) : GrammalecteRunner {
        var callCount = 0
        override fun isInstalled(): Boolean = installed
        override fun correct(text: String, modeName: String, personalDictionary: List<String>): CorrectionResult {
            callCount++
            return CorrectionResult(
                text = "Corrigé Grammalecte",
                model = "grammalecte-fr-2.3",
                latencyMs = 4L,
                provider = LlmCommon.PROVIDER_LOCAL_GRAMMALECTE,
                fallbackNote = "Correction classique sans IA (Grammalecte)",
                engineKind = LocalModelCatalog.ENGINE_CLASSIC_NO_AI,
            )
        }
        override fun close() = Unit
    }

    private class FakeLocalLlm(private val responder: (LocalLlmRequest) -> LocalLlmResponse) : LocalLlmClient {
        var callCount = 0
        override suspend fun infer(request: LocalLlmRequest, timeoutMs: Long): LocalLlmResponse {
            callCount++
            return responder(request)
        }
        override fun unload() = Unit
        override fun isProcessAlive(): Boolean = true
    }

    private fun fakeInstalledModel(): InstalledLocalModel = InstalledLocalModel(
        entry = LocalModelCatalog.defaultEntries().first { it.isLocalLlm },
        file = File("/tmp/fake.litertlm"),
    )

    @Test
    fun blacklistNeverCallsCloudAndUsesLocalOrGrammalecte() = runTest {
        val keys = InMemoryApiKeyStore().apply { setApiKey(LlmCommon.PROVIDER_GEMINI, "AIzaFakeKey1234567890") }
        val cfg = AppConfig(
            privacyBlacklistEnabled = true,
            privacyBlacklistPackages = listOf("fr.bnpparibas.mescomptes"),
        )
        val gram = FakeGrammalecte(installed = true)
        val llm = FakeLocalLlm { req ->
            LocalLlmResponse(req.requestId, ok = true, text = "Corrigé en local", modelId = req.modelId, latencyMs = 25L)
        }
        val router = LlmRouter(
            configProvider = { cfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            grammalecteEngine = gram,
            localLlmClient = llm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )

        val out = router.process("bonjour la banque", sourcePackage = "fr.bnpparibas.mescomptes")
        assertTrue(out is RouteOutcome.Success)
        assertEquals(0, server.requestCount)
        assertEquals(1, llm.callCount)
        assertEquals("Corrigé en local", (out as RouteOutcome.Success).result.text)
    }

    @Test
    fun llmProcessCrashFallsBackCleanlyToGrammalecteOrReportsOom() = runTest {
        val keys = InMemoryApiKeyStore()
        val cfg = AppConfig(routingPolicy = AppConfig.POLICY_PRIVATE_STRICT)
        val crashingLlm = FakeLocalLlm { req ->
            LocalLlmResponse(req.requestId, ok = false, errorCode = "TUX-LOC-OOM", errorMessage = "Processus :llm arrêté")
        }
        val gramOk = FakeGrammalecte(installed = true)
        val routerWithGram = LlmRouter(
            configProvider = { cfg },
            secretStore = keys,
            grammalecteEngine = gramOk,
            localLlmClient = crashingLlm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val outFallback = routerWithGram.process("je suit la")
        assertTrue(outFallback is RouteOutcome.Success)
        assertEquals(1, gramOk.callCount)
        assertTrue((outFallback as RouteOutcome.Success).result.fallbackNote.contains("sans IA"))

        val routerNoGram = LlmRouter(
            configProvider = { cfg },
            secretStore = keys,
            grammalecteEngine = FakeGrammalecte(installed = false),
            localLlmClient = crashingLlm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val outOom = routerNoGram.process("je suit la")
        assertTrue(outOom is RouteOutcome.Failure)
        assertEquals("TUX-LOC-OOM", (outOom as RouteOutcome.Failure).errorCode)
    }

    @Test
    fun batterySaverSkipsHeavyLocalLlmAndRespectsBlacklist() = runTest {
        val keys = InMemoryApiKeyStore().apply { setApiKey(LlmCommon.PROVIDER_GEMINI, "AIzaFakeKey1234567890") }
        val lowBatteryHw = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 3000, isArm64 = true, batteryPct = 12, isCharging = false)
        val llm = FakeLocalLlm { req -> LocalLlmResponse(req.requestId, ok = true, text = "local", modelId = req.modelId) }
        val gram = FakeGrammalecte(installed = true)

        // Q7.4 : par défaut, batterySaverOsOnly = true (déclenché uniquement par le mode économie Android)
        assertTrue(AppConfig().batterySaverOsOnly)
        val osSaveOffCfg = AppConfig(routingPolicy = AppConfig.POLICY_LOCAL_FIRST)
        val osSaveOffRouter = LlmRouter(
            configProvider = { osSaveOffCfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            hardwareProbe = { lowBatteryHw }, // 12 %, mais powerSaveMode = false
            grammalecteEngine = gram,
            localLlmClient = llm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val keepLocalOut = osSaveOffRouter.process("bonjour sans mode economie")
        assertTrue(keepLocalOut is RouteOutcome.Success)
        assertEquals(1, llm.callCount)
        assertEquals(0, server.requestCount)

        // Avec powerSaveMode = true -> bascule déclenchée même avec batterySaverOsOnly = true
        val osSaveOnHw = lowBatteryHw.copy(batteryPct = 55, powerSaveMode = true)
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setBody("""{"candidates":[{"content":{"parts":[{"text":"Corrigé Cloud éco OS"}]}}]}""")
        )
        val osSaveOnRouter = LlmRouter(
            configProvider = { osSaveOffCfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            hardwareProbe = { osSaveOnHw },
            grammalecteEngine = gram,
            localLlmClient = llm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val osCloudOut = osSaveOnRouter.process("bonjour mode economie")
        assertTrue(osCloudOut is RouteOutcome.Success)
        assertEquals(1, llm.callCount) // Toujours 1 : le SLM local n'a pas été rappelé
        assertEquals(1, server.requestCount)
        assertTrue((osCloudOut as RouteOutcome.Success).result.fallbackNote.contains("Batterie faible"))

        // Hors liste noire + fallback Cloud + batterySaverOsOnly = false (seuil 20 %)
        val llmForThreshold = FakeLocalLlm { req -> LocalLlmResponse(req.requestId, ok = true, text = "local", modelId = req.modelId) }
        val gramForThreshold = FakeGrammalecte(installed = true)
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setBody("""{"candidates":[{"content":{"parts":[{"text":"Corrigé Cloud"}]}}]}""")
        )
        val cloudCfg = AppConfig(
            routingPolicy = AppConfig.POLICY_LOCAL_FIRST,
            batterySaverEnabled = true,
            batterySaverOsOnly = false,
            batterySaverThresholdPct = 20,
            batterySaverFallback = "cloud",
        )
        val cloudRouter = LlmRouter(
            configProvider = { cloudCfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            hardwareProbe = { lowBatteryHw },
            grammalecteEngine = gramForThreshold,
            localLlmClient = llmForThreshold,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val cloudOut = cloudRouter.process("bonjour tout le monde")
        assertTrue(cloudOut is RouteOutcome.Success)
        assertEquals(0, llmForThreshold.callCount)
        assertEquals(2, server.requestCount)
        assertTrue((cloudOut as RouteOutcome.Success).result.fallbackNote.contains("Batterie faible"))

        // Sur liste noire → JAMAIS Cloud même batterie faible !
        val privCfg = cloudCfg.copy(privacyBlacklistPackages = listOf("com.secret.app"))
        val privRouter = LlmRouter(
            configProvider = { privCfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            hardwareProbe = { osSaveOnHw },
            grammalecteEngine = gramForThreshold,
            localLlmClient = llmForThreshold,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val privOut = privRouter.process("secret bancaire", sourcePackage = "com.secret.app")
        assertTrue(privOut is RouteOutcome.Success)
        assertEquals(2, server.requestCount) // Aucun nouvel appel Cloud !
        assertEquals(1, gramForThreshold.callCount)
    }

    @Test
    fun tailscaleLanUrlsSimpleModeAndEngineBadgesWork() {
        assertTrue(PrivacyBlacklist.isLocalOpenAiUrl("http://192.168.1.42:8080/v1"))
        assertTrue(PrivacyBlacklist.isLocalOpenAiUrl("http://100.88.12.5:8080/v1"))
        assertTrue(PrivacyBlacklist.isLocalOpenAiUrl("http://mon-pc.tailnet.ts.net:8080/v1"))
        assertFalse(PrivacyBlacklist.isLocalOpenAiUrl("https://api.openai.com/v1"))

        assertFalse(SimpleModePolicy.showHeavyLocalAiInSimpleMode(canRunHeavyLocalAi = false, advancedMode = false))
        assertTrue(SimpleModePolicy.showHeavyLocalAiInSimpleMode(canRunHeavyLocalAi = true, advancedMode = false))
        assertTrue(SimpleModePolicy.showHeavyLocalAiInSimpleMode(canRunHeavyLocalAi = false, advancedMode = true))
        assertFalse(SimpleModePolicy.showPcRelaySection(false))
        assertTrue(SimpleModePolicy.showPcRelaySection(true))

        val gramBadge = ImeSafetyGuard.formatEngineBadge(
            provider = "gemini",
            hasKey = false,
            isLocalUrl = false,
            isOnline = false,
            routingPolicy = AppConfig.POLICY_PRIVATE_STRICT,
            hasGrammalecteInstalled = true,
        )
        assertTrue(gramBadge.displayText.contains("sans IA"))

        val llmBadge = ImeSafetyGuard.formatEngineBadge(
            provider = "gemini",
            hasKey = false,
            isLocalUrl = false,
            isOnline = false,
            routingPolicy = AppConfig.POLICY_LOCAL_FIRST,
            hasLocalLlmInstalled = true,
        )
        assertTrue(llmBadge.displayText.contains("Local · IA"))

        assertEquals("Bonjour", LocalLlmProtocol.stripThinkTags("<think>reflexion interne</think>\nBonjour"))
    }

    @Test
    fun naturalStyleOffUsesClassicPromptAndBatteryFailureDoesNotDoubleCallCloud() = runTest {
        val classicRendered = fr.tuxthographe.android.core.AppDefaults.renderSystemPrompt(
            modeCfg = AppConfig().reformulateMode,
            profile = AppConfig().getProfileById("default"),
            personalDictionary = emptyList(),
            naturalStyleEnabled = false,
        )
        assertTrue(classicRendered.contains("classique et soigné"))

        val naturalRendered = fr.tuxthographe.android.core.AppDefaults.renderSystemPrompt(
            modeCfg = AppConfig().reformulateMode,
            profile = AppConfig().getProfileById("default"),
            personalDictionary = emptyList(),
            naturalStyleEnabled = true,
        )
        assertTrue(naturalRendered.contains("sobre et naturel"))

        // POLICY_LOCAL_FIRST + batteryLow + échec Cloud (401 non retryé par modèle) + pas de Grammalecte -> 1 seul appel Cloud
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":{"message":"API_KEY_INVALID"}}"""))
        val keys = InMemoryApiKeyStore().apply { setApiKey(LlmCommon.PROVIDER_GEMINI, "AIzaFakeKeySingleCall") }
        val cfg = AppConfig(
            routingPolicy = AppConfig.POLICY_LOCAL_FIRST,
            batterySaverEnabled = true,
            batterySaverOsOnly = true,
            batterySaverFallback = "cloud",
        )
        val hwPowerSave = HardwareProbe.evaluate(ramTotalMb = 8192, ramAvailableMb = 4000, isArm64 = true, powerSaveMode = true)
        val router = LlmRouter(
            configProvider = { cfg },
            secretStore = keys,
            geminiClient = GeminiClient(baseUrl = server.url("/").toString()),
            hardwareProbe = { hwPowerSave },
            grammalecteEngine = FakeGrammalecte(installed = false),
        )
        val out = router.process("bonjour test batterie")
        assertTrue(out is RouteOutcome.Failure)
        assertEquals("TUX-API-401", (out as RouteOutcome.Failure).errorCode)
        assertEquals(1, server.requestCount)
    }

    @Test
    fun localLlmDisablesThinkingForBothFastAndReformulate() = runTest {
        val capturedFlags = mutableListOf<Pair<String, Boolean>>()
        val llm = FakeLocalLlm { req ->
            capturedFlags.add((if (req.temperature > 0.2) "reformulate" else "fast") to req.disableThinking)
            LocalLlmResponse(req.requestId, ok = true, text = "Sortie locale OK", modelId = req.modelId, latencyMs = 15L)
        }
        val cfg = AppConfig(routingPolicy = AppConfig.POLICY_PRIVATE_STRICT)
        val router = LlmRouter(
            configProvider = { cfg },
            secretStore = InMemoryApiKeyStore(),
            localLlmClient = llm,
            installedLocalModelProvider = { fakeInstalledModel() },
        )
        val rFast = router.process("bonjour test fast", modeName = "fast")
        val rRef = router.process("bonjour test reformulate", modeName = "reformulate")
        assertTrue(rFast is RouteOutcome.Success)
        assertTrue(rRef is RouteOutcome.Success)
        assertEquals(listOf("fast" to true, "reformulate" to true), capturedFlags)
    }
}
