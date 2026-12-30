"""Catalogue stable d'erreurs Tuxthographe (codes TUX-*) en français simple sans jargon."""

from __future__ import annotations

import re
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
            "Vérifie ou remplace la clé dans Moteur & Clés.",
            "Ajoute une deuxième clé de secours si besoin.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-402": ErrorDescriptor(
        code="TUX-API-402",
        title="Crédits insuffisants",
        message="Le compte lié à cette clé n'a plus de crédits disponibles.",
        actions=(
            "Recharge le compte du service ou utilise une autre clé.",
            "Passe temporairement sur un autre service ou sur la correction hors-ligne.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-404": ErrorDescriptor(
        code="TUX-API-404",
        title="Modèle introuvable",
        message="Le modèle demandé n'existe plus ou n'est pas accessible avec cette clé.",
        actions=(
            "Recharge la liste des modèles disponibles.",
            "Choisis un modèle recommandé.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-429": ErrorDescriptor(
        code="TUX-API-429",
        title="Limite atteinte",
        message="Trop de requêtes ont été envoyées ou le quota de la clé est épuisé.",
        actions=(
            "Patiente quelques instants ou ajoute une clé de secours.",
            "Active la bascule automatique vers un autre service.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-API-503": ErrorDescriptor(
        code="TUX-API-503",
        title="Service temporairement surchargé",
        message="Le serveur d'IA est momentanément saturé et ne peut pas répondre.",
        actions=(
            "Réessaye dans quelques secondes.",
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
            "Réessaye ou choisis un modèle plus rapide.",
            "Vérifie la qualité de ta connexion internet.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-API-KEY-MISSING": ErrorDescriptor(
        code="TUX-API-KEY-MISSING",
        title="Aucune clé configurée",
        message="Aucune clé d'accès n'est renseignée pour le service d'IA choisi.",
        actions=(
            "Ajoute une clé dans Moteur & Clés.",
            "Ou active la correction hors-ligne.",
        ),
        category="api",
        retryable=False,
    ),
    "TUX-API-EMPTY": ErrorDescriptor(
        code="TUX-API-EMPTY",
        title="Réponse vide",
        message="Le service d'IA n'a renvoyé aucun texte exploitable.",
        actions=(
            "Réessaye une nouvelle fois.",
            "Si le problème persiste, change de modèle.",
        ),
        category="api",
        retryable=True,
    ),
    "TUX-NET-OFF": ErrorDescriptor(
        code="TUX-NET-OFF",
        title="Pas de connexion internet",
        message="Ton appareil semble hors-ligne et aucun moteur local n'est prêt.",
        actions=(
            "Vérifie ta connexion Wi-Fi ou câble.",
            "Installe un moteur hors-ligne pour corriger sans internet.",
        ),
        category="network",
        retryable=True,
    ),
    "TUX-NET-DNS": ErrorDescriptor(
        code="TUX-NET-DNS",
        title="Serveur inaccessible",
        message="Impossible de joindre l'adresse du service d'IA.",
        actions=(
            "Vérifie ta connexion internet, VPN ou pare-feu.",
            "Vérifie l'adresse personnalisée si tu utilises un serveur externe.",
        ),
        category="network",
        retryable=True,
    ),
    "TUX-PRIV-BLOCK": ErrorDescriptor(
        code="TUX-PRIV-BLOCK",
        title="Protégé — hors-ligne uniquement",
        message="Cette application ou ce site est dans la liste de confidentialité : rien n'a été envoyé sur internet.",
        actions=(
            "Installe la correction hors-ligne (15 Mo) pour corriger ici en toute confidentialité.",
            "Ou ajuste la liste de confidentialité dans Réglages.",
        ),
        category="privacy",
        retryable=False,
    ),
    "TUX-OS-ADMIN": ErrorDescriptor(
        code="TUX-OS-ADMIN",
        title="Fenêtre protégée (Administrateur)",
        message="Le système bloque le copier-coller automatique dans cette fenêtre lancée en mode Administrateur.",
        actions=(
            "Copie/colle manuellement depuis le presse-papier ou la Zone d'essai.",
            "Ou relance Tuxthographe avec les mêmes droits que l'application cible.",
        ),
        category="os",
        retryable=False,
    ),
    "TUX-UIA-BLOCK": ErrorDescriptor(
        code="TUX-UIA-BLOCK",
        title="Zone de texte non détectée",
        message="Par sécurité, Tuxthographe ne sélectionne pas tout automatiquement dans cette fenêtre.",
        actions=(
            "Surligne directement la phrase à corriger puis relance le raccourci.",
        ),
        category="os",
        retryable=False,
    ),
    "TUX-LOC-OOM": ErrorDescriptor(
        code="TUX-LOC-OOM",
        title="Mémoire insuffisante pour l'IA locale",
        message="Le moteur local n'a pas assez de mémoire vive disponible pour traiter ce texte.",
        actions=(
            "Ferme quelques applications lourdes puis réessaye.",
            "Ou choisis un modèle local plus léger / la correction classique.",
        ),
        category="local",
        retryable=True,
    ),
    "TUX-LOC-UNAVAIL": ErrorDescriptor(
        code="TUX-LOC-UNAVAIL",
        title="Moteur local indisponible",
        message="Aucun moteur hors-ligne n'est actuellement installé ou démarré.",
        actions=(
            "Installe un moteur hors-ligne depuis Moteur & Clés.",
            "Ou bascule vers le mode Automatique / En ligne.",
        ),
        category="local",
        retryable=False,
    ),
    "TUX-UNKNOWN": ErrorDescriptor(
        code="TUX-UNKNOWN",
        title="Erreur inattendue",
        message="Une erreur imprévue s'est produite pendant la correction.",
        actions=(
            "Réessaye dans un instant.",
            "Utilise « Signaler un bug » si cela se reproduit.",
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

    if any(tok in low for tok in ("credit balance", "insufficient_quota", "billing", "payment required")) or re.search(r"\b402\b", low):
        return ERROR_CATALOG["TUX-API-402"]
    if any(
        tok in low
        for tok in (
            "api_key_invalid",
            "api key not valid",
            "authentication_error",
            "invalid x-api-key",
            "invalid api key",
            "permission_error",
            "unauthenticated",
            "unauthorized",
        )
    ) or re.search(r"\b(?:401|403)\b", low):
        return ERROR_CATALOG["TUX-API-401"]
    if any(tok in low for tok in ("resource_exhausted", "rate_limit", "rate limit", "quota")) or re.search(r"\b429\b", low):
        return ERROR_CATALOG["TUX-API-429"]
    if any(tok in low for tok in ("deadline_exceeded", "deadline", "timed out", "timeout")) or re.search(r"\b504\b", low):
        return ERROR_CATALOG["TUX-API-TIMEOUT"]
    if any(tok in low for tok in ("overloaded", "unavailable")) or re.search(r"\b(?:529|503|502)\b", low):
        return ERROR_CATALOG["TUX-API-503"]
    if any(tok in low for tok in ("not found", "not_found")) or re.search(r"\b404\b", low):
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
