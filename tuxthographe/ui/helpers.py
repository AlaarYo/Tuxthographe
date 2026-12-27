"""Utilitaires partagés pour l'interface CustomTkinter de Tuxthographe v0.5."""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import customtkinter as ctk

from tuxthographe.config import (
    ON_WINDOW_LEFT_MODES,
    POWER_LEVELS,
    PROVIDER_CHOICES,
    ZERO_SELECTION_MODES,
    AppConfig,
)
from tuxthographe.llm_common import get_provider_label, normalize_provider_id
from tuxthographe.theme import (
    DARK_PALETTE,
    THEME_MODES,
    TOAST_DURATION_CHOICES,
    UI_SCALE_CHOICES,
    ThemePalette,
)

UI_FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO_FONT = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

_PROVIDER_ID_TO_LABEL = dict(PROVIDER_CHOICES)
_PROVIDER_LABEL_TO_ID = {label: pid for pid, label in PROVIDER_CHOICES}
_POWER_ID_TO_LABEL = dict(POWER_LEVELS)
_POWER_LABEL_TO_ID = {label: pid for pid, label in POWER_LEVELS}
_ZERO_ID_TO_LABEL = dict(ZERO_SELECTION_MODES)
_ZERO_LABEL_TO_ID = {label: zid for zid, label in ZERO_SELECTION_MODES}
_LEFT_ID_TO_LABEL = dict(ON_WINDOW_LEFT_MODES)
_LEFT_LABEL_TO_ID = {label: lid for lid, label in ON_WINDOW_LEFT_MODES}
_THEME_ID_TO_LABEL = dict(THEME_MODES)
_THEME_LABEL_TO_ID = {label: tid for tid, label in THEME_MODES}
_SCALE_VAL_TO_LABEL = {v: lbl for v, lbl in UI_SCALE_CHOICES}
_SCALE_LABEL_TO_VAL = {lbl: v for v, lbl in UI_SCALE_CHOICES}
_DURATION_VAL_TO_LABEL = {v: lbl for v, lbl in TOAST_DURATION_CHOICES}
_DURATION_LABEL_TO_VAL = {lbl: v for v, lbl in TOAST_DURATION_CHOICES}

_TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)
_DICT_SPLIT_RE = re.compile(r"[\r\n,;]+")

_TK_KEYSYM_MAP = {
    "space": "Space",
    "tab": "Tab",
    "return": "Enter",
    "backspace": "Backspace",
    "escape": "Esc",
    "insert": "Insert",
    "delete": "Delete",
    "home": "Home",
    "end": "End",
    "prior": "PageUp",
    "next": "PageDown",
    "left": "Left",
    "right": "Right",
    "up": "Up",
    "down": "Down",
    "pause": "Pause",
}

_FR_KEY_MAP = {
    "ctrl": "Ctrl",
    "control": "Ctrl",
    "shift": "Maj",
    "alt": "Alt",
    "super": "Win" if sys.platform == "win32" else "Super",
    "win": "Win",
    "meta": "Super",
    "space": "Espace",
    "enter": "Entrée",
    "return": "Entrée",
    "esc": "Échap",
    "escape": "Échap",
    "backspace": "Retour",
    "delete": "Suppr",
    "insert": "Inser",
    "tab": "Tab",
    "home": "Début",
    "end": "Fin",
    "pageup": "Pg.Préc",
    "pagedown": "Pg.Suiv",
    "left": "←",
    "right": "→",
    "up": "↑",
    "down": "↓",
}


def safe_open_path(path: Path) -> bool:
    """Ouvre un fichier ou un dossier avec l'application par défaut sans lever d'exception."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))
        else:
            subprocess.Popen(
                ["xdg-open", str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return True
    except Exception:
        return False


def parse_dictionary_text(raw_text: str) -> list[str]:
    """Découpe un dictionnaire personnel sur les retours ligne, virgules et points-virgules."""
    seen: set[str] = set()
    words: list[str] = []
    for part in _DICT_SPLIT_RE.split(raw_text or ""):
        word = part.strip()
        if not word:
            continue
        low = word.lower()
        if low not in seen:
            seen.add(low)
            words.append(word)
    return words


def render_diff_into_textbox(
    tk_text: tk.Text,
    original: str,
    corrected: str,
    palette: Optional[ThemePalette] = None,
    accessible_markers: bool = False,
) -> None:
    """Affiche un diff mot-à-mot adapté au thème (et optionnellement marqué [-/-] [+/+])."""
    p = palette or DARK_PALETTE
    tk_text.configure(state="normal")
    tk_text.delete("1.0", "end")

    tk_text.tag_configure("del", background=p.diff_del_bg, foreground=p.diff_del_fg, overstrike=1)
    tk_text.tag_configure("ins", background=p.diff_ins_bg, foreground=p.diff_ins_fg)
    tk_text.tag_configure("eq", foreground=p.diff_eq_fg)

    if original == corrected:
        tk_text.insert("end", corrected, "eq")
        tk_text.configure(state="disabled")
        return

    def _emit_del(chunk: str) -> None:
        if accessible_markers and chunk.strip():
            tk_text.insert("end", f"[-{chunk}-]", "del")
        else:
            tk_text.insert("end", chunk, "del")

    def _emit_ins(chunk: str) -> None:
        if accessible_markers and chunk.strip():
            tk_text.insert("end", f"[+{chunk}+]", "ins")
        else:
            tk_text.insert("end", chunk, "ins")

    old_tokens = _TOKEN_RE.findall(original)
    new_tokens = _TOKEN_RE.findall(corrected)
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens)

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            tk_text.insert("end", "".join(old_tokens[i1:i2]), "eq")
        elif tag == "delete":
            _emit_del("".join(old_tokens[i1:i2]))
        elif tag == "insert":
            _emit_ins("".join(new_tokens[j1:j2]))
        elif tag == "replace":
            _emit_del("".join(old_tokens[i1:i2]))
            _emit_ins("".join(new_tokens[j1:j2]))

    tk_text.configure(state="disabled")


def _closest_choice_label(value: float, choices: list[tuple[float, str]]) -> str:
    best = min(choices, key=lambda item: abs(item[0] - float(value)))
    return best[1]


def detect_provider_from_key(raw_key: str) -> Optional[tuple[str, str]]:
    """Détecte automatiquement le fournisseur probable d'une clé API collée."""
    key = (raw_key or "").strip()
    if len(key) < 8:
        return None
    if key.startswith("AIza") or key.startswith("AQ."):
        return ("gemini", "Google Gemini détecté")
    if key.startswith("sk-ant-"):
        return ("claude", "Anthropic Claude détecté")
    if key.startswith("gsk_"):
        return ("openai_compatible", "Groq (compatible OpenAI) détecté")
    if key.startswith("sk-or-"):
        return ("openai_compatible", "OpenRouter (compatible OpenAI) détecté")
    if key.startswith("sk-"):
        return ("openai_compatible", "OpenAI / compatible détecté")
    return None


def mask_api_key(key: str) -> str:
    """Masque une clé API pour l'affichage sans jamais exposer le secret complet."""
    clean = (key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 10:
        return "•" * len(clean)
    return f"{clean[:4]}…{clean[-4:]}"


def format_hotkey_fr(hotkey: str) -> list[str]:
    """Convertit un raccourci technique (`Ctrl+Shift+Space`) en libellés de touches FR."""
    raw = (hotkey or "").strip()
    if not raw:
        return []
    parts: list[str] = []
    for token in raw.split("+"):
        t = token.strip()
        if not t:
            continue
        mapped = _FR_KEY_MAP.get(t.lower())
        parts.append(mapped if mapped is not None else t.upper() if len(t) == 1 else t)
    return parts


def build_keycap_row(
    parent: tk.Misc,
    hotkey: str,
    palette: ThemePalette,
    *,
    font_size: int = 12,
    bg_color: str = "transparent",
) -> ctk.CTkFrame:
    """Construit une ligne de touches visuelles encadrées (`Ctrl` + `Maj` + `Espace`)."""
    row = ctk.CTkFrame(parent, fg_color=bg_color)
    keys = format_hotkey_fr(hotkey)
    for idx, key_label in enumerate(keys):
        if idx > 0:
            ctk.CTkLabel(
                row,
                text="+",
                font=(UI_FONT, font_size, "bold"),
                text_color=palette.text_muted,
            ).pack(side="left", padx=4)
        cap = ctk.CTkFrame(
            row,
            fg_color=palette.surface_alt,
            border_width=max(1, palette.border_width),
            border_color=palette.border_strong,
            corner_radius=6,
        )
        cap.pack(side="left")
        ctk.CTkLabel(
            cap,
            text=key_label,
            font=(UI_FONT, font_size, "bold"),
            text_color=palette.text_primary,
        ).pack(padx=9, pady=4)
    return row


def apply_focus_ring(widget: tk.Misc, palette: ThemePalette) -> None:
    """Ajoute un anneau visuel de focus clavier accessible (Tab / Shift+Tab)."""
    orig_border = None
    orig_width = None
    try:
        orig_border = widget.cget("border_color")
        orig_width = widget.cget("border_width")
    except Exception:
        return

    def _on_focus_in(_event: object) -> None:
        try:
            widget.configure(border_color=palette.focus_ring, border_width=max(2, palette.border_width))
        except Exception:
            pass

    def _on_focus_out(_event: object) -> None:
        try:
            if orig_border is not None and orig_width is not None:
                widget.configure(border_color=orig_border, border_width=orig_width)
        except Exception:
            pass

    try:
        widget.bind("<FocusIn>", _on_focus_in, add="+")
        widget.bind("<FocusOut>", _on_focus_out, add="+")
    except Exception:
        pass


@dataclass(frozen=True)
class EngineBadgeInfo:
    """Représentation accessible (couleur + symbole + texte) du moteur actif."""

    kind: str  # "cloud" | "local" | "classic" | "offline"
    symbol: str
    label: str
    detail: str
    tooltip: str


def _short_model_label(model_id: str) -> str:
    raw = (model_id or "").strip()
    if not raw:
        return "IA locale"
    low = raw.lower()
    if "qwen3-1.7b" in low:
        return "Qwen3 1.7B"
    if "qwen3-4b" in low:
        return "Qwen3 4B"
    if "qwen3-8b" in low:
        return "Qwen3 8B"
    if "smollm3" in low:
        return "SmolLM3 3B"
    if "ministral" in low:
        return "Ministral 3B"
    if "gemma3" in low:
        return "Gemma 3 4B"
    return raw.split("-q4", 1)[0][:18]


def badge_colors_for_kind(kind: str, palette: ThemePalette) -> tuple[str, str]:
    """Retourne `(bg, fg)` conformes WCAG pour un type de badge moteur."""
    if kind == "cloud":
        return (palette.badge_cloud_bg, palette.badge_cloud_fg)
    if kind == "local":
        return (palette.badge_local_bg, palette.badge_local_fg)
    if kind == "classic":
        return (palette.badge_classic_bg, palette.badge_classic_fg)
    return (palette.badge_offline_bg, palette.badge_offline_fg)


def compute_engine_badge(
    config: AppConfig,
    controller: object = None,
    is_paused: bool = False,
) -> EngineBadgeInfo:
    """Calcule le badge moteur permanent (double encodage couleur + symbole pour daltonisme)."""
    if is_paused:
        return EngineBadgeInfo(
            kind="offline",
            symbol="⏸",
            label="En pause",
            detail="Les raccourcis sont temporairement suspendus.",
            tooltip="En pause",
        )

    local_ai = getattr(controller, "local_ai", None) if controller is not None else None
    local_llm_avail = False
    local_model_id = ""
    grammalecte_avail = False
    if local_ai is not None:
        try:
            local_llm = getattr(local_ai, "local_llm", None)
            if local_llm is not None and local_llm.is_available():
                local_llm_avail = True
                local_model_id = str(getattr(local_llm, "model_id", "") or "")
        except Exception:
            pass
        try:
            gram = getattr(local_ai, "grammalecte", None)
            if gram is not None and gram.is_available():
                grammalecte_avail = True
        except Exception:
            pass

    active_prov = normalize_provider_id(config.active_provider)
    has_active_cloud = bool(config.get_effective_api_keys(active_prov))
    cloud_prov = active_prov if has_active_cloud else ""
    if not cloud_prov and config.auto_provider_fallback:
        for pid in config.provider_fallback_order:
            if config.get_effective_api_keys(pid):
                cloud_prov = pid
                break

    def _cloud_badge(pid: str) -> EngineBadgeInfo:
        short = get_provider_label(pid, short=True)
        label = f"Prêt · Cloud {short}"
        return EngineBadgeInfo(
            kind="cloud",
            symbol="✓",
            label=label,
            detail=f"Correction en ligne via {get_provider_label(pid)}.",
            tooltip=f"Cloud {short}",
        )

    def _local_badge() -> EngineBadgeInfo:
        m_lbl = _short_model_label(local_model_id)
        label = f"Local · {m_lbl}"
        return EngineBadgeInfo(
            kind="local",
            symbol="●",
            label=label,
            detail="IA locale sur cet ordinateur (rien ne sort sur internet).",
            tooltip=label,
        )

    def _classic_badge() -> EngineBadgeInfo:
        return EngineBadgeInfo(
            kind="classic",
            symbol="◆",
            label="Classique · Grammalecte",
            detail="Correction sans IA (orthographe et grammaire uniquement).",
            tooltip="Classique Grammalecte",
        )

    policy = (config.routing_policy or "auto").strip().lower()
    if policy == "private_strict":
        if local_llm_avail:
            return _local_badge()
        if grammalecte_avail:
            return _classic_badge()
        return EngineBadgeInfo(
            kind="offline",
            symbol="○",
            label="Hors-ligne · Non installé",
            detail="Installez la correction hors-ligne dans Moteur & Clés.",
            tooltip="Hors-ligne non installé",
        )

    if policy == "local_first":
        if local_llm_avail:
            return _local_badge()
        if cloud_prov:
            return _cloud_badge(cloud_prov)
        if grammalecte_avail:
            return _classic_badge()
    elif policy == "cloud_first":
        if cloud_prov:
            return _cloud_badge(cloud_prov)
        if local_llm_avail:
            return _local_badge()
        if grammalecte_avail:
            return _classic_badge()
    else:
        # "auto"
        if cloud_prov:
            return _cloud_badge(cloud_prov)
        if local_llm_avail:
            return _local_badge()
        if grammalecte_avail:
            return _classic_badge()

    return EngineBadgeInfo(
        kind="offline",
        symbol="○",
        label="Hors-ligne · À configurer",
        detail="Ajoutez une clé API ou installez un moteur hors-ligne.",
        tooltip="À configurer",
    )
