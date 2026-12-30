package fr.tuxthographe.android.core

object TelemetrySanitizer {
    private val SECRET_PATTERNS: List<Regex> = listOf(
        Regex("AIza[0-9A-Za-z_\\-]{20,}"),
        Regex("AQ\\.[0-9A-Za-z_\\-]{16,}"),
        Regex("sk-ant-[0-9A-Za-z_\\-]{10,}"),
        Regex("sk-[0-9A-Za-z_\\-]{16,}"),
        Regex("gsk_[0-9A-Za-z_\\-]{16,}"),
        Regex("ghp_[0-9A-Za-z]{20,}"),
        Regex("github_pat_[0-9A-Za-z_]{20,}"),
        Regex("dpapi:[0-9A-Za-z+/=]+"),
        Regex("Bearer\\s+[0-9A-Za-z._\\-]{16,}", RegexOption.IGNORE_CASE),
    )

    private val USER_PATH_PATTERNS: List<Regex> = listOf(
        Regex("(?i)[A-Z]:\\\\{1,2}Users\\\\{1,2}[^\\\\/\\s:\"']+"),
        Regex("(?i)[A-Z]:/Users/[^/\\s:\"']+"),
        Regex("/home/[^/\\s:\"']+"),
        Regex("/Users/[^/\\s:\"']+"),
    )

    fun sanitizeUserPaths(value: String?): String {
        var out = value.orEmpty()
        if (out.isEmpty()) return out
        for (pattern in USER_PATH_PATTERNS) {
            out = pattern.replace(out) { "<USER_HOME>" }
        }
        return out
    }

    fun sanitizeString(value: String?, extraSecrets: Collection<String> = emptyList()): String {
        var result = value.orEmpty()
        for (secret in extraSecrets) {
            val clean = secret.trim()
            if (clean.length >= 6) {
                result = result.replace(clean, "[SECRET_MASQUÉ]")
            }
        }
        for (pattern in SECRET_PATTERNS) {
            result = pattern.replace(result) { "[SECRET_MASQUÉ]" }
        }
        return sanitizeUserPaths(result)
    }

    fun buildSanitizedMarkdownReport(
        appVersionName: String,
        appVersionCode: Int,
        androidRelease: String,
        deviceModel: String,
        config: AppConfig,
        configuredProviders: Map<String, Boolean>,
        accessibilityEnabled: Boolean,
        imeEnabled: Boolean,
        history: List<HistoryEntry>,
        extraSecrets: Collection<String>,
    ): String {
        val sb = StringBuilder()
        sb.appendLine("# Rapport de debug Tuxthographe Android")
        sb.appendLine()
        sb.appendLine("- Version : `$appVersionName` (`versionCode=$appVersionCode`)")
        sb.appendLine("- Appareil : `$deviceModel` (Android `$androidRelease`)")
        sb.appendLine("- Fournisseur actif : `${config.activeProvider}`")
        sb.appendLine("- Politique de routage : `${config.routingPolicy}`")
        sb.appendLine("- Mode utilisation : `${config.androidUsageMode}`")
        sb.appendLine("- Modèle rapide : `${config.fastMode.model}` (`power=${config.fastMode.powerLevel}`)")
        sb.appendLine("- Modèle reformulation : `${config.reformulateMode.model}` (`power=${config.reformulateMode.powerLevel}`)")
        sb.appendLine("- Bulle Accessibilité : `${if (accessibilityEnabled) "activée" else "désactivée"}`")
        sb.appendLine("- Clavier compagnon : `${if (imeEnabled) "activé" else "désactivé"}`")
        sb.appendLine("- Clés API configurées :")
        for (pid in LlmCommon.PROVIDER_ORDER) {
            val present = configuredProviders[pid] == true
            sb.appendLine("  - `$pid` : ${if (present) "[CONFIGURÉE]" else "absente"}")
        }
        sb.appendLine()
        sb.appendLine("## Historique récent (${history.size} entrées)")
        for (entry in history.take(15)) {
            sb.appendLine(
                "- [${entry.modeName}] app=`${entry.appSource}` profil=`${entry.profileId}` " +
                    "modèle=`${entry.model}` latence=`${entry.latencyMs}ms` " +
                    "tokens=${entry.inputTokens}/${entry.outputTokens}" +
                    if (entry.fallbackNote.isNotBlank()) " note=\"${entry.fallbackNote}\"" else ""
            )
        }
        return sanitizeString(sb.toString(), extraSecrets)
    }
}
