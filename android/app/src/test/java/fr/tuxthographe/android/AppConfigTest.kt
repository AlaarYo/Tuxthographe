package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.AppDefaults
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AppConfigTest {
    @Test
    fun roundTripSerializationOmitsSecretsByDefault() {
        val cfg = AppConfig(
            activeProvider = "claude",
            bubbleDirectTapFast = true,
            imeAutoReturnToPrevious = false,
            hapticFeedbackEnabled = false,
            lanUpdateManifestUrl = "http://192.168.1.42:8765/manifest.json",
            personalDictionary = listOf("Tuxthographe", "Hyprland"),
        )
        val raw = cfg.toJson().toString()
        assertFalse(raw.contains("provider_api_keys"))
        val loaded = AppConfig.fromJson(raw)
        assertEquals("claude", loaded.activeProvider)
        assertTrue(loaded.bubbleDirectTapFast)
        assertFalse(loaded.imeAutoReturnToPrevious)
        assertFalse(loaded.hapticFeedbackEnabled)
        assertEquals("http://192.168.1.42:8765/manifest.json", loaded.lanUpdateManifestUrl)
        assertEquals(listOf("Tuxthographe", "Hyprland"), loaded.personalDictionary)
    }

    @Test
    fun importsDesktopConfigSafelyIgnoringDpapiKeys() {
        val desktopJson = """
            {
              "active_provider": "gemini",
              "api_key": "dpapi:AAAABBBBCCCC==",
              "provider_api_keys": {
                "gemini": "dpapi:AAAABBBBCCCC==",
                "claude": "sk-ant-plain-test-key"
              },
              "fast_mode": {
                "name": "fast",
                "label": "Correction Rapide",
                "model": "gemini-3.5-flash-lite",
                "power_level": "minimal",
                "temperature": 0.1,
                "system_prompt": "${AppDefaults.V01_DEFAULT_FAST_PROMPT.replace("\n", "\\n")}"
              },
              "profiles_schema_version": 1,
              "profiles": [
                {"id": "chat", "label": "Chat", "keywords": ["discord"], "instruction": "Ton cool."},
                {"id": "default", "label": "Général", "keywords": [], "instruction": "Général."}
              ]
            }
        """.trimIndent()
        val imported = AppConfig.importFromJson(desktopJson)
        assertEquals(1, imported.ignoredDpapiKeysCount)
        assertEquals("sk-ant-plain-test-key", imported.plainApiKeys["claude"])
        assertFalse(imported.plainApiKeys.containsKey("gemini"))
        assertTrue(imported.config.profiles.any { it.id == "ai_prompt" })
        assertEquals(AppDefaults.DEFAULT_FAST_PROMPT, imported.config.fastMode.systemPrompt)
    }

    @Test
    fun palier6AffinageDefaultsAndFullKeyboardMigration() {
        val def = AppConfig()
        assertEquals(0L, def.imeAutoReturnDelayMs)
        assertEquals(AppConfig.THEME_LIGHT, def.themeMode)
        assertEquals(AppConfig.LAYOUT_AZERTY, def.keyboardLayout)
        assertFalse(def.isFullKeyboardMode())

        val legacyJson = """{"android":{"usage_mode":"full_keyboard_future","keyboard_layout":"qwerty"}}"""
        val migrated = AppConfig.fromJson(legacyJson)
        assertEquals(AppConfig.USAGE_MODE_FULL_KEYBOARD, migrated.androidUsageMode)
        assertTrue(migrated.isFullKeyboardMode())
        assertEquals(AppConfig.LAYOUT_QWERTY, migrated.keyboardLayout)
        assertEquals("gboard", migrated.keyboardStyle)

        val styledJson = """{"theme_mode":"invalid","android":{"keyboard_style":"terminal_oled"}}"""
        val styled = AppConfig.fromJson(styledJson)
        assertEquals(AppConfig.THEME_LIGHT, styled.themeMode)
        assertEquals("terminal_oled", styled.keyboardStyle)
    }

    @Test
    fun openAiCompatPresetsAndGroqKeyAutoConfig() {
        val mistral = AppConfig().applyOpenAiCompatPreset("mistral", forceModels = true)
        assertEquals("openai_compatible", mistral.activeProvider)
        assertEquals("https://api.mistral.ai/v1", mistral.openaiBaseUrl)
        assertEquals("mistral-small-latest", mistral.fastMode.model)

        val groq = AppConfig().applyProviderDefaults("openai_compatible", rawKey = "gsk_1234567890abcdef")
        assertEquals("openai_compatible", groq.activeProvider)
        assertEquals("https://api.groq.com/openai/v1", groq.openaiBaseUrl)
        assertEquals("llama-3.1-8b-instant", groq.fastMode.model)
        assertEquals("llama-3.3-70b-versatile", groq.reformulateMode.model)
    }
}
