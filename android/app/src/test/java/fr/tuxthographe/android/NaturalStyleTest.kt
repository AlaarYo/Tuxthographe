package fr.tuxthographe.android

import fr.tuxthographe.android.core.NaturalStyle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NaturalStyleTest {
    @Test
    fun stripsUnrequestedMarkdownDashesAndWrappingQuotes() {
        val orig = "bonjour demain on voit le projet merci"
        val candidate = "« ### Bonjour — demain — **on voit** le projet, merci. »"
        val cleaned = NaturalStyle.cleanLlmTypography(orig, candidate)
        assertFalse(cleaned.contains("—"))
        assertFalse(cleaned.contains("###"))
        assertFalse(cleaned.contains("**"))
        assertFalse(cleaned.startsWith("«"))
        assertTrue(cleaned.contains("on voit"))
    }

    @Test
    fun preservesIntentionalTypographyCodeUrlsApostrophesAndIdentifiers() {
        val orig = "Voici `code __init__` — https://example.com et la période 2020–2025 **important**"
        val cleaned = NaturalStyle.cleanLlmTypography(orig, orig)
        assertEquals(orig, cleaned)

        // Décision Q2.6 : apostrophes typographiques `’` conservées par défaut
        val curly = "C’est l’heure d’y aller."
        assertEquals(curly, NaturalStyle.cleanLlmTypography("C'est l'heure d'y aller.", curly))
    }

    @Test
    fun detectsFrenchAiCliches() {
        val slop = "En somme, il convient de noter que ce rôle crucial est incontournable."
        val found = NaturalStyle.detectAiCliches(slop)
        assertTrue(found.contains("en somme"))
        assertTrue(found.contains("il convient de"))
        assertTrue(found.contains("incontournable"))
        assertTrue(NaturalStyle.detectAiCliches("On se retrouve demain matin à 9 h.").isEmpty())
    }
}
