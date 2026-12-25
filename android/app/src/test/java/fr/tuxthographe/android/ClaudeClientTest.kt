package fr.tuxthographe.android

import fr.tuxthographe.android.core.ModeConfig
import fr.tuxthographe.android.llm.ClaudeClient
import fr.tuxthographe.android.llm.LlmApiException
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class ClaudeClientTest {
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
    fun adaptiveThinkingOmitsTemperatureAndRaisesMaxTokens() {
        val mode = ModeConfig(
            name = "reformulate",
            label = "Reformulation",
            model = "claude-sonnet-5-6",
            powerLevel = "xhigh",
            temperature = 0.5,
            maxOutputTokens = 1024,
            provider = "claude",
        )
        val payload = ClaudeClient.buildClaudeRequestPayload("bonjour", mode, "sys")
        assertFalse(payload.has("temperature"))
        assertEquals("adaptive", payload.getJSONObject("thinking").getString("type"))
        assertEquals("max", payload.getJSONObject("output_config").getString("effort"))
        assertTrue(payload.getInt("max_tokens") >= 4096)
    }

    @Test
    fun payloadWithoutThinkingIncludesTemperature() {
        val mode = ModeConfig(
            name = "fast",
            label = "Rapide",
            model = "claude-haiku-5-5",
            powerLevel = "minimal",
            temperature = 0.1,
            maxOutputTokens = 1024,
        )
        val payload = ClaudeClient.buildClaudeRequestPayload("salut", mode, "sys")
        assertEquals(0.1, payload.getDouble("temperature"), 0.001)
        assertFalse(payload.has("thinking"))
        assertFalse(payload.has("output_config"))
    }

    @Test
    fun retriesWithoutThinkingOn400AndFallsBackOn529() {
        server.enqueue(
            MockResponse().setResponseCode(400)
                .setBody("""{"error":{"type":"invalid_request_error","message":"thinking not supported"}}""")
        )
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody(
                    """
                    {
                      "model": "claude-haiku-4-5",
                      "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": "<texte>\nSalut !\n</texte>"}],
                      "usage": {"input_tokens": 50, "output_tokens": 20, "output_tokens_details": {"thinking_tokens": 11}}
                    }
                    """.trimIndent()
                )
        )
        val client = ClaudeClient(
            apiKey = "sk-ant-test-key",
            baseUrl = server.url("/v1").toString().trimEnd('/'),
        )
        val mode = ModeConfig(name = "fast", label = "Rapide", model = "claude-haiku-4-5", powerLevel = "low", provider = "claude")
        val res = client.processText("salut", mode, "sys")
        assertEquals("Salut !", res.text)
        assertEquals(50, res.inputTokens)
        assertEquals(11, res.thoughtTokens)
        assertTrue(res.fallbackNote.isNotBlank())
        server.takeRequest()
        val retryReq = server.takeRequest()
        assertFalse(JSONObject(retryReq.body.readUtf8()).has("thinking"))

        // 529 overload fallback
        server.enqueue(MockResponse().setResponseCode(529).setBody("""{"error":{"type":"overloaded_error","message":"Overloaded"}}"""))
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"model":"claude-haiku-4-5","content":[{"type":"text","text":"OK."}],"usage":{}}"""))
        val mode55 = mode.copy(model = "claude-haiku-5-5", powerLevel = "minimal")
        val res529 = client.processText("ok", mode55, "sys")
        assertEquals("claude-haiku-4-5", res529.model)
        assertTrue(res529.fallbackNote.contains("claude-haiku-4-5"))
    }

    @Test
    fun formatErrorsAreHelpfulFrenchMessages() {
        assertTrue(ClaudeClient.formatError(LlmApiException("credit balance too low", 400)).contains("Crédits"))
        assertTrue(ClaudeClient.formatError(LlmApiException("529 overloaded_error", 529)).contains("surchargé"))
        assertTrue(ClaudeClient.formatError(LlmApiException("401 authentication_error", 401)).contains("invalide"))
    }
}
