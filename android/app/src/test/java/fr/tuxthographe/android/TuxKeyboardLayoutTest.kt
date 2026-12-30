package fr.tuxthographe.android

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.ime.TuxKeyboardLayout
import fr.tuxthographe.android.ime.TuxKeyboardStyles
import fr.tuxthographe.android.ime.TuxWordSuggester
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TuxKeyboardLayoutTest {
    @Test
    fun buildsAzertyAndQwertyRowsWithFrenchAccents() {
        val azerty = TuxKeyboardLayout.buildRows(
            layout = AppConfig.LAYOUT_AZERTY,
            page = TuxKeyboardLayout.KeyboardPage.LETTERS,
            shift = TuxKeyboardLayout.ShiftState.OFF,
        )
        assertEquals(4, azerty.size)
        assertEquals(listOf("a", "z", "e", "r", "t", "y", "u", "i", "o", "p"), azerty[0].map { it.label })
        assertEquals("m", azerty[1].last().label)
        val eKey = azerty[0][2]
        assertTrue(eKey.popups.contains("é"))
        assertTrue(eKey.popups.contains("è"))
        assertTrue(eKey.popups.contains("ê"))
        val cKey = azerty[2].first { it.label == "c" }
        assertEquals(listOf("ç"), cKey.popups)

        val qwerty = TuxKeyboardLayout.buildRows(
            layout = AppConfig.LAYOUT_QWERTY,
            page = TuxKeyboardLayout.KeyboardPage.LETTERS,
            shift = TuxKeyboardLayout.ShiftState.ONCE,
        )
        assertEquals(listOf("Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P"), qwerty[0].map { it.label })
        assertTrue(qwerty[0][2].popups.contains("É"))
    }

    @Test
    fun buildsSymbolsAndNumericPages() {
        val sym1 = TuxKeyboardLayout.buildRows(page = TuxKeyboardLayout.KeyboardPage.SYMBOLS_1)
        assertEquals(listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"), sym1[0].map { it.label })
        assertTrue(sym1[1].any { it.label == "€" })

        val sym2 = TuxKeyboardLayout.buildRows(page = TuxKeyboardLayout.KeyboardPage.SYMBOLS_2)
        assertTrue(sym2[2].any { it.label == "«" })
        assertTrue(sym2[2].any { it.label == "»" })

        val num = TuxKeyboardLayout.buildRows(page = TuxKeyboardLayout.KeyboardPage.NUMERIC)
        assertEquals(4, num.size)
        assertEquals(listOf("1", "2", "3"), num[0].take(3).map { it.label })
    }

    @Test
    fun shiftStateAndAutoCapitalizationWorkProperly() {
        assertEquals(TuxKeyboardLayout.ShiftState.ONCE, TuxKeyboardLayout.nextShiftAfterTap(TuxKeyboardLayout.ShiftState.OFF, false))
        assertEquals(TuxKeyboardLayout.ShiftState.OFF, TuxKeyboardLayout.nextShiftAfterTap(TuxKeyboardLayout.ShiftState.ONCE, false))
        assertEquals(TuxKeyboardLayout.ShiftState.CAPS_LOCK, TuxKeyboardLayout.nextShiftAfterTap(TuxKeyboardLayout.ShiftState.ONCE, true))
        assertEquals(TuxKeyboardLayout.ShiftState.OFF, TuxKeyboardLayout.nextShiftAfterTap(TuxKeyboardLayout.ShiftState.CAPS_LOCK, true))

        assertEquals(TuxKeyboardLayout.ShiftState.OFF, TuxKeyboardLayout.nextShiftAfterChar(TuxKeyboardLayout.ShiftState.ONCE))
        assertEquals(TuxKeyboardLayout.ShiftState.CAPS_LOCK, TuxKeyboardLayout.nextShiftAfterChar(TuxKeyboardLayout.ShiftState.CAPS_LOCK))

        assertTrue(TuxKeyboardLayout.shouldAutoCapitalize("", false))
        assertTrue(TuxKeyboardLayout.shouldAutoCapitalize("Bonjour. ", false))
        assertTrue(TuxKeyboardLayout.shouldAutoCapitalize("Salut!\n", false))
        assertFalse(TuxKeyboardLayout.shouldAutoCapitalize("Bonjour ", false))
        assertFalse(TuxKeyboardLayout.shouldAutoCapitalize("", true))
    }

    @Test
    fun mapsEnterActionLabels() {
        assertEquals("🔍", TuxKeyboardLayout.enterActionLabel(TuxKeyboardLayout.IME_ACTION_SEARCH))
        assertEquals("➤", TuxKeyboardLayout.enterActionLabel(TuxKeyboardLayout.IME_ACTION_SEND))
        assertEquals("→", TuxKeyboardLayout.enterActionLabel(TuxKeyboardLayout.IME_ACTION_NEXT))
        assertEquals("✓", TuxKeyboardLayout.enterActionLabel(TuxKeyboardLayout.IME_ACTION_DONE))
        assertEquals("↵", TuxKeyboardLayout.enterActionLabel(0))
    }

    @Test
    fun supportsAllSevenKeyboardStylesEmojiKeyAndFrenchSuggestions() {
        assertEquals(7, TuxKeyboardStyles.ALL_CHOICES.size)
        assertEquals(TuxKeyboardStyles.STYLE_GBOARD, TuxKeyboardStyles.normalize("unknown_style"))
        assertEquals(TuxKeyboardStyles.STYLE_CLASSIC_2000, TuxKeyboardStyles.normalize(" CLASSIC_2000 "))

        val azerty = TuxKeyboardLayout.buildRows(
            layout = AppConfig.LAYOUT_AZERTY,
            page = TuxKeyboardLayout.KeyboardPage.LETTERS,
            shift = TuxKeyboardLayout.ShiftState.OFF,
        )
        assertTrue(azerty[3].any { it.action == TuxKeyboardLayout.KeyAction.TOGGLE_EMOJI })
        assertTrue(TuxWordSuggester.QUICK_EMOJIS.isNotEmpty())

        assertTrue(TuxWordSuggester.suggest("francais").contains("français"))
        assertTrue(TuxWordSuggester.suggest("ete").contains("été"))
        assertTrue(TuxWordSuggester.suggest("bon").contains("bonjour"))
    }
}
