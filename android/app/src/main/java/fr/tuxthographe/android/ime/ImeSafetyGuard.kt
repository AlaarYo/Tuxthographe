package fr.tuxthographe.android.ime

import fr.tuxthographe.android.core.AppConfig
import fr.tuxthographe.android.core.LlmCommon

/**
 * Garde-fous purs Kotlin (100 % testables en JUnit) pour le clavier compagnon anti-reboot.
 */
object ImeSafetyGuard {
    enum class StartAction {
        ALLOW,
        BLOCK_PROTECTED_FIELD,
        AUTO_SWITCH_AWAY,
    }

    enum class BadgeSeverity {
        OK,
        WARNING,
        ERROR,
    }

    data class EngineBadge(
        val symbol: String,
        val label: String,
        val severity: BadgeSeverity,
    ) {
        val displayText: String get() = "$symbol $label"
    }

    // Constantes Android InputType reproduites pour exécution JVM pure (pas de dépendance runtime Android)
    const val TYPE_MASK_CLASS = 0x0000000F
    const val TYPE_MASK_VARIATION = 0x00000FF0
    const val TYPE_CLASS_NUMBER = 0x00000002
    const val TYPE_CLASS_PHONE = 0x00000003
    const val TYPE_CLASS_DATETIME = 0x00000004
    const val TYPE_CLASS_TEXT = 0x00000001
    const val TYPE_TEXT_VARIATION_PASSWORD = 0x00000080
    const val TYPE_TEXT_VARIATION_VISIBLE_PASSWORD = 0x00000090
    const val TYPE_TEXT_VARIATION_WEB_PASSWORD = 0x000000E0
    const val TYPE_NUMBER_VARIATION_PASSWORD = 0x00000010

    const val EARLY_BOOT_WINDOW_MS = 120_000L

    fun isProtectedInputType(inputType: Int): Boolean {
        if (inputType == 0) return false
        val cls = inputType and TYPE_MASK_CLASS
        val variation = inputType and TYPE_MASK_VARIATION
        if (cls == TYPE_CLASS_NUMBER && variation == TYPE_NUMBER_VARIATION_PASSWORD) return true
        if (cls == TYPE_CLASS_NUMBER || cls == TYPE_CLASS_PHONE || cls == TYPE_CLASS_DATETIME) return true
        if (cls == TYPE_CLASS_TEXT && (
                variation == TYPE_TEXT_VARIATION_PASSWORD ||
                    variation == TYPE_TEXT_VARIATION_VISIBLE_PASSWORD ||
                    variation == TYPE_TEXT_VARIATION_WEB_PASSWORD
                )
        ) {
            return true
        }
        return false
    }

    fun isNumericOrPhoneInputType(inputType: Int): Boolean {
        if (inputType == 0) return false
        val cls = inputType and TYPE_MASK_CLASS
        return cls == TYPE_CLASS_NUMBER || cls == TYPE_CLASS_PHONE
    }

    fun isSamsungDevice(manufacturer: String?): Boolean {
        return manufacturer.orEmpty().trim().contains("samsung", ignoreCase = true)
    }

    fun shouldShowDefaultImeDangerBanner(isTuxDefaultIme: Boolean, isFullKeyboardMode: Boolean): Boolean {
        return isTuxDefaultIme && !isFullKeyboardMode
    }

    /**
     * En mode compagnon sans clavier (Q6.1) : le bouton `↩ Annuler` s'affiche uniquement
     * lorsqu'on revient sur Tux (pas juste avant le retour auto vers l'autre clavier).
     * En mode clavier complet : `↩ Annuler` reste visible immédiatement au-dessus des lettres.
     */
    fun shouldShowUndoButton(
        hasUndoSnapshot: Boolean,
        isFullKeyboardMode: Boolean,
        justCompletedCorrectionInThisSession: Boolean,
    ): Boolean {
        if (!hasUndoSnapshot) return false
        return if (isFullKeyboardMode) true else !justCompletedCorrectionInThisSession
    }

    fun evaluateStartAction(
        isUserUnlocked: Boolean,
        uptimeMs: Long,
        isTuxDefaultIme: Boolean,
        isProtectedField: Boolean,
        restarting: Boolean,
        userExplicitlySwitched: Boolean = false,
        isFullKeyboardMode: Boolean = false,
    ): StartAction {
        if (!isUserUnlocked) {
            return if (isFullKeyboardMode) StartAction.BLOCK_PROTECTED_FIELD else StartAction.AUTO_SWITCH_AWAY
        }
        if (!isFullKeyboardMode && isTuxDefaultIme && uptimeMs in 0..EARLY_BOOT_WINDOW_MS && !restarting && !userExplicitlySwitched) {
            return StartAction.AUTO_SWITCH_AWAY
        }
        if (isProtectedField) return StartAction.BLOCK_PROTECTED_FIELD
        return StartAction.ALLOW
    }

    fun formatEngineBadge(
        provider: String,
        hasKey: Boolean,
        isLocalUrl: Boolean,
        isOnline: Boolean,
        routingPolicy: String = AppConfig.POLICY_AUTO,
        hasLocalLlmInstalled: Boolean = false,
        hasGrammalecteInstalled: Boolean = false,
    ): EngineBadge {
        if (routingPolicy == AppConfig.POLICY_PRIVATE_STRICT) {
            return when {
                hasLocalLlmInstalled -> EngineBadge("●", "Local · IA", BadgeSeverity.OK)
                hasGrammalecteInstalled -> EngineBadge("■", "Classique · sans IA", BadgeSeverity.WARNING)
                else -> EngineBadge("■", "Hors-ligne", BadgeSeverity.WARNING)
            }
        }
        if (routingPolicy == AppConfig.POLICY_LOCAL_FIRST) {
            if (hasLocalLlmInstalled) return EngineBadge("●", "Local · IA", BadgeSeverity.OK)
            if (hasGrammalecteInstalled) return EngineBadge("■", "Classique · sans IA", BadgeSeverity.WARNING)
        }
        if (isLocalUrl && provider == LlmCommon.PROVIDER_OPENAI_COMPAT) {
            return EngineBadge("●", "Local · LAN", BadgeSeverity.OK)
        }
        if (!isOnline) {
            return when {
                hasLocalLlmInstalled -> EngineBadge("●", "Local · IA", BadgeSeverity.OK)
                hasGrammalecteInstalled -> EngineBadge("■", "Classique · sans IA", BadgeSeverity.WARNING)
                else -> EngineBadge("✕", "Hors-ligne", BadgeSeverity.ERROR)
            }
        }
        if (!hasKey) {
            return when {
                hasLocalLlmInstalled -> EngineBadge("●", "Local · IA", BadgeSeverity.OK)
                hasGrammalecteInstalled -> EngineBadge("■", "Classique · sans IA", BadgeSeverity.WARNING)
                else -> EngineBadge("▲", "Clé requise", BadgeSeverity.WARNING)
            }
        }
        val shortName = LlmCommon.getProviderLabel(provider, short = true)
        return EngineBadge("●", "Cloud · $shortName", BadgeSeverity.OK)
    }
}
