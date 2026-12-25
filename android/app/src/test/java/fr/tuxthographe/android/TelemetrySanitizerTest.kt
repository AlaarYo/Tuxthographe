package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.HistoryEntry
import fr.tuxthographe.android.core.TelemetrySanitizer
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TelemetrySanitizerTest {
    @Test
    fun redactsAllKnownSecretFormatsAndCustomSecrets() {
        val raw = "err AIzaSyDummyFakeKey12345678901234567 and sk-ant-api03-abcdef123456 and dpapi:XYZ== and mycustomsecret!"
        val clean = TelemetrySanitizer.sanitizeString(raw, listOf("mycustomsecret!"))
        assertFalse(clean.contains("AIzaSy"))
        assertFalse(clean.contains("sk-ant-"))
        assertFalse(clean.contains("dpapi:"))
        assertFalse(clean.contains("mycustomsecret!"))
        assertTrue(clean.contains("[SECRET_MASQUÉ]"))
    }

    @Test
    fun markdownReportNeverLeaksKeys() {
        val report = TelemetrySanitizer.buildSanitizedMarkdownReport(
            appVersionName = "0.3.0-android-test",
            appVersionCode = 1,
            androidRelease = "15",
            deviceModel = "Pixel Test",
            config = AppConfig(),
            configuredProviders = mapOf("gemini" to true, "claude" to false, "openai_compatible" to false),
            accessibilityEnabled = true,
            imeEnabled = false,
            history = listOf(
                HistoryEntry(1L, "fast", "Rapide", "WhatsApp", "chat", "Chat", "gemini", "gemini-3.5-flash-lite", 320L, 40, 12, "a", "b", "note sk-ant-LIVE999999")
            ),
            extraSecrets = listOf("sk-ant-LIVE999999"),
        )
        assertTrue(report.contains("[CONFIGURÉE]"))
        assertFalse(report.contains("LIVE999999"))
    }
}
