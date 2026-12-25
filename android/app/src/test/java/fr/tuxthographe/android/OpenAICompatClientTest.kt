package fr.tuxthographe.android

import fr.tuxthographe.android.core.ModeConfig
import fr.tuxthographe.android.llm.OpenAICompatClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

class OpenAICompatClientTest {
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
    fun localKeylessCallWorksWithoutAuthorizationHeader() {
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody(
                    """
                    {
                      "model": "llama3.2",
                      "choices": [{"message": {"content": "Bonjour à tous."}}],
                      "usage": {"prompt_tokens": 12, "completion_tokens": 4}
                    }
                    """.trimIndent()
                )
        )
        val client = OpenAICompatClient(
            apiKey = "",
            baseUrl = server.url("/v1/").toString(),
        )
        val mode = ModeConfig(name = "fast", label = "Rapide", model = "llama3.2")
        val res = client.processText("bonjour a tous", mode, "sys")
        assertEquals("Bonjour à tous.", res.text)
        assertEquals(12, res.inputTokens)
        assertNull(server.takeRequest().getHeader("Authorization"))
    }

    @Test
    fun bearerAuthSentForModelsListing() {
        server.enqueue(
            MockResponse().setResponseCode(200)
                .setBody("""{"data":[{"id":"gpt-4o-mini"},{"id":"gpt-4o"}]}""")
        )
        val client = OpenAICompatClient(
            apiKey = "sk-test-1234",
            baseUrl = server.url("/v1").toString(),
        )
        val models = client.listAvailableModels()
        assertEquals(listOf("gpt-4o", "gpt-4o-mini"), models)
        assertEquals("Bearer sk-test-1234", server.takeRequest().getHeader("Authorization"))
    }
}
