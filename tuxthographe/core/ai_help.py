"""Générateur de prompt d'aide contextuel « Ceinture + Bretelles » pour « Aide (mon IA) »."""

from __future__ import annotations

import platform as py_platform
import sys
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from tuxthographe import __version__
from tuxthographe.config import AppConfig
from tuxthographe.core.bug_reporter import sanitize_crash_text
from tuxthographe.core.error_catalog import ERROR_CATALOG, get_error_descriptor

AI_DOC_RAW_URL = "https://raw.githubusercontent.com/AlaarYo/Tuxthographe/main/docs/AIDE_IA.md"
AI_HELP_DESKTOP_MODE = "copy_only"
AI_HELP_ANDROID_MODE = "share_sheet"

_PROVIDER_LABELS = {
    "gemini": "Google Gemini",
    "claude": "Anthropic Claude",
    "openai_compatible": "Service compatible OpenAI",
}

_POLICY_LABELS = {
    "auto": "Automatique",
    "private_strict": "Hors-ligne strict",
    "local_first": "Local prioritaire",
    "cloud_first": "En ligne prioritaire",
}

_TIER_LABELS = {
    "classique": "Palier 0 (Classique sans IA)",
    "equilibre": "Palier 1 (IA locale équilibrée)",
    "puissant": "Palier 2 (IA locale puissante)",
}


@dataclass(frozen=True)
class AIHelpContext:
    """Micro-diagnostic strictement sanitisé destiné à l'assistant IA de l'utilisateur.

    Ne contient jamais de texte rédigé, de clé API, de nom d'utilisateur, de chemin disque,
    de dictionnaire personnel, de titre de fenêtre, d'URL ni de liste noire.
    """

    app_version: str
    os_label: str
    ram_summary: str
    gpu_summary: str
    recommended_tier: str
    active_provider: str
    routing_policy: str
    offline_engines: tuple[str, ...]
    online_status: str
    current_screen: str
    last_error_code: str = ""
    last_error_title: str = ""


@dataclass(frozen=True)
class AICopyAction:
    """Action Desktop : copie le prompt seul dans le presse-papier (aucun lien vers un site d'IA)."""

    clipboard_text: str
    user_instruction_fr: str


def _detect_os_label() -> str:
    if sys.platform == "win32":
        rel = py_platform.release() or ""
        return f"Windows {rel}".strip()
    if sys.platform.startswith("linux"):
        return "Linux"
    return py_platform.system() or sys.platform


def build_ai_help_context(
    config: Optional[AppConfig],
    *,
    current_screen: str = "Accueil",
    last_error_code: str = "",
    hardware_snapshot: Optional[dict[str, Any]] = None,
    network_snapshot: Optional[dict[str, Any]] = None,
    local_ai_snapshot: Optional[dict[str, Any]] = None,
) -> AIHelpContext:
    """Construit un contexte d'aide minimal et respectueux de la vie privée."""
    hw = hardware_snapshot or {}
    net = network_snapshot or {}
    loc = local_ai_snapshot or {}

    ram_gb = hw.get("ram_total_gb")
    if not (isinstance(ram_gb, (int, float)) and ram_gb > 0):
        ram_mb = hw.get("ram_total_mb")
        if isinstance(ram_mb, (int, float)) and ram_mb > 0:
            ram_gb = float(ram_mb) / 1024.0
    ram_summary = f"{ram_gb:.0f} Go RAM".replace(".", ",") if isinstance(ram_gb, (int, float)) and ram_gb > 0 else "non détectée"

    primary_gpu = hw.get("primary_gpu") if isinstance(hw.get("primary_gpu"), dict) else None
    gpus_list = hw.get("gpus") if isinstance(hw.get("gpus"), list) else []
    gpu_vram = hw.get("gpu_vram_gb")
    if not (isinstance(gpu_vram, (int, float)) and gpu_vram > 0) and primary_gpu is not None:
        vram_mb = primary_gpu.get("vram_mb")
        if isinstance(vram_mb, (int, float)) and vram_mb > 0:
            gpu_vram = float(vram_mb) / 1024.0

    if "has_gpu" in hw:
        has_gpu = bool(hw.get("has_gpu"))
    elif primary_gpu is not None:
        has_gpu = (
            str(primary_gpu.get("backend") or "").lower() != "cpu"
            or (isinstance(primary_gpu.get("vram_mb"), (int, float)) and primary_gpu["vram_mb"] > 0)
        )
    else:
        has_gpu = bool(gpus_list)

    gpu_name = "accélération graphique" if has_gpu else "processeur seul"
    if isinstance(gpu_vram, (int, float)) and gpu_vram > 0:
        gpu_summary = f"{gpu_name} ({gpu_vram:.1f} Go)".replace(".", ",")
    else:
        gpu_summary = gpu_name

    rec_tier_raw = str(hw.get("recommended_tier") or "")
    rec_tier = _TIER_LABELS.get(rec_tier_raw, "non évalué")

    prov_id = str(getattr(config, "active_provider", "gemini") or "gemini") if config else "gemini"
    pol_id = str(getattr(config, "routing_policy", "auto") or "auto") if config else "auto"

    offline_list: list[str] = []
    if loc.get("grammalecte_installed"):
        offline_list.append("Grammalecte (sans IA)")
    installed_llms = [
        m for m in (loc.get("installed_models") or [])
        if str(m).strip().lower() not in ("", "grammalecte") and not str(m).strip().lower().startswith("grammalecte-")
    ]
    if loc.get("local_llm_installed") or loc.get("active_local_model") or installed_llms:
        offline_list.append("IA locale installée")

    if net.get("online") is False:
        online_status = "hors-ligne"
    elif net.get("metered") is True:
        online_status = "en ligne (connexion limitée / 4G)"
    elif net.get("online") is True:
        online_status = "en ligne"
    else:
        online_status = "non vérifié"

    err_code = (last_error_code or "").strip().upper()
    err_title = ""
    if err_code in ERROR_CATALOG:
        err_title = ERROR_CATALOG[err_code].title
    elif err_code and not err_code.startswith("TUX-"):
        err_code = ""

    return AIHelpContext(
        app_version=__version__,
        os_label=_detect_os_label(),
        ram_summary=ram_summary,
        gpu_summary=gpu_summary,
        recommended_tier=rec_tier,
        active_provider=_PROVIDER_LABELS.get(prov_id, prov_id),
        routing_policy=_POLICY_LABELS.get(pol_id, pol_id),
        offline_engines=tuple(offline_list),
        online_status=online_status,
        current_screen=(current_screen or "Accueil").strip()[:48],
        last_error_code=err_code,
        last_error_title=err_title,
    )


def build_ai_help_prompt(
    ctx: AIHelpContext,
    *,
    user_question: str = "",
    extra_secrets: Iterable[str] = (),
) -> str:
    """Assemble un prompt clair (« Ceinture + Bretelles ») prêt à coller dans n'importe quelle IA."""
    secrets_tuple = tuple(str(s) for s in extra_secrets if s and len(str(s).strip()) >= 8)
    offline_label = ", ".join(ctx.offline_engines) if ctx.offline_engines else "aucun moteur hors-ligne installé"

    lines: list[str] = [
        "Aide-moi avec l'application Tuxthographe (correcteur de texte en français).",
        "Parle-moi en français simple, étape par étape, sans jargon technique. Ne me demande jamais de coller ma clé API.",
        "",
        f"Guide officiel (si tu peux le lire) : {AI_DOC_RAW_URL}",
        "",
        "Contexte technique minimal (sans donnée personnelle) :",
        f"- Version : {ctx.app_version}",
        f"- Système : {ctx.os_label}",
        f"- Mémoire / matériel : {ctx.ram_summary}, {ctx.gpu_summary} — {ctx.recommended_tier}",
        f"- Service choisi : {ctx.active_provider} (mode : {ctx.routing_policy})",
        f"- Hors-ligne : {offline_label}",
        f"- Connexion : {ctx.online_status}",
        f"- Écran actuel : {ctx.current_screen}",
    ]

    if ctx.last_error_code:
        desc = get_error_descriptor(ctx.last_error_code)
        lines += [
            f"- Dernière erreur affichée : {desc.code} — {desc.title}",
            f"  Explication officielle : {desc.message}",
        ]
        if desc.actions:
            lines.append(f"  Piste conseillée : {desc.actions[0]}")

    clean_q = sanitize_crash_text((user_question or "").strip(), secrets_tuple)[:600]
    if clean_q:
        lines += ["", f"Ma question : {clean_q}"]
    else:
        lines += ["", "Explique-moi simplement quoi faire pour résoudre mon problème ou mieux utiliser cet écran."]

    return sanitize_crash_text("\n".join(lines), secrets_tuple)


def build_desktop_ai_help_action(prompt: str) -> AICopyAction:
    """Prépare la copie directe du prompt d'aide sur PC (sans ouvrir de site d'IA externe)."""
    return AICopyAction(
        clipboard_text=prompt,
        user_instruction_fr=(
            "Le message d'aide est copié ! Ouvre l'IA de ton choix, fais Coller (Ctrl+V) puis Envoyer."
        ),
    )
