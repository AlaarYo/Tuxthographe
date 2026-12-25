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
}
