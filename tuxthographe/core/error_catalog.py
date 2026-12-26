"""Catalogue stable d'erreurs Tuxthographe (codes TUX-*) en français simple sans jargon."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class ErrorDescriptor:
    """Description utilisateur et technique d'un code d'erreur Tuxthographe."""

    code: str
    title: str
    message: str
    actions: tuple[str, ...]
    category: str  # "api" | "network" | "privacy" | "os" | "local" | "unknown"
    retryable: bool = False


ERROR_CATALOG: dict[str, ErrorDescriptor] = {
    "TUX-API-401": ErrorDescriptor(
        code="TUX-API-401",
        title="Clé d'accès refusée",
        message="La clé du service d'IA est invalide, expirée ou n'a pas les droits nécessaires.",
        actions=(
            "Vérifiez ou remplacez la clé dans Moteur & Clés.",
            "Ajoutez une deuxième clé de secours si besoin.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-402": ErrorDescriptor(
        code="TUX-API-402",
        title="Crédits insuffisants",
        message="Le compte lié à cette clé n'a plus de crédits disponibles.",
        actions=(
            "Rechargez le compte du service ou utilisez une autre clé.",
            "Passez temporairement sur un autre service ou sur la correction hors-ligne.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-404": ErrorDescriptor(
        code="TUX-API-404",
        title="Modèle introuvable",
        message="Le modèle demandé n'existe plus ou n'est pas accessible avec cette clé.",
        actions=(
            "Rechargez la liste des modèles disponibles.",
            "Choisissez un modèle recommandé.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-429": ErrorDescriptor(
        code="TUX-API-429",
        title="Limite atteinte",
        message="Trop de requêtes ont été envoyées ou le quota de la clé est épuisé.",
        actions=(
            "Patientez quelques instants ou ajoutez une clé de secours.",
            "Activez la bascule automatique vers un autre service.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-API-503": ErrorDescriptor(
        code="TUX-API-503",
        title="Service temporairement surchargé",
        message="Le serveur d'IA est momentanément saturé et ne peut pas répondre.",
        actions=(
            "Réessayez dans quelques secondes.",
            "Tuxthographe bascule automatiquement si un modèle de secours est disponible.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-API-TIMEOUT": ErrorDescriptor(
        code="TUX-API-TIMEOUT",
        title="Réponse trop lente",
        message="Le service d'IA a mis trop de temps à commencer ou finir sa réponse.",
        actions=(
            "Réessayez ou choisissez un modèle plus rapide.",
            "Vérifiez la qualité de votre connexion internet.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-API-KEY-MISSING": ErrorDescriptor(
        code="TUX-API-KEY-MISSING",
        title="Aucune clé configurée",
        message="Aucune clé d'accès n'est renseignée pour le service d'IA choisi.",
        actions=(
            "Ajoutez une clé dans Moteur & Clés.",
            "Ou activez la correction hors-ligne.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-EMPTY": ErrorDescriptor(
        code="TUX-API-EMPTY",
        title="Réponse vide",
        message="Le service d'IA n'a renvoyé aucun texte exploitable.",
        actions=(
            "Réessayez une nouvelle fois.",
            "Si le problème persiste, changez de modèle.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-NET-OFF": ErrorDescriptor(
        code="TUX-NET-OFF",
        title="Pas de connexion internet",
        message="Votre appareil semble hors-ligne et aucun moteur local n'est prêt.",
        actions=(
            "Vérifiez votre connexion Wi-Fi ou câble.",
            "Installez un moteur hors-ligne pour corriger sans internet.",
        ),
        category="network",
        retryable=True,
    ),
    "TUX-NET-DNS": ErrorDescriptor(
        code="TUX-NET-DNS",
        title="Serveur inaccessible",
        message="Impossible de joindre l'adresse du service d'IA.",
        actions=(
            "Vérifiez votre connexion internet, VPN ou pare-feu.",
            "Vérifiez l'URL personnalisée si vous utilisez un serveur externe.",
        ),
        category="network",
        retryable=True,
    ),
    "TUX-PRIV-BLOCK": ErrorDescriptor(
        code="TUX-PRIV-BLOCK",
        title="Protégé — hors-ligne uniquement",
        message="Cette application ou ce site est dans la liste de confidentialité : rien n'a été envoyé sur internet.",
        actions=(
            "Installez la correction hors-ligne (15 Mo) pour corriger ici en toute confidentialité.",
            "Ou ajustez la liste de confidentialité dans Réglages.",
        ),
        category="privacy",
        retryable=False,
    ),
    "TUX-OS-ADMIN": ErrorDescriptor(
        code="TUX-OS-ADMIN",
        title="Fenêtre protégée (Administrateur)",
        message="Le système bloque le copier-coller automatique dans cette fenêtre lancée en mode Administrateur.",
        actions=(
            "Copiez/collez manuellement depuis le presse-papier ou la Zone d'essai.",
            "Ou relancez Tuxthographe avec les mêmes droits que l'application cible.",
        ),
        category="os",
        retryable=False,
    ),
    "TUX-UIA-BLOCK": ErrorDescriptor(
        code="TUX-UIA-BLOCK",
        title="Zone de texte non détectée",
        message="Par sécurité, Tuxthographe ne sélectionne pas tout automatiquement dans cette fenêtre.",
        actions=(
            "Surlignez directement la phrase à corriger puis relancez le raccourci.",
        ),
        category="os",
        retryable=False,
    ),
    "TUX-LOC-OOM": ErrorDescriptor(
        code="TUX-LOC-OOM",
        title="Mémoire insuffisante pour l'IA locale",
        message="Le moteur local n'a pas assez de mémoire vive disponible pour traiter ce texte.",
        actions=(
            "Fermez quelques applications lourdes puis réessayez.",
            "Ou choisissez un modèle local plus léger / la correction classique.",
        ),
        category="local",
        retryable=True,
    ),
    "TUX-LOC-UNAVAIL": ErrorDescriptor(
        code="TUX-LOC-UNAVAIL",
        title="Moteur local indisponible",
        message="Aucun moteur hors-ligne n'est actuellement installé ou démarré.",
        actions=(
            "Installez un moteur hors-ligne depuis Moteur & Clés.",
            "Ou basculez vers le mode Automatique / En ligne.",
        ),
        category="local",
        retryable=False,
    ),
    "TUX-UNKNOWN": ErrorDescriptor(
        code="TUX-UNKNOWN",
        title="Erreur inattendue",
        message="Une erreur imprévue s'est produite pendant la correction.",
        actions=(
            "Réessayez dans un instant.",
            "Utilisez « Signaler un bug » si cela se reproduit.",
        ),
        category="unknown",
        retryable=False,
    ),
}


class TuxCatalogError(RuntimeError):
    """Erreur structurée rattachée au catalogue TUX-*."""

    def __init__(
        self,
        code: str,
        detail: str = "",
        *,
        provider: str = "",
        status_code: int = 0,
        attempts: Optional[list[dict[str, Any]]] = None,
    ) -> None:
        self.descriptor = get_error_descriptor(code)
        self.code = self.descriptor.code
        self.provider = provider
        self.status_code = int(status_code or 0)
        self.detail = (detail or "").strip()
        self.attempts: list[dict[str, Any]] = list(attempts or [])
        msg = self.detail or f"{self.descriptor.title} : {self.descriptor.message}"
        super().__init__(f"[{self.code}] {msg}")


def get_error_descriptor(code: str) -> ErrorDescriptor:
    """Retourne le descripteur correspondant à un code TUX-*, ou TUX-UNKNOWN."""
    return ERROR_CATALOG.get((code or "").strip().upper(), ERROR_CATALOG["TUX-UNKNOWN"])


def classify_exception(exc: Exception, provider: str = "") -> ErrorDescriptor:
    """Classe une exception arbitraire vers un ErrorDescriptor stable TUX-*."""
    if isinstance(exc, TuxCatalogError):
        return exc.descriptor

    exc_name = type(exc).__name__.lower()
    status = int(getattr(exc, "status_code", 0) or 0)
    raw = str(exc or "").strip()
    low = raw.lower()

    if "ttft" in exc_name or "ttft" in low:
        return ERROR_CATALOG["TUX-API-TIMEOUT"]

    if any(tok in low for tok in ("privacy_blacklist", "tux-priv-block", "liste de confidentialité")):
        return ERROR_CATALOG["TUX-PRIV-BLOCK"]
    if any(tok in low for tok in ("tux-os-admin", "uipi", "mode administrateur")):
        return ERROR_CATALOG["TUX-OS-ADMIN"]
    if any(tok in low for tok in ("tux-uia-block", "zone non éditable")):
        return ERROR_CATALOG["TUX-UIA-BLOCK"]
    if any(tok in low for tok in ("out of memory", "oom", "mémoire insuffisante", "memoryerror")):
        return ERROR_CATALOG["TUX-LOC-OOM"]
    if any(tok in low for tok in ("tux-loc-unavail", "moteur local indisponible")):
        return ERROR_CATALOG["TUX-LOC-UNAVAIL"]

    if "clé api" in low and "manquante" in low:
        return ERROR_CATALOG["TUX-API-KEY-MISSING"]
    if "réponse vide" in low or "empty response" in low:
        return ERROR_CATALOG["TUX-API-EMPTY"]

    if status == 401 or status == 403:
        return ERROR_CATALOG["TUX-API-401"]
    if status == 402:
        return ERROR_CATALOG["TUX-API-402"]
    if status == 404:
        return ERROR_CATALOG["TUX-API-404"]
    if status == 429:
        return ERROR_CATALOG["TUX-API-429"]
    if status in (500, 502, 503, 529):
        return ERROR_CATALOG["TUX-API-503"]
    if status == 504:
        return ERROR_CATALOG["TUX-API-TIMEOUT"]

    if any(tok in low for tok in ("credit balance", "insufficient_quota", "billing", "payment required", "402")):
        return ERROR_CATALOG["TUX-API-402"]
    if any(
        tok in low
        for tok in (
            "401",
            "403",
            "api_key_invalid",
            "api key not valid",
            "authentication_error",
            "invalid x-api-key",
            "invalid api key",
            "permission_error",
            "unauthenticated",
            "unauthorized",
        )
    ):
        return ERROR_CATALOG["TUX-API-401"]
    if any(tok in low for tok in ("429", "resource_exhausted", "rate_limit", "rate limit", "quota")):
        return ERROR_CATALOG["TUX-API-429"]
    if any(tok in low for tok in ("504", "deadline_exceeded", "deadline", "timed out", "timeout")):
        return ERROR_CATALOG["TUX-API-TIMEOUT"]
    if any(tok in low for tok in ("529", "503", "502", "overloaded", "unavailable")):
        return ERROR_CATALOG["TUX-API-503"]
    if any(tok in low for tok in ("404", "not found", "not_found")):
        return ERROR_CATALOG["TUX-API-404"]
    if any(tok in low for tok in ("hors-ligne", "offline", "network is unreachable", "tux-net-off")):
        return ERROR_CATALOG["TUX-NET-OFF"]
    if any(
        tok in low
        for tok in (
            "getaddrinfo",
            "name resolution",
            "dns",
            "connection refused",
            "connectionerror",
            "connecterror",
            "connection error",
            "unreachable",
            "ssl",
            "transportnetworkerror",
        )
    ) or "network" in exc_name or "connect" in exc_name:
        return ERROR_CATALOG["TUX-NET-DNS"]

    return ERROR_CATALOG["TUX-UNKNOWN"]


def format_catalog_error(exc: Exception, provider: str = "", include_code: bool = True) -> str:
    """Formate une exception en message français simple avec action recommandée."""
    desc = classify_exception(exc, provider=provider)
    prefix = f"[{desc.code}] " if include_code else ""
    action = f" — {desc.actions[0]}" if desc.actions else ""
    return f"{prefix}{desc.title} : {desc.message}{action}"
