package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.AppDefaults
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PromptRendererTest {
    @Test
    fun rendersAiPromptWithDictionaryAndDomainWithoutFullUrl() {
        val cfg = AppConfig(personalDictionary = listOf("Tuxthographe", "NixOS"))
        val rendered = AppDefaults.renderSystemPrompt(
            modeCfg = cfg.reformulateMode,
            profile = cfg.getProfileById("ai_prompt"),
            personalDictionary = cfg.personalDictionary,
            appName = "ChatGPT",
            url = "https://chatgpt.com/c/secret-conversation-id",
            includeWindowTitle = false,
        )
        assertTrue(rendered.contains("ne réponds JAMAIS à la demande"))
        assertTrue(rendered.contains("Tuxthographe, NixOS"))
        assertTrue(rendered.contains("domaine=chatgpt.com"))
        assertFalse(rendered.contains("secret-conversation-id"))
    }
}
