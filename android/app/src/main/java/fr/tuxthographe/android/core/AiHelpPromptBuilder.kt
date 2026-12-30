package fr.tuxthographe.android.core

/**
 * Générateur de prompt d'aide contextuel « Ceinture + Bretelles » pour Android (`Q4.2`).
 * Prêt à être partagé via `Intent.createChooser(Intent.ACTION_SEND)` vers toutes les apps IA installées.
 * Zéro texte rédigé, zéro clé API, zéro liste noire inclus.
 */
object AiHelpPromptBuilder {
    const val AI_DOC_RAW_URL = "https://raw.githubusercontent.com/AlaarYo/Tuxthographe/main/docs/AIDE_IA.md"

    fun buildPrompt(
        appVersion: String,
        androidRelease: String,
        activeProvider: String,
        routingPolicy: String,
        usageMode: String,
        imeEnabled: Boolean,
        imeIsDefault: Boolean,
        isOnline: Boolean,
        isMetered: Boolean,
        currentScreen: String,
        lastErrorCode: String = "",
        userQuestion: String = "",
        extraSecrets: Collection<String> = emptyList(),
    ): String {
        val provLabel = LlmCommon.getProviderLabel(activeProvider, short = false)
        val policyLabel = when (routingPolicy) {
            "private_strict" -> "Hors-ligne strict"
            "local_first" -> "Local prioritaire"
            "cloud_first" -> "En ligne prioritaire"
            else -> "Automatique"
        }
        val isFull = usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD ||
            usageMode == AppConfig.USAGE_MODE_FULL_KEYBOARD_FUTURE
        val modeLabel = when (usageMode) {
            AppConfig.USAGE_MODE_FULL_KEYBOARD, AppConfig.USAGE_MODE_FULL_KEYBOARD_FUTURE ->
                "Clavier complet Tuxthographe (AZERTY/QWERTY)"
            AppConfig.USAGE_MODE_MINIMALIST -> "Version minimaliste (sans clavier)"
            else -> "Clavier compagnon sans saisie"
        }
        val netLabel = when {
            !isOnline -> "hors-ligne"
            isMetered -> "en ligne (données mobiles / limitée)"
            else -> "en ligne"
        }
        val imeStatus = when {
            isFull && imeIsDefault -> "activé et défini comme clavier principal (mode clavier complet)"
            imeIsDefault -> "activé (ATTENTION : défini par défaut par erreur)"
            imeEnabled -> if (isFull) "activé (pas encore défini par défaut)" else "activé correctement (pas par défaut)"
            else -> "désactivé"
        }

        val sb = StringBuilder()
        sb.appendLine("Aide-moi avec l'application Android Tuxthographe (correcteur de texte en français).")
        sb.appendLine("Parle-moi en français simple, étape par étape, sans jargon technique. Ne me demande jamais de coller ma clé API.")
        sb.appendLine()
        sb.appendLine("Guide officiel (si tu peux le lire) : $AI_DOC_RAW_URL")
        sb.appendLine()
        sb.appendLine("Contexte technique minimal (sans donnée personnelle) :")
        sb.appendLine("- Version : $appVersion")
        sb.appendLine("- Système : Android $androidRelease")
        sb.appendLine("- Mode choisi : $modeLabel")
        sb.appendLine("- Clavier compagnon : $imeStatus")
        sb.appendLine("- Service choisi : $provLabel (mode : $policyLabel)")
        sb.appendLine("- Connexion : $netLabel")
        sb.appendLine("- Écran actuel : ${currentScreen.take(48).ifBlank { "Accueil" }}")

        val code = lastErrorCode.trim().uppercase()
        if (code.startsWith("TUX-")) {
            val desc = ErrorCatalog.getDescriptor(code)
            sb.appendLine("- Dernière erreur affichée : ${desc.code} — ${desc.title}")
            sb.appendLine("  Explication officielle : ${desc.message}")
            desc.actions.firstOrNull()?.let { sb.appendLine("  Piste conseillée : $it") }
        }

        val cleanQ = TelemetrySanitizer.sanitizeString(userQuestion.trim(), extraSecrets).take(600)
        sb.appendLine()
        if (cleanQ.isNotEmpty()) {
            sb.append("Ma question : $cleanQ")
        } else {
            sb.append("Explique-moi simplement quoi faire pour résoudre mon problème ou bien utiliser cet écran.")
        }
        return TelemetrySanitizer.sanitizeString(sb.toString(), extraSecrets)
    }
}
