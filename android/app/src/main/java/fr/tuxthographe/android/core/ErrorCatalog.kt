package fr.tuxthographe.android.core

/**
 * Description utilisateur et technique d'un code d'erreur Tuxthographe stable (`TUX-*`).
 * Aligné sur `tuxthographe/core/error_catalog.py` (16 codes).
 */
data class ErrorDescriptor(
    val code: String,
    val title: String,
    val message: String,
    val actions: List<String>,
    val category: String,
    val retryable: Boolean = false,
)

class TuxCatalogError(
    code: String,
    val detail: String = "",
    val provider: String = "",
    val statusCode: Int = 0,
    val attempts: List<AttemptMetric> = emptyList(),
) : RuntimeException(
    buildString {
        val desc = ErrorCatalog.getDescriptor(code)
        append("[${desc.code}] ")
        append(detail.trim().ifEmpty { "${desc.title} : ${desc.message}" })
    }
) {
    val descriptor: ErrorDescriptor = ErrorCatalog.getDescriptor(code)
    val code: String = descriptor.code
}

data class AttemptMetric(
    val provider: String = "",
    val model: String = "",
    val keyIndex: Int = 0,
    val httpStatus: Int = 0,
    val ttftMs: Long = 0L,
    val latencyMs: Long = 0L,
    val outcome: String = "",
    val errorCode: String = "",
    val errorDetail: String = "",
    val streamed: Boolean = false,
)

class TtftTimeoutException(
    message: String,
    val ttftLimitMs: Long = 0L,
) : RuntimeException(message)

object ErrorCatalog {
    val CODES: List<String> = listOf(
        "TUX-API-401",
        "TUX-API-402",
        "TUX-API-404",
        "TUX-API-429",
        "TUX-API-503",
        "TUX-API-TIMEOUT",
        "TUX-API-KEY-MISSING",
        "TUX-API-EMPTY",
        "TUX-NET-OFF",
        "TUX-NET-DNS",
        "TUX-PRIV-BLOCK",
        "TUX-OS-ADMIN",
        "TUX-UIA-BLOCK",
        "TUX-LOC-OOM",
        "TUX-LOC-UNAVAIL",
        "TUX-UNKNOWN",
    )

    val ERROR_CATALOG: Map<String, ErrorDescriptor> = linkedMapOf(
        "TUX-API-401" to ErrorDescriptor(
            code = "TUX-API-401",
            title = "Clé d'accès refusée",
            message = "La clé du service d'IA est invalide, expirée ou n'a pas les droits nécessaires.",
            actions = listOf(
                "Vérifie ou remplace la clé dans Moteur & Clés.",
                "Ajoute une deuxième clé de secours si besoin.",
            ),
            category = "api",
            retryable = false,
        ),
        "TUX-API-402" to ErrorDescriptor(
            code = "TUX-API-402",
            title = "Crédits insuffisants",
            message = "Le compte lié à cette clé n'a plus de crédits disponibles.",
            actions = listOf(
                "Recharge le compte du service ou utilise une autre clé.",
                "Passe temporairement sur un autre service.",
            ),
            category = "api",
            retryable = false,
        ),
        "TUX-API-404" to ErrorDescriptor(
            code = "TUX-API-404",
            title = "Modèle introuvable",
            message = "Le modèle demandé n'existe plus ou n'est pas accessible avec cette clé.",
            actions = listOf(
                "Recharge la liste des modèles disponibles.",
                "Choisis un modèle recommandé.",
            ),
            category = "api",
            retryable = false,
        ),
        "TUX-API-429" to ErrorDescriptor(
            code = "TUX-API-429",
            title = "Limite atteinte",
            message = "Trop de requêtes ont été envoyées ou le quota de la clé est épuisé.",
            actions = listOf(
                "Patiente quelques instants ou ajoute une clé de secours.",
                "Active la bascule automatique vers un autre service.",
            ),
            category = "api",
            retryable = true,
        ),
        "TUX-API-503" to ErrorDescriptor(
            code = "TUX-API-503",
            title = "Service temporairement surchargé",
            message = "Le serveur d'IA est momentanément saturé et ne peut pas répondre.",
            actions = listOf(
                "Réessaye dans quelques secondes.",
                "Tuxthographe bascule automatiquement si un modèle de secours est disponible.",
            ),
            category = "api",
            retryable = true,
        ),
        "TUX-API-TIMEOUT" to ErrorDescriptor(
            code = "TUX-API-TIMEOUT",
            title = "Réponse trop lente",
            message = "Le service d'IA a mis trop de temps à commencer ou finir sa réponse.",
            actions = listOf(
                "Réessaye ou choisis un modèle plus rapide.",
                "Vérifie la qualité de ta connexion internet.",
            ),
            category = "api",
            retryable = true,
        ),
        "TUX-API-KEY-MISSING" to ErrorDescriptor(
            code = "TUX-API-KEY-MISSING",
            title = "Aucune clé configurée",
            message = "Aucune clé d'accès n'est renseignée pour le service d'IA choisi.",
            actions = listOf(
                "Ajoute une clé dans Moteur & Clés.",
                "Ou scanne le QR code depuis ton ordinateur.",
            ),
            category = "api",
            retryable = false,
        ),
        "TUX-API-EMPTY" to ErrorDescriptor(
            code = "TUX-API-EMPTY",
            title = "Réponse vide",
            message = "Le service d'IA n'a renvoyé aucun texte exploitable.",
            actions = listOf(
                "Réessaye une nouvelle fois.",
                "Si le problème persiste, change de modèle.",
            ),
            category = "api",
            retryable = true,
        ),
        "TUX-NET-OFF" to ErrorDescriptor(
            code = "TUX-NET-OFF",
            title = "Pas de connexion internet",
            message = "Ton appareil semble hors-ligne et aucun moteur local n'est prêt.",
            actions = listOf(
                "Vérifie ta connexion Wi-Fi ou mobile.",
                "Ou installe un moteur hors-ligne dans Moteur & Clés.",
            ),
            category = "network",
            retryable = true,
        ),
        "TUX-NET-DNS" to ErrorDescriptor(
            code = "TUX-NET-DNS",
            title = "Serveur inaccessible",
            message = "Impossible de joindre l'adresse du service d'IA.",
            actions = listOf(
                "Vérifie ta connexion internet, VPN ou réseau.",
                "Vérifie l'adresse personnalisée si tu utilises un serveur externe.",
            ),
            category = "network",
            retryable = true,
        ),
        "TUX-PRIV-BLOCK" to ErrorDescriptor(
            code = "TUX-PRIV-BLOCK",
            title = "Protégé — hors-ligne uniquement",
            message = "Cette application est dans la liste de confidentialité : rien n'a été envoyé sur internet.",
            actions = listOf(
                "Installe la correction hors-ligne (Grammalecte ~7 Mo ou IA locale) dans Moteur & Clés.",
                "Ou ajuste la liste de confidentialité dans Réglages.",
            ),
            category = "privacy",
            retryable = false,
        ),
        "TUX-OS-ADMIN" to ErrorDescriptor(
            code = "TUX-OS-ADMIN",
            title = "Fenêtre protégée (Système)",
            message = "Le système bloque le remplacement automatique dans cette fenêtre protégée.",
            actions = listOf(
                "Copie et colle manuellement depuis la zone d'essai.",
            ),
            category = "os",
            retryable = false,
        ),
        "TUX-UIA-BLOCK" to ErrorDescriptor(
            code = "TUX-UIA-BLOCK",
            title = "Zone de texte non détectée",
            message = "Par sécurité, Tuxthographe ne modifie pas automatiquement cette zone.",
            actions = listOf(
                "Sélectionne directement la phrase à corriger.",
            ),
            category = "os",
            retryable = false,
        ),
        "TUX-LOC-OOM" to ErrorDescriptor(
            code = "TUX-LOC-OOM",
            title = "Mémoire insuffisante pour l'IA locale",
            message = "Le moteur local n'a pas assez de mémoire vive disponible pour traiter ce texte.",
            actions = listOf(
                "Ferme quelques applications puis réessaye.",
                "Ou utilise un service en ligne / un modèle plus léger.",
            ),
            category = "local",
            retryable = true,
        ),
        "TUX-LOC-UNAVAIL" to ErrorDescriptor(
            code = "TUX-LOC-UNAVAIL",
            title = "Moteur local indisponible",
            message = "Aucun moteur hors-ligne n'est actuellement installé sur ce téléphone.",
            actions = listOf(
                "Installe Grammalecte (~7 Mo) ou une IA locale dans Moteur & Clés.",
                "Ou bascule vers Automatique / En ligne.",
            ),
            category = "local",
            retryable = false,
        ),
        "TUX-UNKNOWN" to ErrorDescriptor(
            code = "TUX-UNKNOWN",
            title = "Erreur inattendue",
            message = "Une erreur imprévue s'est produite pendant la correction.",
            actions = listOf(
                "Réessaye dans un instant.",
                "Utilise « Signaler un bug » dans Réglages si cela se reproduit.",
            ),
            category = "unknown",
            retryable = false,
        ),
    )

    fun getDescriptor(code: String?): ErrorDescriptor {
        val norm = code.orEmpty().trim().uppercase()
        return ERROR_CATALOG[norm] ?: ERROR_CATALOG.getValue("TUX-UNKNOWN")
    }

    fun classifyException(exc: Throwable, provider: String = "", statusCodeHint: Int = 0): ErrorDescriptor {
        if (exc is TuxCatalogError) return exc.descriptor
        if (exc is TtftTimeoutException) return ERROR_CATALOG.getValue("TUX-API-TIMEOUT")

        val excName = exc.javaClass.simpleName.lowercase()
        val raw = exc.message.orEmpty().trim()
        val low = raw.lowercase()
        val status = if (statusCodeHint != 0) statusCodeHint else extractStatusCodeFromThrowable(exc)

        if (excName.contains("ttft") || low.contains("ttft")) return ERROR_CATALOG.getValue("TUX-API-TIMEOUT")
        if (listOf("privacy_blacklist", "tux-priv-block", "liste de confidentialité").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-PRIV-BLOCK")
        }
        if (listOf("tux-os-admin", "uipi", "mode administrateur").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-OS-ADMIN")
        }
        if (listOf("tux-uia-block", "zone non éditable").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-UIA-BLOCK")
        }
        if (exc is OutOfMemoryError || listOf("out of memory", "oom", "mémoire insuffisante").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-LOC-OOM")
        }
        if (listOf("tux-loc-unavail", "moteur local indisponible").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-LOC-UNAVAIL")
        }
        if (low.contains("clé api") && low.contains("manquante")) {
            return ERROR_CATALOG.getValue("TUX-API-KEY-MISSING")
        }
        if (low.contains("réponse vide") || low.contains("empty response")) {
            return ERROR_CATALOG.getValue("TUX-API-EMPTY")
        }

        when (status) {
            401, 403 -> return ERROR_CATALOG.getValue("TUX-API-401")
            402 -> return ERROR_CATALOG.getValue("TUX-API-402")
            404 -> return ERROR_CATALOG.getValue("TUX-API-404")
            429 -> return ERROR_CATALOG.getValue("TUX-API-429")
            500, 502, 503, 529 -> return ERROR_CATALOG.getValue("TUX-API-503")
            504 -> return ERROR_CATALOG.getValue("TUX-API-TIMEOUT")
        }

        if (listOf("credit balance", "insufficient_quota", "billing", "payment required", "402").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-API-402")
        }
        if (listOf(
                "401", "403", "api_key_invalid", "api key not valid", "authentication_error",
                "invalid x-api-key", "invalid api key", "permission_error", "unauthenticated", "unauthorized",
            ).any { low.contains(it) }
        ) {
            return ERROR_CATALOG.getValue("TUX-API-401")
        }
        if (listOf("429", "resource_exhausted", "rate_limit", "rate limit", "quota").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-API-429")
        }
        if (excName.contains("sockettimeout") || excName.contains("interruptedio") ||
            listOf("504", "deadline_exceeded", "deadline", "timed out", "timeout").any { low.contains(it) }
        ) {
            return ERROR_CATALOG.getValue("TUX-API-TIMEOUT")
        }
        if (listOf("529", "503", "502", "overloaded", "unavailable").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-API-503")
        }
        if (listOf("404", "not found", "not_found").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-API-404")
        }
        if (listOf("hors-ligne", "offline", "network is unreachable", "tux-net-off").any { low.contains(it) }) {
            return ERROR_CATALOG.getValue("TUX-NET-OFF")
        }
        if (excName.contains("unknownhost") || excName.contains("connect") || excName.contains("ssl") ||
            listOf("unable to resolve host", "unknownhost", "connection refused", "unreachable", "dns", "ssl").any { low.contains(it) }
        ) {
            return ERROR_CATALOG.getValue("TUX-NET-DNS")
        }
        return ERROR_CATALOG.getValue("TUX-UNKNOWN")
    }

    private fun extractStatusCodeFromThrowable(exc: Throwable): Int {
        // Reflective read avoids circular package dependency with llm.LlmApiException
        return try {
            val getter = exc.javaClass.getMethod("getStatusCode")
            (getter.invoke(exc) as? Int) ?: 0
        } catch (_: Exception) {
            0
        }
    }

    fun formatCatalogError(
        exc: Throwable,
        provider: String = "",
        includeCode: Boolean = true,
        statusCodeHint: Int = 0,
    ): String {
        val desc = classifyException(exc, provider = provider, statusCodeHint = statusCodeHint)
        val prefix = if (includeCode) "[${desc.code}] " else ""
        val action = desc.actions.firstOrNull()?.let { " — $it" }.orEmpty()
        return "$prefix${desc.title} : ${desc.message}$action"
    }
}
