package fr.tuxthographe.android

import fr.tuxthographe.android.core.AiHelpPromptBuilder
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.NaturalStyle
import fr.tuxthographe.android.core.SimpleModePolicy
import fr.tuxthographe.android.ime.DefaultImeDetector
import fr.tuxthographe.android.ime.ImeSafetyGuard
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ImeSafetyAndModeTest {
    @Test
    fun detectsTuxAsDefaultImeSafely() {
        assertTrue(DefaultImeDetector.isTuxDefaultInputMethod("fr.tuxthographe.android/.ime.TuxQuickImeService", "fr.tuxthographe.android"))
        assertTrue(DefaultImeDetector.isTuxDefaultInputMethod("fr.tuxthographe.android/fr.tuxthographe.android.ime.TuxQuickImeService", "fr.tuxthographe.android"))
        assertFalse(DefaultImeDetector.isTuxDefaultInputMethod("com.google.android.inputmethod.latin/.LatinIME", "fr.tuxthographe.android"))
        assertFalse(DefaultImeDetector.isTuxDefaultInputMethod("", "fr.tuxthographe.android"))
    }

    @Test
    fun protectsPasswordPinAndEarlyBootStates() {
        assertTrue(ImeSafetyGuard.isProtectedInputType(ImeSafetyGuard.TYPE_CLASS_TEXT or ImeSafetyGuard.TYPE_TEXT_VARIATION_PASSWORD))
        assertTrue(ImeSafetyGuard.isProtectedInputType(ImeSafetyGuard.TYPE_CLASS_NUMBER or ImeSafetyGuard.TYPE_NUMBER_VARIATION_PASSWORD))
        assertTrue(ImeSafetyGuard.isProtectedInputType(ImeSafetyGuard.TYPE_CLASS_PHONE))
        assertFalse(ImeSafetyGuard.isProtectedInputType(ImeSafetyGuard.TYPE_CLASS_TEXT))

        assertEquals(
            ImeSafetyGuard.StartAction.AUTO_SWITCH_AWAY,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = false, uptimeMs = 500_000, isTuxDefaultIme = false, isProtectedField = false, restarting = false),
        )
        assertEquals(
            ImeSafetyGuard.StartAction.AUTO_SWITCH_AWAY,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = true, uptimeMs = 30_000, isTuxDefaultIme = true, isProtectedField = false, restarting = false),
        )
        assertEquals(
            ImeSafetyGuard.StartAction.BLOCK_PROTECTED_FIELD,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = true, uptimeMs = 300_000, isTuxDefaultIme = false, isProtectedField = true, restarting = false),
        )
        assertEquals(
            ImeSafetyGuard.StartAction.ALLOW,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = true, uptimeMs = 300_000, isTuxDefaultIme = false, isProtectedField = false, restarting = false),
        )
    }

    @Test
    fun simpleModePolicyHidesAllAdvancedElementsByDefault() {
        assertFalse(SimpleModePolicy.showBubbleMethodCard(false))
        assertFalse(SimpleModePolicy.showSelectionAndShareCard(false))
        assertFalse(SimpleModePolicy.showAdvancedApiSettings(false))
        assertFalse(SimpleModePolicy.showClearHistoryButton(false))
        assertFalse(SimpleModePolicy.showProfilesAndJsonSection(false))
        assertFalse(SimpleModePolicy.showLanAndRepoUpdateSection(false))
        assertFalse(SimpleModePolicy.showPrereleaseUpdatesToggle(false))
        assertFalse(SimpleModePolicy.showDebugReportExportButton(false))

        assertTrue(SimpleModePolicy.showBubbleMethodCard(true))
        assertTrue(SimpleModePolicy.showClearHistoryButton(true))
        assertTrue(SimpleModePolicy.showAdvancedApiSettings(true))
    }

    @Test
    fun detectsApiKeyProviderAutomatically() {
        assertEquals(LlmCommon.PROVIDER_GEMINI, LlmCommon.detectProviderFromApiKey("AIzaSyFakeKey1234567890"))
        assertEquals(LlmCommon.PROVIDER_CLAUDE, LlmCommon.detectProviderFromApiKey("sk-ant-api03-123456"))
        assertEquals(LlmCommon.PROVIDER_OPENAI_COMPAT, LlmCommon.detectProviderFromApiKey("gsk_1234567890"))
        assertEquals(LlmCommon.PROVIDER_OPENAI_COMPAT, LlmCommon.detectProviderFromApiKey("sk-proj-1234567890"))
    }

    @Test
    fun aiHelpPromptContainsNoSecretsAndZeroJargonInSimpleCopy() {
        val prompt = AiHelpPromptBuilder.buildPrompt(
            appVersion = "0.5.0-android-dev",
            androidRelease = "15",
            activeProvider = LlmCommon.PROVIDER_GEMINI,
            routingPolicy = AppConfig.POLICY_AUTO,
            usageMode = AppConfig.USAGE_MODE_COMPANION_IME,
            imeEnabled = true,
            imeIsDefault = false,
            isOnline = true,
            isMetered = false,
            currentScreen = "Accueil",
            lastErrorCode = "TUX-API-429",
            userQuestion = "Ma clé AIzaSyFakeSecret9876543210123 ne marche plus",
            extraSecrets = listOf("AIzaSyFakeSecret9876543210123"),
        )
        assertFalse(prompt.contains("AIzaSyFakeSecret"))
        assertTrue(prompt.contains("TUX-API-429"))
        assertTrue(prompt.contains("AIDE_IA.md"))

        val forbiddenJargon = listOf("DPAPI", "manifest.json", "owner/repo", "SSE", "TTFT", "mmap", "payload", "regex")
        NaturalStyle.UI_COPY.values.forEach { copy ->
            for (term in forbiddenJargon) {
                val pat = Regex("(?<!\\w)${Regex.escape(term)}(?!\\w)", RegexOption.IGNORE_CASE)
                assertFalse("Jargon '$term' trouvé dans: $copy", pat.containsMatchIn(copy))
            }
        }
    }

    @Test
    fun engineBadgeEncodesSymbolAndTextForColorBlindness() {
        val ok = ImeSafetyGuard.formatEngineBadge("gemini", hasKey = true, isLocalUrl = false, isOnline = true)
        val noKey = ImeSafetyGuard.formatEngineBadge("gemini", hasKey = false, isLocalUrl = false, isOnline = true)
        val off = ImeSafetyGuard.formatEngineBadge("gemini", hasKey = true, isLocalUrl = false, isOnline = false)
        assertTrue(ok.displayText.contains("●"))
        assertTrue(noKey.displayText.contains("▲"))
        assertTrue(off.displayText.contains("✕"))
    }

    @Test
    fun fullKeyboardModeDisablesDangerBannerAndHandlesUndoVisibility() {
        assertTrue(ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isTuxDefaultIme = true, isFullKeyboardMode = false))
        assertFalse(ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isTuxDefaultIme = true, isFullKeyboardMode = true))

        // Mode compagnon : `↩ Annuler` caché juste après correction (retour auto immédiat), visible au retour sur Tux
        assertFalse(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = true, isFullKeyboardMode = false, justCompletedCorrectionInThisSession = true))
        assertTrue(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = true, isFullKeyboardMode = false, justCompletedCorrectionInThisSession = false))
        // Mode clavier complet : `↩ Annuler` visible immédiatement au-dessus des lettres
        assertTrue(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = true, isFullKeyboardMode = true, justCompletedCorrectionInThisSession = true))
        assertFalse(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = false, isFullKeyboardMode = true, justCompletedCorrectionInThisSession = false))

        // Boot / Direct Boot en mode clavier complet : ne bascule jamais vers un autre clavier
        assertEquals(
            ImeSafetyGuard.StartAction.BLOCK_PROTECTED_FIELD,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = false, uptimeMs = 10_000, isTuxDefaultIme = true, isProtectedField = false, restarting = false, isFullKeyboardMode = true),
        )
        assertEquals(
            ImeSafetyGuard.StartAction.ALLOW,
            ImeSafetyGuard.evaluateStartAction(isUserUnlocked = true, uptimeMs = 10_000, isTuxDefaultIme = true, isProtectedField = false, restarting = false, isFullKeyboardMode = true),
        )
    }

    @Test
    fun resolvesSystemThemeLightAndDarkProperly() {
        assertEquals(R.style.Theme_Tuxthographe_Light, fr.tuxthographe.android.ui.UiHelpers.resolveThemeResId(AppConfig.THEME_SYSTEM, isSystemDark = false))
        assertEquals(R.style.Theme_Tuxthographe, fr.tuxthographe.android.ui.UiHelpers.resolveThemeResId(AppConfig.THEME_SYSTEM, isSystemDark = true))
        assertEquals(R.style.Theme_Tuxthographe_Light, fr.tuxthographe.android.ui.UiHelpers.resolveThemeResId(AppConfig.THEME_LIGHT, isSystemDark = true))
        assertEquals(R.style.Theme_Tuxthographe, fr.tuxthographe.android.ui.UiHelpers.resolveThemeResId(AppConfig.THEME_DARK, isSystemDark = false))
        assertEquals(R.style.Theme_Tuxthographe_HighContrast, fr.tuxthographe.android.ui.UiHelpers.resolveThemeResId(AppConfig.THEME_HIGH_CONTRAST, isSystemDark = false))
    }

    @Test
    fun fullKeyboardModePromptAndBugPreviewDoNotWarnOnDefaultIme() {
        val prompt = AiHelpPromptBuilder.buildPrompt(
            appVersion = "0.5.0-android-dev",
            androidRelease = "15",
            activeProvider = LlmCommon.PROVIDER_GEMINI,
            routingPolicy = AppConfig.POLICY_AUTO,
            usageMode = AppConfig.USAGE_MODE_FULL_KEYBOARD,
            imeEnabled = true,
            imeIsDefault = true,
            isOnline = true,
            isMetered = false,
            currentScreen = "Accueil",
        )
        assertTrue(prompt.contains("Clavier complet Tuxthographe"))
        assertFalse(prompt.contains("ATTENTION : défini par défaut par erreur"))

        val payload = fr.tuxthographe.android.core.BugReporter.buildV2Payload(
            appVersion = "0.5.0-android-dev",
            config = AppConfig(androidUsageMode = AppConfig.USAGE_MODE_FULL_KEYBOARD),
            androidImeEnabled = true,
            androidImeIsDefault = true,
            offlineTier = 0,
        )
        val preview = fr.tuxthographe.android.core.BugReporter.formatReadablePreview(payload)
        assertFalse(preview.contains("ATTENTION : défini par défaut"))
        assertTrue(preview.contains("clavier principal"))
        assertEquals(0, payload.getJSONObject("config_snapshot").getInt("offline_tier"))
    }

    @Test
    fun detectsSamsungDevicesAndBundlesCreditsAsset() {
        assertTrue(ImeSafetyGuard.isSamsungDevice("samsung"))
        assertTrue(ImeSafetyGuard.isSamsungDevice("Samsung"))
        assertFalse(ImeSafetyGuard.isSamsungDevice("Google"))
        assertFalse(ImeSafetyGuard.isSamsungDevice(""))

        val rootCredits = listOf(
            java.io.File("../CREDITS.md"),
            java.io.File("CREDITS.md"),
        ).firstOrNull { it.isFile }
        val assetCredits = listOf(
            java.io.File("src/main/assets/CREDITS.md"),
            java.io.File("android/app/src/main/assets/CREDITS.md"),
        ).firstOrNull { it.isFile }
        assertTrue(assetCredits != null && assetCredits.isFile)
        if (rootCredits != null) {
            assertEquals(rootCredits.readText(Charsets.UTF_8), assetCredits!!.readText(Charsets.UTF_8))
        }
    }
}
