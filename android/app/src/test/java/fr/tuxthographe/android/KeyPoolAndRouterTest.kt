package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.KeyPoolManager
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.data.InMemoryApiKeyStore
import fr.tuxthographe.android.llm.ClaudeClient
import fr.tuxthographe.android.llm.GeminiClient
import fr.tuxthographe.android.llm.LlmRouter
import fr.tuxthographe.android.llm.RouteOutcome
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class KeyPoolAndRouterTest {
    private lateinit var geminiServer: MockWebServer
    private lateinit var claudeServer: MockWebServer

    @Before
    fun setUp() {
        geminiServer = MockWebServer()
        claudeServer = MockWebServer()
        geminiServer.start()
        claudeServer.start()
    }

    @After
    fun tearDown() {
        geminiServer.shutdown()
        claudeServer.shutdown()
    }

    @Test
    fun keyPoolDistinguishesRpmVsDailyVsAuthCooldowns() {
        var now = 100.0
        val pool = KeyPoolManager(
            rpmCooldownS = 60.0,
            dailyCooldownS = 3600.0,
            authCooldownS = 1800.0,
            clockSec = { now },
        )
        val (k1, ttl1) = pool.markQuotaError("gemini", "KEY_1", 429, "rate limit per minute")
        val (k2, ttl2) = pool.markQuotaError("gemini", "KEY_2", 429, "GenerateRequestsPerDayPerProjectPerModel")
        val (k3, ttl3) = pool.markQuotaError("gemini", "KEY_3", 401, "API_KEY_INVALID")

        assertEquals("rpm", k1)
        assertEquals(60.0, ttl1, 0.01)
        assertEquals("daily", k2)
        assertEquals(3600.0, ttl2, 0.01)
        assertEquals("auth", k3)
        assertEquals(1800.0, ttl3, 0.01)

        assertEquals(listOf(3 to "KEY_4"), pool.getAvailableKeys("gemini", listOf("KEY_1", "KEY_2", "KEY_3", "KEY_4")))
        now += 61.0
        val afterRpm = pool.getAvailableKeys("gemini", listOf("KEY_1", "KEY_2", "KEY_3", "KEY_4"))
        assertEquals(listOf(0 to "KEY_1", 3 to "KEY_4"), afterRpm)
    }

    @Test
    fun privacyBlacklistBlocksNetworkCallsCompletely() = runTest {
        val store = InMemoryApiKeyStore(mapOf(LlmCommon.PROVIDER_GEMINI to listOf("AIzaFakeKey1")))
        val cfg = AppConfig(
            privacyBlacklistEnabled = true,
            privacyBlacklistPackages = listOf("com.x8bit.bitwarden"),
            privacyBlacklistKeywords = listOf("boursobank"),
        )
        val router = LlmRouter(
            configProvider = { cfg },
            secretStore = store,
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
        )
        val byPkg = router.process("mon texte secret", "fast", sourcePackage = "com.x8bit.bitwarden")
        assertTrue(byPkg is RouteOutcome.Failure)
        assertEquals("TUX-PRIV-BLOCK", (byPkg as RouteOutcome.Failure).errorCode)

        val byKw = router.process(
            "virement banque",
            "fast",
            sourcePackage = "com.android.chrome",
            extraContextHint = "clients.boursobank.com",
        )
        assertTrue(byKw is RouteOutcome.Failure)
        assertEquals("TUX-PRIV-BLOCK", (byKw as RouteOutcome.Failure).errorCode)
        assertEquals(0, geminiServer.requestCount)
    }

    @Test
    fun rotatesKeysOn429ThenFallsBackToClaude() = runTest {
        geminiServer.enqueue(MockResponse().setResponseCode(429).setBody("""{"error":{"message":"rate limit"}}"""))
        geminiServer.enqueue(MockResponse().setResponseCode(429).setBody("""{"error":{"message":"daily quota exceeded"}}"""))
        claudeServer.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"model":"claude-haiku-5-5","content":[{"type":"text","text":"Bonjour !"}],"usage":{"input_tokens":10,"output_tokens":3}}""")
        )
        val store = InMemoryApiKeyStore(
            mapOf(
                LlmCommon.PROVIDER_GEMINI to listOf("AIzaKeyOne11111111", "AIzaKeyTwo22222222"),
                LlmCommon.PROVIDER_CLAUDE to listOf("sk-ant-BackupKey3333"),
            )
        )
        val cfg = AppConfig(activeProvider = LlmCommon.PROVIDER_GEMINI, autoProviderFallback = true)
        val router = LlmRouter(
            configProvider = { cfg },
            secretStore = store,
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
            claudeClient = ClaudeClient(baseUrl = claudeServer.url("/v1").toString().trimEnd('/')),
        )
        val outcome = router.process("bonjour", "fast")
        assertTrue(outcome is RouteOutcome.Success)
        val ok = outcome as RouteOutcome.Success
        assertEquals(LlmCommon.PROVIDER_CLAUDE, ok.result.provider)
        assertEquals("Bonjour !", ok.result.text)
        assertTrue(ok.result.fallbackNote.contains("Claude"))
        assertEquals(3, ok.result.attempts.size)
    }

    @Test
    fun streamsGeminiSseAndMeasuresTtft() = runTest {
        val sseBody = """
            data: {"candidates":[{"content":{"parts":[{"text":"Salut "}]}}]}

            data: {"candidates":[{"content":{"parts":[{"text":"à tous !"}]}}],"usageMetadata":{"promptTokenCount":12,"candidatesTokenCount":4}}

        """.trimIndent() + "\n"
        geminiServer.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "text/event-stream; charset=utf-8")
                .setBody(sseBody)
        )
        val store = InMemoryApiKeyStore(mapOf(LlmCommon.PROVIDER_GEMINI to listOf("AIzaStreamFakeKey123")))
        val router = LlmRouter(
            configProvider = { AppConfig(activeProvider = LlmCommon.PROVIDER_GEMINI, ttftTimeoutS = 4.0) },
            secretStore = store,
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
        )
        val outcome = router.process("salut a tous", "fast")
        assertTrue(outcome is RouteOutcome.Success)
        val res = (outcome as RouteOutcome.Success).result
        assertEquals("Salut à tous !", res.text)
        assertTrue(res.streamed)
        assertTrue(res.ttftMs >= 1L)
        assertEquals(12, res.inputTokens)
    }

    @Test
    fun offlineNetworkCheckerBlocksBeforeRequest() = runTest {
        val store = InMemoryApiKeyStore(mapOf(LlmCommon.PROVIDER_GEMINI to listOf("AIzaOfflineTest123")))
        val router = LlmRouter(
            configProvider = { AppConfig() },
            secretStore = store,
            networkChecker = { false },
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
        )
        val out = router.process("bonjour", "fast")
        assertTrue(out is RouteOutcome.Failure)
        assertEquals("TUX-NET-OFF", (out as RouteOutcome.Failure).errorCode)
        assertEquals(0, geminiServer.requestCount)
    }

    @Test
    fun allKeysInCooldownReports429Or401InsteadOfUnknown() = runTest {
        val pool = KeyPoolManager()
        pool.markQuotaError(LlmCommon.PROVIDER_GEMINI, "AIzaCooldownRpm1", 429, "rate limit per minute")
        val rpmStore = InMemoryApiKeyStore(mapOf(LlmCommon.PROVIDER_GEMINI to listOf("AIzaCooldownRpm1")))
        val rpmRouter = LlmRouter(
            configProvider = { AppConfig(activeProvider = LlmCommon.PROVIDER_GEMINI, autoProviderFallback = false) },
            secretStore = rpmStore,
            keyPool = pool,
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
        )
        val rpmOut = rpmRouter.process("bonjour", "fast")
        assertTrue(rpmOut is RouteOutcome.Failure)
        assertEquals("TUX-API-429", (rpmOut as RouteOutcome.Failure).errorCode)

        val authPool = KeyPoolManager()
        authPool.markQuotaError(LlmCommon.PROVIDER_GEMINI, "AIzaInvalidKey1", 401, "API_KEY_INVALID")
        val authStore = InMemoryApiKeyStore(mapOf(LlmCommon.PROVIDER_GEMINI to listOf("AIzaInvalidKey1")))
        val authRouter = LlmRouter(
            configProvider = { AppConfig(activeProvider = LlmCommon.PROVIDER_GEMINI, autoProviderFallback = false) },
            secretStore = authStore,
            keyPool = authPool,
            geminiClient = GeminiClient(baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/')),
        )
        val authOut = authRouter.process("bonjour", "fast")
        assertTrue(authOut is RouteOutcome.Failure)
        assertEquals("TUX-API-401", (authOut as RouteOutcome.Failure).errorCode)
        assertEquals(0, geminiServer.requestCount)
    }

    @Test
    fun geminiAndClaudeFallbackResetTtftClockAndGeminiSkipsThoughtParts() {
        // Horloge simulée : sur tentative #1 (modèle principal), clockMs saute de 0 à 5_000 -> TtftTimeoutException.
        // Sur tentative #2 (modèle de secours), clockMs n'avance que de 200 ms -> succès si l'horloge TTFT est réinitialisée.
        // 4 appels clockMs() avant la 1re lecture SSE : lookupCache, planAttemptOrder, startMs, attemptStartMs#1
        val gemTicks = ArrayDeque(listOf(0L, 0L, 0L, 0L, 5_000L, 5_000L, 5_200L, 5_300L, 5_400L, 5_500L))
        val gemClock: () -> Long = { if (gemTicks.isNotEmpty()) gemTicks.removeFirst() else 5_500L }
        geminiServer.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "text/event-stream; charset=utf-8")
                .setBody("data: {\"candidates\":[{\"content\":{\"parts\":[{\"text\":\"pensee\",\"thought\":true}]}}]}\n\n")
        )
        geminiServer.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "text/event-stream; charset=utf-8")
                .setBody(
                    "data: {\"candidates\":[{\"content\":{\"parts\":[{\"text\":\"reflexion\",\"thought\":true},{\"text\":\"Texte final\"}]}}]}\n\n"
                )
        )
        val gemClient = GeminiClient(
            apiKey = "AIzaTestKey12345",
            baseUrl = geminiServer.url("/v1beta").toString().trimEnd('/'),
            clockMs = gemClock,
        )
        val gemRes = gemClient.processText(
            "texte",
            AppConfig().fastMode,
            "sys",
            timeoutS = 12.0,
            ttftTimeoutMs = 4_000L,
        )
        assertEquals("Texte final", gemRes.text)
        assertTrue(gemRes.fallbackNote.contains("Bascule auto"))
        assertEquals(2, geminiServer.requestCount)

        // Filtrage direct extractGeminiText & hasGeminiThoughtPart
        val sample = org.json.JSONObject(
            """{"candidates":[{"content":{"parts":[{"text":"secret thought","thought":true},{"text":"Visible"}]}}]}"""
        )
        assertEquals("Visible", GeminiClient.extractGeminiText(sample))
        assertTrue(GeminiClient.hasGeminiThoughtPart(sample))

        // Claude: modèle #1 échoue en 503, modèle #2 réussit malgré l'horloge avancée
        var claudeClock = 0L
        claudeServer.enqueue(MockResponse().setResponseCode(503).setBody("""{"error":{"type":"overloaded_error","message":"overloaded"}}"""))
        claudeServer.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "text/event-stream; charset=utf-8")
                .setBody(
                    "data: {\"type\":\"message_start\",\"message\":{\"model\":\"claude-haiku-4-5\",\"usage\":{\"input_tokens\":5}}}\n\n" +
                        "data: {\"type\":\"content_block_delta\",\"delta\":{\"type\":\"text_delta\",\"text\":\"OK Claude\"}}\n\n" +
                        "data: {\"type\":\"message_delta\",\"usage\":{\"output_tokens\":2}}\n\n"
                )
        )
        val claudeClient = ClaudeClient(
            apiKey = "sk-ant-test-12345",
            baseUrl = claudeServer.url("/v1").toString().trimEnd('/'),
            clockMs = {
                val cur = claudeClock
                claudeClock += 1_000L
                cur
            },
        )
        val claudeRes = claudeClient.processText(
            "texte",
            AppConfig(activeProvider = LlmCommon.PROVIDER_CLAUDE).fastMode.copy(model = "claude-haiku-5-5"),
            "sys",
            timeoutS = 12.0,
            ttftTimeoutMs = 4_000L,
        )
        assertEquals("OK Claude", claudeRes.text)
        assertTrue(claudeRes.fallbackNote.contains("Bascule auto"))
    }

    @Test
    fun openAiCompatSseIgnoresNullDeltaContent() {
        val oaiServer = MockWebServer()
        oaiServer.start()
        try {
            oaiServer.enqueue(
                MockResponse()
                    .setResponseCode(200)
                    .setHeader("Content-Type", "text/event-stream")
                    .setBody(
                        "data: {\"model\":\"gpt-test\",\"choices\":[{\"delta\":{\"role\":\"assistant\",\"content\":null}}]}\n\n" +
                            "data: {\"model\":\"gpt-test\",\"choices\":[{\"delta\":{\"content\":\"Bonjour\"}}]}\n\n" +
                            "data: {\"model\":\"gpt-test\",\"choices\":[{\"delta\":{\"content\":null},\"finish_reason\":\"stop\"}]}\n\n" +
                            "data: [DONE]\n\n"
                    )
            )
            val oaiClient = fr.tuxthographe.android.llm.OpenAICompatClient(
                apiKey = "sk-test",
                baseUrl = oaiServer.url("/v1").toString().trimEnd('/'),
            )
            val res = oaiClient.processText(
                text = "bonjour",
                modeCfg = AppConfig(activeProvider = LlmCommon.PROVIDER_OPENAI_COMPAT).fastMode.copy(model = "gpt-test"),
                systemPrompt = "sys",
                timeoutS = 10.0,
                ttftTimeoutMs = 4_000L,
            )
            assertEquals("Bonjour", res.text)
            org.junit.Assert.assertFalse(res.text.contains("null"))
        } finally {
            oaiServer.shutdown()
        }
    }
}
