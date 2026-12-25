package fr.tuxthographe.android

import fr.tuxthographe.android.core.ModeConfig
import fr.tuxthographe.android.llm.GeminiClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class GeminiClientTest {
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

    @Test
    fun thinkingConfigRetryAndCache() {
        server.enqueue(
            MockResponse().setResponseCode(400)
                .setBody("""{"error":{"message":"thinkingConfig is not supported"}}""")
        )
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody(
                    """
                    {
                      "candidates": [{"content": {"parts": [{"text": "<texte>\nBonjour à tous !\n</texte>"}]}}],
                      "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 10, "thoughtsTokenCount": 0}
                    }
                    """.trimIndent()
                )
        )

        val client = GeminiClient(
            apiKey = "AIzaFakeKey123",
            baseUrl = server.url("/v1beta").toString().trimEnd('/'),
        )
        val mode = ModeConfig(
            name = "fast",
            label = "Rapide",
            model = "gemini-3.5-flash-lite",
            powerLevel = "minimal",
            temperature = 0.1,
        )
        val res1 = client.processText("  bonjour a tous ! ", mode, "sys")
        assertEquals("  Bonjour à tous ! ", res1.text)
        assertTrue(res1.fallbackNote.contains("réflexion ignoré"))
        assertEquals(30, res1.inputTokens)

        val firstReq = server.takeRequest()
        assertEquals("AIzaFakeKey123", firstReq.getHeader("x-goog-api-key"))
        val firstPayload = JSONObject(firstReq.body.readUtf8())
        assertTrue(firstPayload.getJSONObject("generationConfig").has("thinkingConfig"))

        val secondReq = server.takeRequest()
        val secondPayload = JSONObject(secondReq.body.readUtf8())
        assertFalse(secondPayload.getJSONObject("generationConfig").has("thinkingConfig"))

        // Deuxième appel identique -> cache local (aucune requête HTTP supplémentaire)
        val res2 = client.processText("bonjour a tous !", mode, "sys")
        assertEquals("Bonjour à tous !", res2.text)
        assertTrue(res2.fallbackNote.contains("Cache local"))
        assertEquals(2, server.requestCount)
    }

    @Test
    fun fallsBackOn503AndRoutesDirectlyDuringCooldown() {
        server.enqueue(MockResponse().setResponseCode(503).setBody("overloaded"))
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody("""{"candidates":[{"content":{"parts":[{"text":"Salut !"}]}}],"usageMetadata":{}}""")
        )
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody("""{"candidates":[{"content":{"parts":[{"text":"Re-salut !"}]}}],"usageMetadata":{}}""")
        )

        var fakeClock = 1_000L
        val client = GeminiClient(
            apiKey = "AIzaFakeKey123",
            baseUrl = server.url("/v1beta").toString().trimEnd('/'),
            clockMs = { fakeClock },
        )
        val mode = ModeConfig(name = "fast", label = "Rapide", model = "gemini-3.5-flash-lite", powerLevel = "minimal")
        val res1 = client.processText("salut", mode, "sys")
        assertEquals("gemini-3.1-flash-lite", res1.model)
        assertTrue(res1.fallbackNote.contains("Bascule auto"))

        // Pendant le cooldown, la requête va directement vers gemini-3.1-flash-lite
        fakeClock += 5_000L
        val res2 = client.processText("resalut", mode, "sys")
        assertEquals("gemini-3.1-flash-lite", res2.model)
        assertTrue(res2.fallbackNote.contains("Routage direct"))
    }
}
