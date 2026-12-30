package fr.tuxthographe.android.ime

import android.graphics.Color

/**
 * Catalogue des 7 styles visuels de clavier (et barre minimaliste `companion_ime`)
 * ainsi que des suggestions de mots FR et du panneau Emoji.
 */
data class KeyboardThemeTokens(
    val id: String,
    val label: String,
    val shellBg: Int,
    val barBg: Int,
    val keyBg: Int,
    val keySpecialBg: Int,
    val keyBorder: Int,
    val accentBg: Int,
    val accentFg: Int,
    val textPrimary: Int,
    val textMuted: Int,
    val keyRadiusDp: Float,
    val enterRadiusDp: Float,
    val pillRadiusDp: Float,
    val keyGapDp: Float,
    val rowHeightDp: Float,
    val hasBorder: Boolean,
    val useMonospace: Boolean,
    val explicitLabels: Boolean = false,
)

object TuxKeyboardStyles {
    const val STYLE_GBOARD = "gboard"
    const val STYLE_IOS = "ios"
    const val STYLE_TE = "teenage_engineering"
    const val STYLE_CLASSIC_2000 = "classic_2000"
    const val STYLE_TYPEWRITER = "typewriter"
    const val STYLE_TERMINAL_OLED = "terminal_oled"
    const val STYLE_ZEN_COMFORT = "zen_comfort"

    val ALL_CHOICES: List<Pair<String, String>> = listOf(
        STYLE_GBOARD to "Google Pixel (Gboard)",
        STYLE_IOS to "Apple iOS (Minimaliste)",
        STYLE_TE to "Teenage Engineering (OP-1)",
        STYLE_CLASSIC_2000 to "Classique 2000s (Rétro)",
        STYLE_TYPEWRITER to "Machine à écrire (Olivetti)",
        STYLE_TERMINAL_OLED to "Terminal (OLED / E-Ink)",
        STYLE_ZEN_COMFORT to "Grand Confort / Zen (Proches)",
    )

    val VALID_IDS: Set<String> = ALL_CHOICES.map { it.first }.toSet()

    fun normalize(raw: String?): String {
        val clean = (raw ?: "").trim().lowercase()
        return if (clean in VALID_IDS) clean else STYLE_GBOARD
    }

    fun resolve(styleId: String, isLight: Boolean, isHighContrast: Boolean): KeyboardThemeTokens {
        if (isHighContrast) {
            return KeyboardThemeTokens(
                id = styleId,
                label = "Contraste élevé",
                shellBg = Color.BLACK,
                barBg = Color.parseColor("#0A0A0A"),
                keyBg = Color.parseColor("#141414"),
                keySpecialBg = Color.parseColor("#262626"),
                keyBorder = Color.WHITE,
                accentBg = Color.parseColor("#FFE600"),
                accentFg = Color.BLACK,
                textPrimary = Color.WHITE,
                textMuted = Color.parseColor("#E2E8F0"),
                keyRadiusDp = 6f,
                enterRadiusDp = 8f,
                pillRadiusDp = 6f,
                keyGapDp = 3f,
                rowHeightDp = 50f,
                hasBorder = true,
                useMonospace = false,
                explicitLabels = styleId == STYLE_ZEN_COMFORT,
            )
        }
        return when (normalize(styleId)) {
            STYLE_IOS -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_IOS, "Apple iOS",
                    shellBg = Color.parseColor("#D1D3D9"), barBg = Color.parseColor("#E5E5EA"),
                    keyBg = Color.WHITE, keySpecialBg = Color.parseColor("#AEB3BE"),
                    keyBorder = Color.parseColor("#8E8E93"), accentBg = Color.parseColor("#007AFF"),
                    accentFg = Color.WHITE, textPrimary = Color.BLACK, textMuted = Color.parseColor("#636366"),
                    keyRadiusDp = 6f, enterRadiusDp = 6f, pillRadiusDp = 6f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = false, useMonospace = false,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_IOS, "Apple iOS",
                    shellBg = Color.parseColor("#1C1C1E"), barBg = Color.parseColor("#2C2C2E"),
                    keyBg = Color.parseColor("#48484A"), keySpecialBg = Color.parseColor("#323234"),
                    keyBorder = Color.parseColor("#3A3A3C"), accentBg = Color.parseColor("#0A84FF"),
                    accentFg = Color.WHITE, textPrimary = Color.WHITE, textMuted = Color.parseColor("#AEAEB2"),
                    keyRadiusDp = 6f, enterRadiusDp = 6f, pillRadiusDp = 6f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = false, useMonospace = false,
                )
            }

            STYLE_TE -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_TE, "Teenage Engineering",
                    shellBg = Color.parseColor("#DCDEE4"), barBg = Color.parseColor("#F7F8FA"),
                    keyBg = Color.WHITE, keySpecialBg = Color.parseColor("#D4D7DF"),
                    keyBorder = Color.parseColor("#B4B9C4"), accentBg = Color.parseColor("#1F4E9E"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#16181D"), textMuted = Color.parseColor("#5C6170"),
                    keyRadiusDp = 4f, enterRadiusDp = 4f, pillRadiusDp = 4f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_TE, "Teenage Engineering",
                    shellBg = Color.parseColor("#111215"), barBg = Color.parseColor("#202226"),
                    keyBg = Color.parseColor("#2A2E35"), keySpecialBg = Color.parseColor("#1C1E22"),
                    keyBorder = Color.parseColor("#454A57"), accentBg = Color.parseColor("#2E67CE"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#F3F4F6"), textMuted = Color.parseColor("#828794"),
                    keyRadiusDp = 4f, enterRadiusDp = 4f, pillRadiusDp = 4f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            }

            STYLE_CLASSIC_2000 -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_CLASSIC_2000, "Classique 2000s",
                    shellBg = Color.parseColor("#D3D0C8"), barBg = Color.parseColor("#ECEAE4"),
                    keyBg = Color.parseColor("#F6F5F0"), keySpecialBg = Color.parseColor("#D5D2CA"),
                    keyBorder = Color.parseColor("#85837C"), accentBg = Color.parseColor("#1F4E9E"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#111111"), textMuted = Color.parseColor("#4E4D48"),
                    keyRadiusDp = 2f, enterRadiusDp = 2f, pillRadiusDp = 2f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_CLASSIC_2000, "Classique 2000s",
                    shellBg = Color.parseColor("#16171A"), barBg = Color.parseColor("#1C1E22"),
                    keyBg = Color.parseColor("#2A2E35"), keySpecialBg = Color.parseColor("#202226"),
                    keyBorder = Color.parseColor("#454A57"), accentBg = Color.parseColor("#2E67CE"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#F3F4F6"), textMuted = Color.parseColor("#969BA8"),
                    keyRadiusDp = 2f, enterRadiusDp = 2f, pillRadiusDp = 2f, keyGapDp = 2.5f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            }

            STYLE_TYPEWRITER -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_TYPEWRITER, "Machine à écrire",
                    shellBg = Color.parseColor("#EAE4D5"), barBg = Color.parseColor("#FAF8F2"),
                    keyBg = Color.parseColor("#FFFDF8"), keySpecialBg = Color.parseColor("#DDD4C1"),
                    keyBorder = Color.parseColor("#9A8F7A"), accentBg = Color.parseColor("#A62639"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#241F1A"), textMuted = Color.parseColor("#6B6154"),
                    keyRadiusDp = 24f, enterRadiusDp = 24f, pillRadiusDp = 24f, keyGapDp = 3f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_TYPEWRITER, "Machine à écrire",
                    shellBg = Color.parseColor("#1B1815"), barBg = Color.parseColor("#24201C"),
                    keyBg = Color.parseColor("#2E2924"), keySpecialBg = Color.parseColor("#221E1A"),
                    keyBorder = Color.parseColor("#574E44"), accentBg = Color.parseColor("#B83246"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#F5F0E6"), textMuted = Color.parseColor("#A89E90"),
                    keyRadiusDp = 24f, enterRadiusDp = 24f, pillRadiusDp = 24f, keyGapDp = 3f, rowHeightDp = 48f,
                    hasBorder = true, useMonospace = true,
                )
            }

            STYLE_TERMINAL_OLED -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_TERMINAL_OLED, "Terminal E-Ink",
                    shellBg = Color.WHITE, barBg = Color.parseColor("#F4F4F5"),
                    keyBg = Color.WHITE, keySpecialBg = Color.parseColor("#F4F4F5"),
                    keyBorder = Color.parseColor("#D4D4D8"), accentBg = Color.parseColor("#18181B"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#18181B"), textMuted = Color.parseColor("#71717A"),
                    keyRadiusDp = 2f, enterRadiusDp = 2f, pillRadiusDp = 2f, keyGapDp = 2f, rowHeightDp = 47f,
                    hasBorder = true, useMonospace = true,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_TERMINAL_OLED, "Terminal OLED",
                    shellBg = Color.parseColor("#050607"), barBg = Color.parseColor("#0D0F13"),
                    keyBg = Color.parseColor("#0F1115"), keySpecialBg = Color.parseColor("#161920"),
                    keyBorder = Color.parseColor("#262B36"), accentBg = Color.parseColor("#1F4E9E"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#E5E7EB"), textMuted = Color.parseColor("#828794"),
                    keyRadiusDp = 3f, enterRadiusDp = 3f, pillRadiusDp = 3f, keyGapDp = 2f, rowHeightDp = 47f,
                    hasBorder = true, useMonospace = true,
                )
            }

            STYLE_ZEN_COMFORT -> if (isLight) {
                KeyboardThemeTokens(
                    STYLE_ZEN_COMFORT, "Grand Confort",
                    shellBg = Color.parseColor("#EEF1F5"), barBg = Color.WHITE,
                    keyBg = Color.WHITE, keySpecialBg = Color.parseColor("#DCE2EC"),
                    keyBorder = Color.parseColor("#94A3B8"), accentBg = Color.parseColor("#1D4ED8"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#0F172A"), textMuted = Color.parseColor("#334155"),
                    keyRadiusDp = 8f, enterRadiusDp = 8f, pillRadiusDp = 8f, keyGapDp = 3.5f, rowHeightDp = 54f,
                    hasBorder = true, useMonospace = false, explicitLabels = true,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_ZEN_COMFORT, "Grand Confort",
                    shellBg = Color.parseColor("#141517"), barBg = Color.parseColor("#1C1E22"),
                    keyBg = Color.parseColor("#262930"), keySpecialBg = Color.parseColor("#1D2026"),
                    keyBorder = Color.parseColor("#525866"), accentBg = Color.parseColor("#2E67CE"),
                    accentFg = Color.WHITE, textPrimary = Color.WHITE, textMuted = Color.parseColor("#CBD5E1"),
                    keyRadiusDp = 8f, enterRadiusDp = 8f, pillRadiusDp = 8f, keyGapDp = 3.5f, rowHeightDp = 54f,
                    hasBorder = true, useMonospace = false, explicitLabels = true,
                )
            }

            else -> if (isLight) { // STYLE_GBOARD
                KeyboardThemeTokens(
                    STYLE_GBOARD, "Google Pixel",
                    shellBg = Color.parseColor("#ECEFF4"), barBg = Color.WHITE,
                    keyBg = Color.WHITE, keySpecialBg = Color.parseColor("#D7DFEC"),
                    keyBorder = Color.parseColor("#C5CBD6"), accentBg = Color.parseColor("#1F4E9E"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#18191C"), textMuted = Color.parseColor("#5B606E"),
                    keyRadiusDp = 8f, enterRadiusDp = 24f, pillRadiusDp = 18f, keyGapDp = 3f, rowHeightDp = 49f,
                    hasBorder = false, useMonospace = false,
                )
            } else {
                KeyboardThemeTokens(
                    STYLE_GBOARD, "Google Pixel",
                    shellBg = Color.parseColor("#181A1F"), barBg = Color.parseColor("#22252C"),
                    keyBg = Color.parseColor("#2C3039"), keySpecialBg = Color.parseColor("#22252C"),
                    keyBorder = Color.parseColor("#383D48"), accentBg = Color.parseColor("#2E67CE"),
                    accentFg = Color.WHITE, textPrimary = Color.parseColor("#F3F4F6"), textMuted = Color.parseColor("#969BA8"),
                    keyRadiusDp = 8f, enterRadiusDp = 24f, pillRadiusDp = 18f, keyGapDp = 3f, rowHeightDp = 49f,
                    hasBorder = false, useMonospace = false,
                )
            }
        }
    }
}

object TuxWordSuggester {
    private val ACCENT_FIXES = mapOf(
        "ete" to "été",
        "etre" to "être",
        "deja" to "déjà",
        "tres" to "très",
        "ca" to "ça",
        "francais" to "français",
        "francaise" to "française",
        "voila" to "voilà",
        "a" to "à",
        "ou" to "où",
        "apres" to "après",
        "aussi" to "aussi",
        "bientot" to "bientôt",
        "probleme" to "problème",
        "systeme" to "système",
        "repondre" to "répondre",
        "ecrire" to "écrire",
        "idee" to "idée",
        "desole" to "désolé",
        "desolee" to "désolée",
    )

    private val COMMON_WORDS = listOf(
        "bonjour", "bonsoir", "bonne", "merci", "beaucoup", "avec", "pour", "dans",
        "c'est", "qu'il", "aujourd'hui", "demain", "maintenant", "toujours", "jamais",
        "vraiment", "ensemble", "possible", "problème", "solution", "message", "travail",
        "français", "france", "téléphone", "ordinateur", "clavier", "correction",
        "parfait", "super", "génial", "d'accord", "excuse", "désolé", "salut",
        "comment", "pourquoi", "quand", "quelque", "personne", "quelqu'un", "maison",
    )

    val QUICK_EMOJIS = listOf(
        "😀", "😂", "😊", "😍", "🙏", "👍", "👏", "🎉",
        "❤️", "✨", "🔥", "💡", "✅", "⚡", "✍️", "🐧",
        "🤔", "😅", "😎", "🥳", "👌", "💬", "📌", "🚀",
    )

    fun suggest(currentPrefix: String, maxCount: Int = 3): List<String> {
        val clean = currentPrefix.trim().lowercase()
        if (clean.isEmpty()) return emptyList()
        val out = linkedSetOf<String>()
        ACCENT_FIXES[clean]?.let { out.add(it) }
        for (w in COMMON_WORDS) {
            if (w.startsWith(clean) && w != clean) {
                out.add(w)
                if (out.size >= maxCount) break
            }
        }
        return out.take(maxCount)
    }
}
