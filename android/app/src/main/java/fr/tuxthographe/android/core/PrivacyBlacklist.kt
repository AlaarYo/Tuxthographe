package fr.tuxthographe.android.core

import java.net.URI

data class PrivacyCheckResult(
    val blocked: Boolean = false,
    val reason: String = "",
    val matchedRule: String = "",
    val matchSource: String = "", // "package" | "keyword" | ""
)

/**
 * Liste noire Confidentialité Android par `packageName` (et mots-clés de domaines / libellés).
 * Vide par défaut (décision Q1.3) — les suggestions ci-dessous sont activables en 1 clic par l'utilisateur.
 */
object PrivacyBlacklist {
    val SUGGESTED_ANDROID_BLACKLIST_PACKAGES: List<String> = listOf(
        // Gestionnaires de mots de passe & messageries chiffrées
        "com.x8bit.bitwarden",
        "com.kunzisoft.keepass.free",
        "com.kunzisoft.keepass.libre",
        "com.agilebits.onepassword",
        "proton.android.pass",
        "com.dashlane",
        "com.nordpass.android.app.password.manager",
        "io.enpass.app",
        "org.thoughtcrime.securesms",
        // Banques & paiements FR / EU
        "fr.bnpparibas.mescomptes",
        "fr.creditagricole.androidapp",
        "com.boursorama.android.clients",
        "mobi.societegenerale.mobile.lappli",
        "com.caisseepargne.android.mobilebanking",
        "fr.lcl.android.customerarea",
        "com.lapostebanquepostale.mobilebanking",
        "com.revolut.revolut",
        "com.paypal.android.p2pmobile",
        // Santé & impôts
        "fr.gouv.impots.particuliers",
        "fr.cnamts.it.activity",
        "fr.doctolib.www",
    )

    val SUGGESTED_BLACKLIST_KEYWORDS: List<String> = listOf(
        "impots.gouv",
        "ameli",
        "doctolib",
        "mon-espace-sante",
        "banque",
        "credit agricole",
        "bnp",
        "bnpparibas",
        "societe generale",
        "boursorama",
        "boursobank",
        "caisse d'epargne",
        "lcl",
        "la banque postale",
        "revolut",
        "paypal",
        "coffre-fort",
        "mot de passe",
        "password manager",
        "keepass",
        "bitwarden",
        "1password",
        "enpass",
        "dashlane",
        "nordpass",
        "protonpass",
        "pass.proton",
    )

    fun evaluate(
        packageName: String = "",
        appLabel: String = "",
        extraHint: String = "",
        blacklistPackages: Collection<String> = emptyList(),
        blacklistKeywords: Collection<String> = emptyList(),
        enabled: Boolean = true,
    ): PrivacyCheckResult {
        if (!enabled) return PrivacyCheckResult()

        val pkgNorm = packageName.trim().lowercase()
        if (pkgNorm.isNotEmpty()) {
            for (rawPkg in blacklistPackages) {
                val token = rawPkg.trim().lowercase()
                if (token.isEmpty()) continue
                if (pkgNorm == token) {
                    return PrivacyCheckResult(
                        blocked = true,
                        reason = "Application protégée ($token)",
                        matchedRule = token,
                        matchSource = "package",
                    )
                }
            }
        }

        val haystack = "$packageName $appLabel $extraHint".lowercase()
        for (rawKw in blacklistKeywords) {
            val kw = rawKw.trim().lowercase()
            if (kw.isEmpty()) continue
            val pat = Regex("(?<!\\w)${Regex.escape(kw)}(?!\\w)")
            if (pat.containsMatchIn(haystack)) {
                return PrivacyCheckResult(
                    blocked = true,
                    reason = "Contexte sensible détecté ($kw)",
                    matchedRule = kw,
                    matchSource = "keyword",
                )
            }
        }
        return PrivacyCheckResult()
    }

    fun isLocalOpenAiUrl(baseUrl: String?): Boolean {
        val raw = baseUrl.orEmpty().trim()
        if (raw.isEmpty()) return false
        return try {
            val host = URI(raw).host?.trim()?.lowercase().orEmpty()
            if (host == "localhost" || host == "127.0.0.1" || host == "::1") return true
            if (host.startsWith("192.168.") || host.startsWith("10.")) return true
            if (host.endsWith(".ts.net") || host.endsWith(".local")) return true
            val parts = host.split('.')
            if (parts.size == 4) {
                val a = parts[0].toIntOrNull()
                val b = parts[1].toIntOrNull()
                if (a == 172 && b != null && b in 16..31) return true
                // Tailscale / CGNAT RFC6598 (100.64.0.0/10)
                if (a == 100 && b != null && b in 64..127) return true
            }
            false
        } catch (_: Exception) {
            false
        }
    }
}
