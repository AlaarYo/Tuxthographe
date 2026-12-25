package fr.tuxthographe.android

import fr.tuxthographe.android.core.LlmCommon
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LlmCommonTest {
    @Test
    fun shouldSkipEmptyUrlsAndSymbols() {
        assertTrue(LlmCommon.shouldSkipText("").shouldSkip)
        assertTrue(LlmCommon.shouldSkipText("   ").shouldSkip)
        assertTrue(LlmCommon.shouldSkipText("https://example.com/page").shouldSkip)
        assertTrue(LlmCommon.shouldSkipText("www.google.fr").shouldSkip)
        assertTrue(LlmCommon.shouldSkipText("12345!").shouldSkip)
        assertFalse(LlmCommon.shouldSkipText("salut ça va").shouldSkip)
    }

    @Test
    fun finalizeStripsWrapperTagsAndOuterCodeFenceAndPreservesWhitespace() {
        val original = "  salut je vien demain \n"
        val raw = "```\n<texte>\nsalut je viens demain\n</texte>\n```"
        assertEquals("  salut je viens demain \n", LlmCommon.finalizeLlmOutput(original, raw))
    }

    @Test
    fun finalizeKeepsCodeFenceIfOriginalHadOne() {
        val original = "```\nprint('hi')\n```"
        assertEquals(original, LlmCommon.finalizeLlmOutput(original, original))
    }

    @Test
    fun providerNormalizationAndModelGuessing() {
        assertEquals("claude", LlmCommon.normalizeProviderId("Anthropic"))
        assertEquals("openai_compatible", LlmCommon.normalizeProviderId("ollama"))
        assertEquals("gemini", LlmCommon.normalizeProviderId("unknown"))
        assertEquals("gemini", LlmCommon.modelLooksLikeProvider("gemini-3.6-flash"))
        assertEquals("claude", LlmCommon.modelLooksLikeProvider("claude-sonnet-5-6"))
        assertEquals("openai_compatible", LlmCommon.modelLooksLikeProvider("llama3.2"))
    }
}
