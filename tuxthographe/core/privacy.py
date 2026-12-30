"""Liste noire Confidentialité (hors-ligne strict) et détection d'URL locale."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional
from urllib.parse import urlparse

SUGGESTED_PRIVACY_BLACKLIST_APPS: list[str] = [
    "keepass",
    "keepassxc",
    "bitwarden",
    "1password",
    "enpass",
    "dashlane",
    "nordpass",
    "protonpass",
    "signal",
    "veracrypt",
    "kleopatra",
]

SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS: list[str] = [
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
]

# Vide par défaut (décision v0.5 Q1.3) : l'utilisateur remplit librement sa liste noire
# ou applique les suggestions ci-dessus en opt-in depuis Réglages.
DEFAULT_PRIVACY_BLACKLIST_APPS: list[str] = []
DEFAULT_PRIVACY_BLACKLIST_KEYWORDS: list[str] = []


@dataclass(frozen=True)
class PrivacyCheckResult:
    """Résultat d'évaluation de la liste noire Confidentialité."""

    blocked: bool = False
    reason: str = ""
    matched_rule: str = ""
    match_source: str = ""  # "app" | "keyword" | ""


def _norm_app_token(raw: str) -> str:
    clean = (raw or "").strip().lower()
    if clean.endswith(".exe"):
        clean = clean[:-4]
    return clean


def evaluate_privacy_blacklist(
    exe_name: str = "",
    window_title: str = "",
    url: str = "",
    wm_class: str = "",
    blacklist_apps: Optional[Iterable[str]] = None,
    blacklist_keywords: Optional[Iterable[str]] = None,
    enabled: bool = True,
) -> PrivacyCheckResult:
    """Vérifie si la fenêtre cible impose le mode hors-ligne strict (0 requête réseau)."""
    if not enabled:
        return PrivacyCheckResult()

    apps = DEFAULT_PRIVACY_BLACKLIST_APPS if blacklist_apps is None else blacklist_apps
    keywords = DEFAULT_PRIVACY_BLACKLIST_KEYWORDS if blacklist_keywords is None else blacklist_keywords

    exe_norm = _norm_app_token(exe_name)
    wm_norm = _norm_app_token(wm_class)

    for raw_app in apps:
        token = _norm_app_token(str(raw_app))
        if not token:
            continue
        app_pat = re.compile(rf"(?<!\w){re.escape(token)}(?!\w)")
        if (exe_norm and (exe_norm == token or app_pat.search(exe_norm))) or (
            wm_norm and (wm_norm == token or app_pat.search(wm_norm))
        ):
            return PrivacyCheckResult(
                blocked=True,
                reason=f"Application protégée ({token})",
                matched_rule=token,
                match_source="app",
            )

    haystack = f"{exe_name or ''} {wm_class or ''} {window_title or ''} {url or ''}".lower()
    for raw_kw in keywords:
        kw = str(raw_kw or "").strip().lower()
        if not kw:
            continue
        kw_pat = re.compile(rf"(?<!\w){re.escape(kw)}(?!\w)")
        if kw_pat.search(haystack):
            return PrivacyCheckResult(
                blocked=True,
                reason=f"Contexte sensible détecté ({kw})",
                matched_rule=kw,
                match_source="keyword",
            )

    return PrivacyCheckResult()


def is_local_openai_url(base_url: str) -> bool:
    """Retourne True uniquement pour une URL de boucle locale (localhost / 127.0.0.1 / ::1)."""
    raw = (base_url or "").strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").strip().lower()
    except Exception:
        return False
    return host in ("localhost", "127.0.0.1", "::1")
