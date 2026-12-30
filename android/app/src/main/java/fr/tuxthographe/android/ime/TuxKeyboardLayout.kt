package fr.tuxthographe.android.ime

import fr.tuxthographe.android.core.AppConfig

/**
 * Moteur de disposition clavier léger intégré (AZERTY / QWERTY / Symboles / Numérique)
 * sans aucune dépendance GPL externe — 100 % pur Kotlin et testable en JUnit.
 */
object TuxKeyboardLayout {
    enum class KeyboardPage {
        LETTERS,
        SYMBOLS_1,
        SYMBOLS_2,
        NUMERIC,
    }

    enum class ShiftState {
        OFF,
        ONCE,
        CAPS_LOCK,
    }

    enum class KeyAction {
        CHAR,
        SHIFT,
        BACKSPACE,
        SPACE,
        ENTER,
        SWITCH_SYMBOLS_1,
        SWITCH_SYMBOLS_2,
        SWITCH_LETTERS,
        SWITCH_IME_OR_LAYOUT,
        TOGGLE_EMOJI,
    }

    data class KeySpec(
        val label: String,
        val output: String = label,
        val action: KeyAction = KeyAction.CHAR,
        val weight: Float = 1f,
        val popups: List<String> = emptyList(),
        val contentDescription: String = label,
    )

    // Constantes Android EditorInfo.IME_MASK_ACTION / IME_ACTION_* pour exécution JVM pure
    const val IME_MASK_ACTION = 0x000000FF
    const val IME_ACTION_GO = 2
    const val IME_ACTION_SEARCH = 3
    const val IME_ACTION_SEND = 4
    const val IME_ACTION_NEXT = 5
    const val IME_ACTION_DONE = 6
    const val IME_ACTION_PREVIOUS = 7

    val FRENCH_ACCENTS: Map<String, List<String>> = mapOf(
        "e" to listOf("é", "è", "ê", "ë", "€"),
        "a" to listOf("à", "â", "æ", "ä"),
        "u" to listOf("ù", "û", "ü"),
        "i" to listOf("î", "ï"),
        "o" to listOf("ô", "œ", "ö"),
        "c" to listOf("ç"),
        "y" to listOf("ÿ"),
        "n" to listOf("ñ"),
        "." to listOf("!", "?", "…", ";", ":", "'", "\""),
        "'" to listOf("’", "«", "»", "\""),
        "," to listOf("'", "’", ";", ":", "«", "»"),
    )

    private fun letterKey(ch: String, shift: ShiftState): KeySpec {
        val lower = ch.lowercase()
        val upper = ch.uppercase()
        val display = if (shift == ShiftState.OFF) lower else upper
        val rawPopups = FRENCH_ACCENTS[lower].orEmpty()
        val popups = if (shift == ShiftState.OFF) rawPopups else rawPopups.map { it.uppercase() }
        return KeySpec(
            label = display,
            output = display,
            action = KeyAction.CHAR,
            weight = 1f,
            popups = popups,
            contentDescription = display,
        )
    }

    private fun charKey(ch: String, weight: Float = 1f, description: String = ch): KeySpec {
        return KeySpec(
            label = ch,
            output = ch,
            action = KeyAction.CHAR,
            weight = weight,
            popups = FRENCH_ACCENTS[ch].orEmpty(),
            contentDescription = description,
        )
    }

    private fun shiftKey(shift: ShiftState): KeySpec {
        val (lbl, desc) = when (shift) {
            ShiftState.CAPS_LOCK -> "⇪" to "Verrouillage majuscules actif"
            ShiftState.ONCE -> "⬆" to "Majuscule active"
            ShiftState.OFF -> "⇧" to "Majuscule"
        }
        return KeySpec(label = lbl, output = "", action = KeyAction.SHIFT, weight = 1.45f, contentDescription = desc)
    }

    fun enterActionLabel(imeOptions: Int): String {
        return when (imeOptions and IME_MASK_ACTION) {
            IME_ACTION_SEARCH -> "🔍"
            IME_ACTION_SEND -> "➤"
            IME_ACTION_NEXT -> "→"
            IME_ACTION_PREVIOUS -> "←"
            IME_ACTION_GO -> "→"
            IME_ACTION_DONE -> "✓"
            else -> "↵"
        }
    }

    fun buildRows(
        layout: String = AppConfig.LAYOUT_AZERTY,
        page: KeyboardPage = KeyboardPage.LETTERS,
        shift: ShiftState = ShiftState.OFF,
        enterLabel: String = "↵",
    ): List<List<KeySpec>> {
        return when (page) {
            KeyboardPage.NUMERIC -> listOf(
                listOf(charKey("1"), charKey("2"), charKey("3"), KeySpec("⌫", "", KeyAction.BACKSPACE, 1f, contentDescription = "Effacer")),
                listOf(charKey("4"), charKey("5"), charKey("6"), charKey("-")),
                listOf(charKey("7"), charKey("8"), charKey("9"), charKey("+")),
                listOf(
                    KeySpec("ABC", "", KeyAction.SWITCH_LETTERS, 1f, contentDescription = "Lettres"),
                    charKey("0"),
                    charKey("."),
                    KeySpec(enterLabel, "\n", KeyAction.ENTER, 1f, contentDescription = "Valider"),
                ),
            )
            KeyboardPage.SYMBOLS_1 -> listOf(
                listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "0").map { charKey(it) },
                listOf("@", "#", "€", "_", "&", "-", "+", "(", ")", "/").map { charKey(it) },
                buildList {
                    add(KeySpec("=\\<", "", KeyAction.SWITCH_SYMBOLS_2, 1.4f, contentDescription = "Autres symboles"))
                    listOf("*", "\"", "'", ":", ";", "!", "?").forEach { add(charKey(it)) }
                    add(KeySpec("⌫", "", KeyAction.BACKSPACE, 1.4f, contentDescription = "Effacer"))
                },
                listOf(
                    KeySpec("ABC", "", KeyAction.SWITCH_LETTERS, 1.4f, contentDescription = "Lettres"),
                    charKey(",", 1f, "Virgule"),
                    KeySpec("🌐", "", KeyAction.SWITCH_IME_OR_LAYOUT, 1f, contentDescription = "Changer de disposition ou de clavier"),
                    KeySpec("Espace", " ", KeyAction.SPACE, 3.8f, contentDescription = "Espace"),
                    charKey(".", 1f, "Point"),
                    KeySpec(enterLabel, "\n", KeyAction.ENTER, 1.4f, contentDescription = "Entrée"),
                ),
            )
            KeyboardPage.SYMBOLS_2 -> listOf(
                listOf("~", "`", "|", "•", "√", "π", "÷", "×", "§", "Δ").map { charKey(it) },
                listOf("£", "¢", "¥", "^", "°", "=", "{", "}", "\\", "%").map { charKey(it) },
                buildList {
                    add(KeySpec("?123", "", KeyAction.SWITCH_SYMBOLS_1, 1.4f, contentDescription = "Chiffres et symboles"))
                    listOf("©", "®", "™", "✓", "[", "]", "«", "»").forEach { add(charKey(it)) }
                    add(KeySpec("⌫", "", KeyAction.BACKSPACE, 1.4f, contentDescription = "Effacer"))
                },
                listOf(
                    KeySpec("ABC", "", KeyAction.SWITCH_LETTERS, 1.4f, contentDescription = "Lettres"),
                    charKey(",", 1f, "Virgule"),
                    KeySpec("🌐", "", KeyAction.SWITCH_IME_OR_LAYOUT, 1f, contentDescription = "Changer de disposition ou de clavier"),
                    KeySpec("Espace", " ", KeyAction.SPACE, 3.8f, contentDescription = "Espace"),
                    charKey(".", 1f, "Point"),
                    KeySpec(enterLabel, "\n", KeyAction.ENTER, 1.4f, contentDescription = "Entrée"),
                ),
            )
            KeyboardPage.LETTERS -> {
                val isQwerty = layout.equals(AppConfig.LAYOUT_QWERTY, ignoreCase = true)
                val row1 = if (isQwerty) {
                    listOf("q", "w", "e", "r", "t", "y", "u", "i", "o", "p")
                } else {
                    listOf("a", "z", "e", "r", "t", "y", "u", "i", "o", "p")
                }
                val row2 = if (isQwerty) {
                    listOf("a", "s", "d", "f", "g", "h", "j", "k", "l")
                } else {
                    listOf("q", "s", "d", "f", "g", "h", "j", "k", "l", "m")
                }
                val row3Letters = if (isQwerty) {
                    listOf("z", "x", "c", "v", "b", "n", "m")
                } else {
                    listOf("w", "x", "c", "v", "b", "n")
                }
                listOf(
                    row1.map { letterKey(it, shift) },
                    row2.map { letterKey(it, shift) },
                    buildList {
                        add(shiftKey(shift))
                        row3Letters.forEach { add(letterKey(it, shift)) }
                        add(KeySpec("⌫", "", KeyAction.BACKSPACE, 1.45f, contentDescription = "Effacer"))
                    },
                    listOf(
                        KeySpec("?123", "", KeyAction.SWITCH_SYMBOLS_1, 1.25f, contentDescription = "Chiffres et symboles"),
                        KeySpec("☺", "", KeyAction.TOGGLE_EMOJI, 0.9f, contentDescription = "Émojis"),
                        charKey(",", 0.75f, "Virgule"),
                        KeySpec("🌐", "", KeyAction.SWITCH_IME_OR_LAYOUT, 0.85f, contentDescription = "Changer de disposition ou de clavier"),
                        KeySpec(if (isQwerty) "EN · QWERTY" else "FR · AZERTY", " ", KeyAction.SPACE, 3.35f, contentDescription = "Espace"),
                        charKey(".", 0.75f, "Point"),
                        KeySpec(enterLabel, "\n", KeyAction.ENTER, 1.35f, contentDescription = "Entrée"),
                    ),
                )
            }
        }
    }

    fun nextShiftAfterTap(current: ShiftState, isDoubleTap: Boolean): ShiftState {
        if (isDoubleTap) {
            return if (current == ShiftState.CAPS_LOCK) ShiftState.OFF else ShiftState.CAPS_LOCK
        }
        return when (current) {
            ShiftState.OFF -> ShiftState.ONCE
            ShiftState.ONCE, ShiftState.CAPS_LOCK -> ShiftState.OFF
        }
    }

    fun nextShiftAfterChar(current: ShiftState): ShiftState {
        return when (current) {
            ShiftState.ONCE -> ShiftState.OFF
            ShiftState.CAPS_LOCK -> ShiftState.CAPS_LOCK
            ShiftState.OFF -> ShiftState.OFF
        }
    }

    fun shouldAutoCapitalize(textBeforeCursor: String, isNoCapOrProtectedField: Boolean): Boolean {
        if (isNoCapOrProtectedField) return false
        if (textBeforeCursor.isEmpty()) return true
        val trimmedEnd = textBeforeCursor.trimEnd(' ', '\t')
        if (trimmedEnd.isEmpty()) return true
        if (textBeforeCursor.endsWith('\n')) return true
        val last = trimmedEnd.last()
        return last == '.' || last == '!' || last == '?'
    }
}
