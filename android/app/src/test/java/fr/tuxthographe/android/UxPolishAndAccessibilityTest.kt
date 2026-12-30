package fr.tuxthographe.android

import fr.tuxthographe.android.core.AiHelpPromptBuilder
import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.BugReporter
import fr.tuxthographe.android.core.ErrorCatalog
import fr.tuxthographe.android.core.LlmCommon
import fr.tuxthographe.android.core.NaturalStyle
import fr.tuxthographe.android.core.QrCrypto
import fr.tuxthographe.android.core.SimpleModePolicy
import fr.tuxthographe.android.data.InMemoryApiKeyStore
import fr.tuxthographe.android.ime.DefaultImeDetector
import fr.tuxthographe.android.ime.ImeSafetyGuard
import fr.tuxthographe.android.ime.TuxKeyboardLayout
import fr.tuxthographe.android.local.HardwareProbe
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

/**
 * Tests autonomes Palier 8 (Android) :
 * - Zéro jargon & tutoiement cohérent (zéro vouvoiement) en Mode Simple ;
 * - Phrase d'essai Q8.2 unifiée dans Accueil & Tutoriel Étape 4 ;
 * - Accessibilité TalkBack, cibles tactiles >= 48 dp, sécurité fontScale = 1.5f & WCAG 2.1 ;
 * - Parcours proches E2E (QR PC -> Android, IME compagnon & complet, 4 Go RAM, Bug/Aide IA).
 */
class UxPolishAndAccessibilityTest {

    private val forbiddenJargon = listOf(
        "DPAPI",
        "manifest.json",
        "owner/repo",
        "Diff",
        "tok",
        "timeout",
        "stdout",
        "UIA",
        "SSE",
        "TTFT",
        "mmap",
        "snippet",
        "payload",
        "regex",
    )

    private val trialSentenceQ82 =
        "Chacque faute d ortographe en francais et un marqeur social inportant " +
            "entre les diferente classe social. Corigé ses faute floute ces différances."

    private val forbiddenVouvoiementRegex = Regex(
        "(?<![\\p{L}\\p{N}_])(?:" +
            "vous|votre|vos|veuillez|vérifiez|choisissez|ajoutez|sélectionnez|" +
            "touchez|cliquez|appuyez|collez|essayez|réessayez|installez|activez|" +
            "fermez|patientez|rechargez|utilisez|passez|ajustez|surlignez|copiez|" +
            "remettez|relancez|gardez|scannez|saisissez|ouvrez|revenez|modifiez|" +
            "testez|connectez|basculez|pouvez|pourrez|souhaitez|préférez|" +
            "(?<!toutes\\s)faites|corrigez|reformulez|autorisez|visez|pressez|changez" +
            ")(?![\\p{L}\\p{N}_])",
        RegexOption.IGNORE_CASE,
    )

    private val advancedHiddenIds = setOf(
        "layoutHomeAdvancedMethods",
        "layoutApiAdvanced",
        "layoutSettingsAdvanced",
        "btnClearHistory",
        "chipPolicyLocalFirst",
    )

    private val interactiveTags = setOf(
        "com.google.android.material.button.MaterialButton",
        "Button",
        "ImageButton",
        "com.google.android.material.materialswitch.MaterialSwitch",
        "RadioButton",
        "com.google.android.material.chip.Chip",
    )

    private fun resDir(): File {
        val candidates = listOf(
            File("src/main/res"),
            File("android/app/src/main/res"),
        )
        return candidates.first { it.isDirectory }
    }

    private fun javaSrcDir(): File {
        val candidates = listOf(
            File("src/main/java"),
            File("android/app/src/main/java"),
        )
        return candidates.first { it.isDirectory }
    }

    private fun parseXml(file: File): Element {
        val factory = DocumentBuilderFactory.newInstance().apply {
            isNamespaceAware = true
        }
        return factory.newDocumentBuilder().parse(file).documentElement
    }

    private fun androidAttr(el: Element, localName: String): String =
        el.getAttributeNS("http://schemas.android.com/apk/res/android", localName)
            .ifEmpty { el.getAttribute("android:$localName") }

    private fun appAttr(el: Element, localName: String): String =
        el.getAttributeNS("http://schemas.android.com/apk/res-auto", localName)
            .ifEmpty { el.getAttribute("app:$localName") }

    private fun extractIdName(el: Element): String =
        androidAttr(el, "id").substringAfter("/")

    private fun loadStringsMap(): Map<String, String> {
        val root = parseXml(File(resDir(), "values/strings.xml"))
        val nodes = root.getElementsByTagName("string")
        val map = mutableMapOf<String, String>()
        for (i in 0 until nodes.length) {
            val el = nodes.item(i) as? Element ?: continue
            map[el.getAttribute("name")] = el.textContent.orEmpty()
        }
        return map
    }

    private fun loadColorsMap(): Map<String, String> {
        val root = parseXml(File(resDir(), "values/colors.xml"))
        val nodes = root.getElementsByTagName("color")
        val raw = mutableMapOf<String, String>()
        for (i in 0 until nodes.length) {
            val el = nodes.item(i) as? Element ?: continue
            raw[el.getAttribute("name")] = el.textContent.trim()
        }
        fun resolve(value: String, depth: Int = 0): String {
            if (depth > 8) return value
            if (value.startsWith("@color/")) {
                val key = value.removePrefix("@color/")
                return resolve(raw[key] ?: value, depth + 1)
            }
            return value
        }
        return raw.mapValues { (_, v) -> resolve(v) }
    }

    private fun resolveColorHex(value: String, colors: Map<String, String>): String =
        when {
            value.startsWith("#") -> value
            value.startsWith("@color/") -> colors[value.removePrefix("@color/")] ?: value
            else -> value
        }

    private fun relativeLuminance(hex: String): Double {
        val clean = hex.removePrefix("#")
        val rgbHex = if (clean.length == 8) clean.substring(2) else clean
        val r = rgbHex.substring(0, 2).toInt(16) / 255.0
        val g = rgbHex.substring(2, 4).toInt(16) / 255.0
        val b = rgbHex.substring(4, 6).toInt(16) / 255.0
        fun lin(c: Double): Double = if (c <= 0.04045) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    }

    private fun contrastRatio(fgHex: String, bgHex: String): Double {
        val l1 = relativeLuminance(fgHex)
        val l2 = relativeLuminance(bgHex)
        return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)
    }

    private fun parseDp(value: String): Double? {
        if (!value.endsWith("dp")) return null
        return value.removeSuffix("dp").toDoubleOrNull()
    }

    private fun assertCleanCopy(text: String, context: String) {
        for (term in forbiddenJargon) {
            val pat = Regex("(?<![\\p{L}\\p{N}_])${Regex.escape(term)}(?![\\p{L}\\p{N}_])", RegexOption.IGNORE_CASE)
            assertFalse("[$context] Jargon interdit '$term' dans : $text", pat.containsMatchIn(text))
        }
        val match = forbiddenVouvoiementRegex.find(text)
        assertFalse("[$context] Vouvoiement '${match?.value}' dans : $text", match != null)
    }

    @Test
    fun zeroJargonAndConsistentTutoiementInSimpleModeAndroid() {
        val strings = loadStringsMap()
        strings.forEach { (k, v) ->
            assertCleanCopy(v, "strings.xml:$k")
        }

        ErrorCatalog.ERROR_CATALOG.forEach { (code, desc) ->
            assertCleanCopy(desc.title, "ErrorCatalog:$code:title")
            assertCleanCopy(desc.message, "ErrorCatalog:$code:msg")
            desc.actions.forEach { act ->
                assertCleanCopy(act, "ErrorCatalog:$code:action")
            }
        }

        NaturalStyle.UI_COPY.forEach { (k, v) ->
            assertCleanCopy(v, "NaturalStyle:$k")
        }

        val simpleLayouts = listOf(
            "activity_main.xml",
            "activity_onboarding.xml",
            "view_tux_ime_bar.xml",
            "activity_qr_scanner.xml",
            "item_history.xml",
        )
        fun walk(el: Element, fileName: String) {
            if (fileName == "activity_main.xml" && extractIdName(el) in advancedHiddenIds) {
                return
            }
            for (attrName in listOf("text", "hint", "contentDescription")) {
                val raw = androidAttr(el, attrName)
                if (raw.isNotEmpty() && !raw.startsWith("@string/")) {
                    assertCleanCopy(raw, "$fileName:${extractIdName(el)}:$attrName")
                }
            }
            val children = el.childNodes
            for (i in 0 until children.length) {
                val child = children.item(i)
                if (child.nodeType == Node.ELEMENT_NODE) {
                    walk(child as Element, fileName)
                }
            }
        }
        simpleLayouts.forEach { name ->
            val file = File(resDir(), "layout/$name")
            assertTrue("Layout manquant : $file", file.exists())
            walk(parseXml(file), name)
        }

        // Vérification phrase d'essai Q8.2 unifiée dans Accueil & Tutoriel Étape 4
        fun findTextById(fileName: String, targetId: String): String? {
            var found: String? = null
            fun search(el: Element) {
                if (extractIdName(el) == targetId) {
                    found = androidAttr(el, "text")
                    return
                }
                val children = el.childNodes
                for (i in 0 until children.length) {
                    val child = children.item(i)
                    if (child.nodeType == Node.ELEMENT_NODE) {
                        search(child as Element)
                    }
                }
            }
            search(parseXml(File(resDir(), "layout/$fileName")))
            return found
        }
        assertEquals(trialSentenceQ82, findTextById("activity_main.xml", "etSandboxInput"))
        assertEquals(trialSentenceQ82, findTextById("activity_onboarding.xml", "etWizTryInput"))
    }

    @Test
    fun androidAccessibilityTalkBackTouchTargetsFontScaleAndWcag() {
        val layoutDir = File(resDir(), "layout")
        val layoutFiles = layoutDir.listFiles { f -> f.extension == "xml" }?.sortedBy { it.name }.orEmpty()
        assertEquals(9, layoutFiles.size)

        val symbolOnlyTexts = setOf("+", "A+", "✕", "↩")

        fun walk(el: Element, fileName: String, insideHScroll: Boolean) {
            val tag = el.tagName
            val id = extractIdName(el)
            val nowInHScroll = insideHScroll || tag == "HorizontalScrollView"

            if (tag in interactiveTags) {
                val text = androidAttr(el, "text")
                val cd = androidAttr(el, "contentDescription")
                assertTrue(
                    "[$fileName:$id] Élément interactif $tag sans text ni contentDescription",
                    text.isNotBlank() || cd.isNotBlank(),
                )
                if (tag == "ImageButton" || text in symbolOnlyTexts) {
                    assertTrue(
                        "[$fileName:$id] Bouton icône/symbole '$text' sans contentDescription TalkBack",
                        cd.isNotBlank(),
                    )
                }
                val h = androidAttr(el, "layout_height")
                val minH = androidAttr(el, "minHeight")
                val fixedH = parseDp(h)
                val minHDp = parseDp(minH)
                if (fixedH != null) {
                    assertTrue(
                        "[$fileName:$id] Hauteur fixe $h < 48dp (risque coupure fontScale 1.5f)",
                        fixedH >= 48.0,
                    )
                }
                if (minHDp != null) {
                    assertTrue(
                        "[$fileName:$id] minHeight $minH < 48dp",
                        minHDp >= 48.0,
                    )
                }
                if (tag == "com.google.android.material.button.MaterialButton") {
                    assertTrue(
                        "[$fileName:$id] MaterialButton devrait utiliser wrap_content (trouvé $h)",
                        h == "wrap_content" || (fixedH != null && fixedH >= 48.0),
                    )
                }
            }

            if (id in setOf("btnBubbleFast", "btnBubbleReformulate", "btnBubbleUndo", "btnBubbleClose")) {
                val h = androidAttr(el, "layout_height")
                val minH = parseDp(androidAttr(el, "minHeight")) ?: 0.0
                assertEquals("[$fileName:$id] Hauteur bubble doit être wrap_content", "wrap_content", h)
                assertTrue("[$fileName:$id] minHeight bubble >= 48dp", minH >= 48.0)
            }

            if (tag == "com.google.android.material.chip.ChipGroup" && appAttr(el, "singleLine") == "true") {
                assertTrue(
                    "[$fileName:$id] ChipGroup singleLine=true hors HorizontalScrollView (coupure fontScale 1.5f)",
                    nowInHScroll,
                )
            }

            if (id in setOf("tvImeStatus", "tvHistHeader")) {
                val maxLines = androidAttr(el, "maxLines").toIntOrNull() ?: 99
                assertTrue("[$fileName:$id] maxLines doit être >= 2 pour fontScale 1.5f", maxLines >= 2)
            }

            val children = el.childNodes
            for (i in 0 until children.length) {
                val child = children.item(i)
                if (child.nodeType == Node.ELEMENT_NODE) {
                    walk(child as Element, fileName, nowInHScroll)
                }
            }
        }

        layoutFiles.forEach { file ->
            walk(parseXml(file), file.name, insideHScroll = false)
        }

        // Vérifie que MainActivity.kt n'utilise plus minHeight = 48 en pixels bruts
        val mainKt = File(javaSrcDir(), "fr/tuxthographe/android/ui/MainActivity.kt").readText()
        assertFalse(
            "MainActivity.kt ne doit pas utiliser 'minHeight = 48' brut en pixels (utiliser dpToPx(48))",
            Regex("minHeight\\s*=\\s*48\\b").containsMatchIn(mainKt),
        )

        // Vérifie TalkBack sur 100 % des touches de TuxKeyboardLayout
        listOf(AppConfig.LAYOUT_AZERTY, AppConfig.LAYOUT_QWERTY).forEach { layout ->
            TuxKeyboardLayout.KeyboardPage.values().forEach { page ->
                val rows = TuxKeyboardLayout.buildRows(layout = layout, page = page)
                rows.flatten().forEach { key ->
                    assertTrue(
                        "Touche sans contentDescription ($layout/$page): $key",
                        key.contentDescription.isNotBlank(),
                    )
                }
            }
        }

        // Vérifie contrastes WCAG 2.1 sur themes.xml (Dark >= 4.5, Light >= 4.5, HighContrast >= 7.0)
        val colors = loadColorsMap()
        val themesRoot = parseXml(File(resDir(), "values/themes.xml"))
        val styles = themesRoot.getElementsByTagName("style")
        val themeItems = mutableMapOf<String, Map<String, String>>()
        for (i in 0 until styles.length) {
            val st = styles.item(i) as? Element ?: continue
            val items = mutableMapOf<String, String>()
            val itemNodes = st.getElementsByTagName("item")
            for (j in 0 until itemNodes.length) {
                val itEl = itemNodes.item(j) as? Element ?: continue
                items[itEl.getAttribute("name")] = resolveColorHex(itEl.textContent.trim(), colors)
            }
            themeItems[st.getAttribute("name")] = items
        }

        val checks = listOf(
            "Theme.Tuxthographe" to 4.5,
            "Theme.Tuxthographe.Light" to 4.5,
            "Theme.Tuxthographe.HighContrast" to 7.0,
        )
        checks.forEach { (themeName, minRatio) ->
            val items = themeItems[themeName]
            assertNotNull("Thème manquant : $themeName", items)
            val surface = items!!.getValue("colorSurface")
            val onSurface = items.getValue("colorOnSurface")
            val onSurfaceVar = items.getValue("colorOnSurfaceVariant")
            val primary = items.getValue("colorPrimary")
            val onPrimary = items.getValue("colorOnPrimary")
            val statusOk = items.getValue("tuxStatusOk")
            val statusWarn = items.getValue("tuxStatusWarning")
            val statusErr = items.getValue("tuxStatusError")
            val statusInfo = items.getValue("tuxStatusInfo")

            listOf(
                "onSurface/surface" to (onSurface to surface),
                "onSurfaceVar/surface" to (onSurfaceVar to surface),
                "onPrimary/primary" to (onPrimary to primary),
                "statusOk/surface" to (statusOk to surface),
                "statusWarn/surface" to (statusWarn to surface),
                "statusErr/surface" to (statusErr to surface),
                "statusInfo/surface" to (statusInfo to surface),
            ).forEach { (pairName, pair) ->
                val ratio = contrastRatio(pair.first, pair.second)
                assertTrue(
                    "[$themeName] Contraste $pairName insuffisant : ${"%.2f".format(ratio)} < $minRatio",
                    ratio >= minRatio,
                )
            }
        }

        // Bannière alerte clavier par défaut (tux_hc_error sur tux_rose_bg) >= 7.0 AAA
        val dangerRatio = contrastRatio(
            colors.getValue("tux_hc_error"),
            colors.getValue("tux_rose_bg"),
        )
        assertTrue("Alerte clavier défaut WCAG AAA : $dangerRatio < 7.0", dangerRatio >= 7.0)
    }

    @Test
    fun e2eRelativeJourneysAndWizardBranchesAndroid() {
        // Parcours 3 : QR PC -> Android (déchiffrement fixture Python + fusion sans écrasement)
        val fixtureCandidates = listOf(
            File("../../tests/fixtures/qr_crypto_test_vector.json"),
            File("tests/fixtures/qr_crypto_test_vector.json"),
        )
        val vecFile = fixtureCandidates.first { it.exists() }
        val vec = JSONObject(vecFile.readText(Charsets.UTF_8))
        val decoded = QrCrypto.decryptKeysPayload(
            vec.getString("qr_string"),
            vec.getString("pin"),
            vec.getInt("iterations"),
        )
        val store = InMemoryApiKeyStore()
        store.mergeImportedKeys(decoded.providerApiKeyPools, merge = true)
        assertTrue(store.hasApiKey(LlmCommon.PROVIDER_GEMINI))

        // Compagnon IME : retour auto immédiat (0 ms), garde danger clavier défaut, Annuler dynamique
        val companionCfg = AppConfig(androidUsageMode = AppConfig.USAGE_MODE_COMPANION_IME)
        assertEquals(0L, companionCfg.imeAutoReturnDelayMs)
        assertTrue(ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isTuxDefaultIme = true, isFullKeyboardMode = false))
        assertFalse(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = true, isFullKeyboardMode = false, justCompletedCorrectionInThisSession = true))
        assertTrue(ImeSafetyGuard.shouldShowUndoButton(hasUndoSnapshot = true, isFullKeyboardMode = false, justCompletedCorrectionInThisSession = false))
        assertTrue(DefaultImeDetector.isTuxDefaultInputMethod("fr.tuxthographe.android/.ime.TuxQuickImeService", "fr.tuxthographe.android"))

        // Clavier complet : pas de faux avertissement, AZERTY opérationnel
        val fullCfg = AppConfig(androidUsageMode = AppConfig.USAGE_MODE_FULL_KEYBOARD)
        assertTrue(fullCfg.isFullKeyboardMode())
        assertFalse(ImeSafetyGuard.shouldShowDefaultImeDangerBanner(isTuxDefaultIme = true, isFullKeyboardMode = true))

        // Parcours 2 : téléphone 4 Go RAM -> Grammalecte seul en Mode Simple
        val hw4gb = HardwareProbe.evaluate(ramTotalMb = 4096L, ramAvailableMb = 1500L, isArm64 = true)
        assertEquals(HardwareProbe.TIER_CLASSIQUE, hw4gb.recommendedTier)
        assertFalse(hw4gb.canRunHeavyLocalAi)
        assertFalse(SimpleModePolicy.showHeavyLocalAiInSimpleMode(hw4gb.canRunHeavyLocalAi, advancedMode = false))
        assertTrue(SimpleModePolicy.showHeavyLocalAiInSimpleMode(hw4gb.canRunHeavyLocalAi, advancedMode = true))

        // Parcours 4 : Bug Report 100 % anonyme + Aide (mon IA) sanitisée
        val secret = "AIzaSyAndroidJourneySecret987654321"
        val bugPayload = BugReporter.buildV2Payload(
            appVersion = "0.5.0-android-dev",
            config = companionCfg,
            summary = "Problème avec $secret",
            extraSecrets = listOf(secret),
            offlineTier = 0,
        )
        assertFalse(bugPayload.toString().contains(secret))
        assertTrue(bugPayload.toString().toByteArray(Charsets.UTF_8).size <= BugReporter.MAX_REPORT_BYTES)

        val helpPrompt = AiHelpPromptBuilder.buildPrompt(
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
            lastErrorCode = "TUX-PRIV-BLOCK",
            userQuestion = "Aide avec $secret",
            extraSecrets = listOf(secret),
        )
        assertTrue(helpPrompt.contains("TUX-PRIV-BLOCK"))
        assertFalse(helpPrompt.contains(secret))
    }

    private fun fr.tuxthographe.android.core.ImportedKeysPayload.providerApiKeyKeyPoolsForTest(): Map<String, List<String>> =
        this.providerApiKeyPools
}
