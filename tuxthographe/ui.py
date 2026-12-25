"""Interface graphique CustomTkinter (mode sombre) v0.3-test pour Tuxthographe."""

from __future__ import annotations

import copy
import difflib
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from typing import Optional

import customtkinter as ctk

from tuxthographe import __version__, platform_ops
from tuxthographe.config import (
    DEFAULT_FAST_PROMPT,
    DEFAULT_REFORMULATE_PROMPT,
    ON_WINDOW_LEFT_MODES,
    POWER_LEVELS,
    PROVIDER_CHOICES,
    ZERO_SELECTION_MODES,
    AppConfig,
    ContextProfile,
    default_profiles,
    get_autostart,
    get_config_path,
    render_system_prompt,
    set_autostart,
)
from tuxthographe.controller import HistoryEntry, TuxthographeController
from tuxthographe.feedback_ui import DebugReportsTab, FeedbackDialog, _apply_window_icon
from tuxthographe.icon_art import create_tux_icon, save_tux_ico
from tuxthographe.llm_common import (
    PROVIDER_SPECS,
    get_provider_label,
    normalize_provider_id,
    preset_models_for_provider,
)
from tuxthographe.logging_setup import get_log_path
from tuxthographe.toast import StatusToast
from tuxthographe.tray_icon import TrayManager
from tuxthographe.updater import get_install_status, launch_updater

parse_hotkey = platform_ops.parse_hotkey
get_live_modifiers = platform_ops.get_live_modifiers

# Polices adaptées à l'OS
UI_FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO_FONT = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

_PROVIDER_ID_TO_LABEL = dict(PROVIDER_CHOICES)
_PROVIDER_LABEL_TO_ID = {label: pid for pid, label in PROVIDER_CHOICES}

# Palette sobre et moderne (mode sombre)
ACCENT_BLUE = "#38BDF8"
ACCENT_GREEN = "#22C55E"
ACCENT_AMBER = "#F59E0B"
ACCENT_RED = "#EF4444"
CARD_BG = "#18181B"
CARD_BORDER = "#27272A"
TEXT_MUTED = "#A1A1AA"

_POWER_ID_TO_LABEL = dict(POWER_LEVELS)
_POWER_LABEL_TO_ID = {label: pid for pid, label in POWER_LEVELS}
_ZERO_ID_TO_LABEL = dict(ZERO_SELECTION_MODES)
_ZERO_LABEL_TO_ID = {label: zid for zid, label in ZERO_SELECTION_MODES}
_LEFT_ID_TO_LABEL = dict(ON_WINDOW_LEFT_MODES)
_LEFT_LABEL_TO_ID = {label: lid for lid, label in ON_WINDOW_LEFT_MODES}

_TOKEN_RE = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)
_DICT_SPLIT_RE = re.compile(r"[\r\n,;]+")

# Correspondance keysym Tkinter -> nom de touche win32_ops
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


def render_diff_into_textbox(tk_text: tk.Text, original: str, corrected: str) -> None:
    """Affiche un diff mot-à-mot coloré (rouge barré = supprimé, vert = ajouté)."""
    tk_text.configure(state="normal")
    tk_text.delete("1.0", "end")

    tk_text.tag_configure("del", background="#450A0A", foreground="#FCA5A5", overstrike=1)
    tk_text.tag_configure("ins", background="#052E16", foreground="#86EFAC")
    tk_text.tag_configure("eq", foreground="#E4E4E7")

    if original == corrected:
        tk_text.insert("end", corrected, "eq")
        tk_text.configure(state="disabled")
        return

    old_tokens = _TOKEN_RE.findall(original)
    new_tokens = _TOKEN_RE.findall(corrected)
    matcher = difflib.SequenceMatcher(a=old_tokens, b=new_tokens)

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            tk_text.insert("end", "".join(old_tokens[i1:i2]), "eq")
        elif tag == "delete":
            tk_text.insert("end", "".join(old_tokens[i1:i2]), "del")
        elif tag == "insert":
            tk_text.insert("end", "".join(new_tokens[j1:j2]), "ins")
        elif tag == "replace":
            tk_text.insert("end", "".join(old_tokens[i1:i2]), "del")
            tk_text.insert("end", "".join(new_tokens[j1:j2]), "ins")

    tk_text.configure(state="disabled")


class TuxthographeApp:
    """Fenêtre principale des réglages, du bac à sable et de l'historique."""

    def __init__(
        self,
        config: AppConfig,
        controller: TuxthographeController,
        ui_queue: "queue.Queue[tuple[str, object]]",
        start_minimized: bool = False,
        enable_tray: bool = True,
    ) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.config = config
        self._draft_config = copy.deepcopy(config)
        self.controller = controller
        self.ui_queue = ui_queue
        self._start_minimized = start_minimized
        self._enable_tray = enable_tray
        self._destroyed = False
        self._model_choices = preset_models_for_provider(config.active_provider)
        self._current_mode_tab = "fast"
        self._current_profile_id = config.profiles[0].id if config.profiles else "default"
        self._recording_hotkey_for: Optional[str] = None
        self._show_api_key = False
        self._last_sandbox_original = ""
        self._last_sandbox_corrected = ""
        self._last_sandbox_trace_id = ""
        self._feedback_dialog: Optional[FeedbackDialog] = None
        self._debug_tab: Optional[DebugReportsTab] = None
        self._selected_provider_tab = normalize_provider_id(config.active_provider)
        self._ico_path = Path(__file__).resolve().parent.parent / "assets" / "tux_professor.ico"
        if sys.platform == "win32" and not self._ico_path.exists():
            try:
                save_tux_ico(self._ico_path)
            except Exception:
                pass

        self.root = ctk.CTk()
        # Masque immédiatement avant de construire l'UI si lancé minimisé.
        if self._start_minimized:
            self.root.withdraw()

        os_label = "Windows" if sys.platform == "win32" else "Linux"
        self.root.title(f"Tuxthographe v{__version__} — Correction IA {os_label}")
        self.root.geometry("980x740")
        self.root.minsize(860, 620)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        _apply_window_icon(self.root, self._ico_path)

        # Logo Tux Professeur pour l'en-tête
        tux_img = create_tux_icon(state="ready", size=96, show_status_dot=False)
        self._header_logo = ctk.CTkImage(light_image=tux_img, dark_image=tux_img, size=(34, 34))

        # Synchronise l'état réel du démarrage automatique.
        self._draft_config.start_with_windows = get_autostart()
        self.config.start_with_windows = self._draft_config.start_with_windows

        self.toast = StatusToast(self.root)
        self.tray = TrayManager(
            self.ui_queue,
            lambda: self.controller.paused,
            test_mode=self.config.test_mode,
            on_before_feedback=lambda: self.controller.capture_feedback_context(source="tray"),
        )

        self._build_layout()
        self._load_all_fields()
        self._refresh_status_banner()
        self._refresh_history_view()
        self._update_footer_stats()

        if self._enable_tray:
            tray_ok = self.tray.start()
            if not tray_ok and self._start_minimized:
                # Si pas de zone de notification (ex. Linux sans tray daemon), garde la fenêtre visible.
                self.root.deiconify()
                self._set_status("Zone de notification indisponible — fenêtre maintenue ouverte.", ACCENT_AMBER)

        hk_errors = self.controller.start_hotkeys()
        if hk_errors:
            self._show_hotkey_warning(hk_errors)

        self.root.after(50, self._poll_queue)

    # ─── Construction de l'interface ─────────────────────────────────────────

    def _build_layout(self) -> None:
        header = ctk.CTkFrame(self.root, fg_color=CARD_BG, corner_radius=0, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", padx=18)
        ctk.CTkLabel(title_box, image=self._header_logo, text="").pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            title_box,
            text="Tuxthographe",
            font=ctk.CTkFont(family=UI_FONT, size=20, weight="bold"),
        ).pack(side="left")
        self._header_subtitle = ctk.CTkLabel(
            title_box,
            text=f"v{__version__} · {get_provider_label(self.config.active_provider, short=True)}",
            font=ctk.CTkFont(family=UI_FONT, size=12),
            text_color=TEXT_MUTED,
        )
        self._header_subtitle.pack(side="left", padx=(10, 0), pady=(4, 0))

        right_header = ctk.CTkFrame(header, fg_color="transparent")
        right_header.pack(side="right", padx=18)

        self._status_badge = ctk.CTkLabel(
            right_header,
            text="● Prêt",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=ACCENT_GREEN,
        )
        self._status_badge.pack(side="left", padx=(0, 12))

        self._feedback_btn = ctk.CTkButton(
            right_header,
            text="🐛 Retour test",
            width=118,
            height=32,
            fg_color="#B45309",
            hover_color="#92400E",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda: self.open_feedback_dialog(source="ui"),
        )
        self._feedback_btn.pack(side="left", padx=(0, 8))

        self._pause_btn = ctk.CTkButton(
            right_header,
            text="Mettre en pause",
            width=132,
            height=32,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._on_toggle_pause,
        )
        self._pause_btn.pack(side="left")

        self._warning_banner = ctk.CTkLabel(
            self.root,
            text="",
            fg_color="#451A03",
            text_color="#FCD34D",
            font=ctk.CTkFont(size=12),
            padx=16,
            pady=6,
            anchor="w",
            justify="left",
        )

        self._tabs = ctk.CTkTabview(
            self.root,
            segmented_button_font=ctk.CTkFont(size=13, weight="bold"),
        )
        self._tabs.pack(fill="both", expand=True, padx=16, pady=(8, 4))

        self._tab_home = self._tabs.add("⚡ Accueil & Test")
        self._tab_modes = self._tabs.add("🧠 Modes & Prompts")
        self._tab_context = self._tabs.add("🎯 Contextes & Zéro Sélection")
        self._tab_history = self._tabs.add("📜 Historique")
        self._tab_debug = self._tabs.add("🧪 Retours & Debug")
        self._tab_general = self._tabs.add("⚙️ Général & API")

        # Barre de statut globale (visible sur tous les onglets)
        footer = ctk.CTkFrame(self.root, fg_color=CARD_BG, corner_radius=0, height=30)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self._global_status = ctk.CTkLabel(
            footer,
            text="Prêt.",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self._global_status.pack(side="left", padx=16)

        self._footer_stats = ctk.CTkLabel(
            footer,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            anchor="e",
        )
        self._footer_stats.pack(side="right", padx=16)

        self._build_home_tab()
        self._build_modes_tab()
        self._build_context_tab()
        self._build_history_tab()
        self._debug_tab = DebugReportsTab(
            parent=self._tab_debug,
            controller=self.controller,
            on_new_feedback=lambda tid: self.open_feedback_dialog(source="ui", linked_trace_id=tid),
            on_export_reports=self._export_reports_action,
            on_copy_text=self._copy_to_clipboard,
            on_status=self._set_status,
        )
        self._build_general_tab()

    # ─── Onglet 1 : Accueil & Test ───────────────────────────────────────────

    def _build_home_tab(self) -> None:
        tab = self._tab_home

        cards = ctk.CTkFrame(tab, fg_color="transparent")
        cards.pack(fill="x", padx=8, pady=(6, 10))
        cards.grid_columnconfigure((0, 1), weight=1)

        fast_card = ctk.CTkFrame(cards, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        fast_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(
            fast_card,
            text="⚡ Correction Rapide",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=ACCENT_BLUE,
        ).pack(anchor="w", padx=16, pady=(12, 2))
        self._home_fast_hk = ctk.CTkLabel(fast_card, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self._home_fast_hk.pack(anchor="w", padx=16)
        self._home_fast_meta = ctk.CTkLabel(fast_card, text="", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED)
        self._home_fast_meta.pack(anchor="w", padx=16, pady=(2, 12))

        ref_card = ctk.CTkFrame(cards, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        ref_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ctk.CTkLabel(
            ref_card,
            text="✨ Reformulation Soignée",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#C084FC",
        ).pack(anchor="w", padx=16, pady=(12, 2))
        self._home_ref_hk = ctk.CTkLabel(ref_card, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self._home_ref_hk.pack(anchor="w", padx=16)
        self._home_ref_meta = ctk.CTkLabel(ref_card, text="", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED)
        self._home_ref_meta.pack(anchor="w", padx=16, pady=(2, 12))

        sandbox = ctk.CTkFrame(tab, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        sandbox.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        top_row = ctk.CTkFrame(sandbox, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            top_row,
            text="Bac à sable de test rapide",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        ctx_box = ctk.CTkFrame(top_row, fg_color="transparent")
        ctx_box.pack(side="right")
        ctk.CTkLabel(ctx_box, text="Contexte simulé :", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(
            side="left", padx=(0, 8)
        )
        self._sandbox_profile_menu = ctk.CTkOptionMenu(
            ctx_box,
            values=[p.label for p in self._draft_config.profiles],
            width=180,
        )
        self._sandbox_profile_menu.pack(side="left")

        self._sandbox_input = ctk.CTkTextbox(sandbox, height=96, font=ctk.CTkFont(size=13))
        self._sandbox_input.pack(fill="x", padx=16, pady=(4, 8))
        self._sandbox_input.insert(
            "1.0",
            "salut je voudrait savoir si ta recu mon mail d hier psk g pas eu de reponce tkt c pas urgent",
        )

        btn_row = ctk.CTkFrame(sandbox, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 8))
        self._sandbox_fast_btn = ctk.CTkButton(
            btn_row,
            text="⚡ Tester Correction Rapide",
            command=lambda: self._run_sandbox("fast"),
            height=34,
        )
        self._sandbox_fast_btn.pack(side="left", padx=(0, 8))
        self._sandbox_ref_btn = ctk.CTkButton(
            btn_row,
            text="✨ Tester Reformulation",
            fg_color="#7C3AED",
            hover_color="#6D28D9",
            command=lambda: self._run_sandbox("reformulate"),
            height=34,
        )
        self._sandbox_ref_btn.pack(side="left")

        self._sandbox_stats = ctk.CTkLabel(
            btn_row,
            text="Prêt pour un test.",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self._sandbox_stats.pack(side="right")

        out_header = ctk.CTkFrame(sandbox, fg_color="transparent")
        out_header.pack(fill="x", padx=16, pady=(0, 2))
        ctk.CTkLabel(
            out_header,
            text="Résultat :",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left")
        self._sandbox_view_toggle = ctk.CTkSegmentedButton(
            out_header,
            values=["Texte final", "Diff coloré"],
            command=self._on_sandbox_view_changed,
            height=26,
        )
        self._sandbox_view_toggle.set("Diff coloré")
        self._sandbox_view_toggle.pack(side="right")

        ctk.CTkButton(
            out_header,
            text="🐛 Signaler ce test",
            width=124,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color="#27272A",
            hover_color="#B45309",
            command=lambda: self.open_feedback_dialog(
                source="sandbox",
                linked_trace_id=self._last_sandbox_trace_id,
            ),
        ).pack(side="right", padx=(0, 8))

        self._sandbox_output = ctk.CTkTextbox(sandbox, height=120, font=ctk.CTkFont(size=13))
        self._sandbox_output.pack(fill="both", expand=True, padx=16, pady=(4, 14))

    # ─── Onglet 2 : Modes & Prompts ──────────────────────────────────────────

    def _build_modes_tab(self) -> None:
        tab = self._tab_modes

        top_bar = ctk.CTkFrame(tab, fg_color="transparent")
        top_bar.pack(fill="x", padx=8, pady=(6, 10))

        self._mode_selector = ctk.CTkSegmentedButton(
            top_bar,
            values=["⚡ Correction Rapide", "✨ Reformulation Soignée"],
            command=self._on_mode_segment_changed,
            height=34,
        )
        self._mode_selector.set("⚡ Correction Rapide")
        self._mode_selector.pack(side="left")

        self._save_modes_btn = ctk.CTkButton(
            top_bar,
            text="💾 Enregistrer & Appliquer",
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#052E16",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=34,
            command=self._on_save_and_apply,
        )
        self._save_modes_btn.pack(side="right")

        form = ctk.CTkFrame(tab, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        form.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Raccourci global :", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=(14, 6)
        )
        hk_row = ctk.CTkFrame(form, fg_color="transparent")
        hk_row.grid(row=0, column=1, sticky="ew", padx=16, pady=(14, 6))
        self._hk_entry = ctk.CTkEntry(hk_row, width=210, font=ctk.CTkFont(size=13))
        self._hk_entry.pack(side="left", padx=(0, 8))
        self._hk_record_btn = ctk.CTkButton(
            hk_row,
            text="🎙️ Capturer",
            width=110,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._start_hotkey_capture,
        )
        self._hk_record_btn.pack(side="left")
        self._hk_hint = ctk.CTkLabel(
            hk_row,
            text="Ex: Ctrl+Shift+Space ou F8 / Pause",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        )
        self._hk_hint.pack(side="left", padx=(10, 0))

        self._model_lbl = ctk.CTkLabel(form, text="Modèle IA :", font=ctk.CTkFont(size=13, weight="bold"))
        self._model_lbl.grid(
            row=1, column=0, sticky="w", padx=16, pady=6
        )
        model_row = ctk.CTkFrame(form, fg_color="transparent")
        model_row.grid(row=1, column=1, sticky="ew", padx=16, pady=6)
        self._model_combo = ctk.CTkComboBox(model_row, values=self._model_choices, width=260)
        self._model_combo.pack(side="left", padx=(0, 8))
        self._refresh_models_btn = ctk.CTkButton(
            model_row,
            text="🔄 Charger les modèles API",
            width=190,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._on_refresh_models,
        )
        self._refresh_models_btn.pack(side="left")

        ctk.CTkLabel(form, text="Puissance / Réflexion :", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=2, column=0, sticky="w", padx=16, pady=6
        )
        power_row = ctk.CTkFrame(form, fg_color="transparent")
        power_row.grid(row=2, column=1, sticky="ew", padx=16, pady=6)
        self._power_menu = ctk.CTkOptionMenu(
            power_row,
            values=[label for _, label in POWER_LEVELS],
            width=220,
        )
        self._power_menu.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(power_row, text="Température :", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(
            side="left", padx=(0, 8)
        )
        self._temp_slider = ctk.CTkSlider(
            power_row,
            from_=0.0,
            to=1.0,
            number_of_steps=20,
            width=150,
            command=self._on_temp_changed,
        )
        self._temp_slider.pack(side="left")
        self._temp_label = ctk.CTkLabel(power_row, text="0.10", width=40, font=ctk.CTkFont(size=12, weight="bold"))
        self._temp_label.pack(side="left", padx=(6, 0))

        prompt_header = ctk.CTkFrame(form, fg_color="transparent")
        prompt_header.grid(row=3, column=0, columnspan=2, sticky="ew", padx=16, pady=(10, 4))
        ctk.CTkLabel(
            prompt_header,
            text="Prompt système envoyé à l'IA :",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            prompt_header,
            text="Variables : {context_instruction} · {dictionary_instruction}",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(12, 0))

        self._prompt_textbox = ctk.CTkTextbox(form, font=ctk.CTkFont(family=MONO_FONT, size=12))
        self._prompt_textbox.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=16, pady=(0, 8))
        form.grid_rowconfigure(4, weight=1)

        footer = ctk.CTkFrame(form, fg_color="transparent")
        footer.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 12))
        ctk.CTkButton(
            footer,
            text="↺ Réinitialiser ce prompt",
            fg_color="#27272A",
            hover_color="#3F3F46",
            width=185,
            command=self._on_reset_current_prompt,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            footer,
            text="👁️ Aperçu du prompt final envoyé",
            fg_color="#1D4ED8",
            hover_color="#1E40AF",
            width=235,
            command=self._on_preview_prompt,
        ).pack(side="left")
        self._modes_feedback = ctk.CTkLabel(footer, text="", font=ctk.CTkFont(size=12), text_color=ACCENT_GREEN)
        self._modes_feedback.pack(side="right")

    # ─── Onglet 3 : Contextes & Zéro Sélection ───────────────────────────────

    def _build_context_tab(self) -> None:
        tab = self._tab_context

        top_bar = ctk.CTkFrame(tab, fg_color="transparent")
        top_bar.pack(fill="x", padx=8, pady=(6, 8))
        ctk.CTkLabel(
            top_bar,
            text="Contexte, vie privée & Mode Zéro Sélection",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")
        ctk.CTkButton(
            top_bar,
            text="💾 Enregistrer & Appliquer",
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#052E16",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=34,
            command=self._on_save_and_apply,
        ).pack(side="right")

        zs_card = ctk.CTkFrame(tab, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        zs_card.pack(fill="x", padx=8, pady=(0, 10))

        zs_row1 = ctk.CTkFrame(zs_card, fg_color="transparent")
        zs_row1.pack(fill="x", padx=16, pady=(10, 4))
        ctk.CTkLabel(zs_row1, text="Mode Zéro Sélection :", font=ctk.CTkFont(size=12, weight="bold")).pack(
            side="left", padx=(0, 8)
        )
        self._zero_sel_menu = ctk.CTkOptionMenu(
            zs_row1,
            values=[label for _, label in ZERO_SELECTION_MODES],
            width=255,
        )
        self._zero_sel_menu.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(zs_row1, text="Limite car. :", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED).pack(
            side="left", padx=(0, 6)
        )
        self._max_chars_entry = ctk.CTkEntry(zs_row1, width=74)
        self._max_chars_entry.pack(side="left", padx=(0, 16))
        self._read_url_cb = ctk.CTkCheckBox(zs_row1, text="Lire l'URL navigateur (si titre ambigu)")
        self._read_url_cb.pack(side="left")

        zs_row2 = ctk.CTkFrame(zs_card, fg_color="transparent")
        zs_row2.pack(fill="x", padx=16, pady=(4, 10))
        ctk.CTkLabel(
            zs_row2,
            text="Si je quitte la fenêtre pendant l'attente :",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(side="left", padx=(0, 8))
        self._on_left_menu = ctk.CTkOptionMenu(
            zs_row2,
            values=[label for _, label in ON_WINDOW_LEFT_MODES],
            width=300,
        )
        self._on_left_menu.pack(side="left", padx=(0, 18))
        self._send_title_cb = ctk.CTkCheckBox(
            zs_row2,
            text="Envoyer le titre complet de fenêtre à l'IA (moins privé)",
        )
        self._send_title_cb.pack(side="left")

        zs_row3 = ctk.CTkFrame(zs_card, fg_color="transparent")
        zs_row3.pack(fill="x", padx=16, pady=(0, 10))
        self._auto_submit_ai_cb = ctk.CTkCheckBox(
            zs_row3,
            text="Appuyer automatiquement sur Entrée après reformulation d'un Prompt IA",
        )
        self._auto_submit_ai_cb.pack(side="left")

        split = ctk.CTkFrame(tab, fg_color="transparent")
        split.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        split.grid_columnconfigure(0, weight=3)
        split.grid_columnconfigure(1, weight=2)
        split.grid_rowconfigure(0, weight=1)

        prof_card = ctk.CTkFrame(split, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        prof_card.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        prof_top = ctk.CTkFrame(prof_card, fg_color="transparent")
        prof_top.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(prof_top, text="Profil :", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=(0, 8)
        )
        self._profile_menu = ctk.CTkOptionMenu(
            prof_top,
            values=[p.label for p in self._draft_config.profiles],
            command=self._on_profile_selected,
            width=185,
        )
        self._profile_menu.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            prof_top,
            text="➕ Nouveau",
            width=84,
            height=28,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._on_add_profile,
        ).pack(side="left", padx=(0, 4))
        self._del_profile_btn = ctk.CTkButton(
            prof_top,
            text="🗑️ Suppr.",
            width=76,
            height=28,
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            command=self._on_delete_profile,
        )
        self._del_profile_btn.pack(side="left", padx=(0, 4))
        ctk.CTkButton(
            prof_top,
            text="↺ Défaut",
            width=72,
            height=28,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._on_reset_profiles,
        ).pack(side="right")

        ctk.CTkLabel(
            prof_card,
            text="Mots-clés (séparés par des virgules — nom d'exe, titre ou URL) :",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(4, 2))
        self._profile_keywords_entry = ctk.CTkEntry(prof_card, font=ctk.CTkFont(size=12))
        self._profile_keywords_entry.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkLabel(
            prof_card,
            text="Instruction injectée au prompt pour ce contexte :",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(2, 2))
        self._profile_instruction_box = ctk.CTkTextbox(prof_card, font=ctk.CTkFont(size=12))
        self._profile_instruction_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        dict_card = ctk.CTkFrame(split, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        dict_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        ctk.CTkLabel(
            dict_card,
            text="Dictionnaire personnel",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(anchor="w", padx=14, pady=(12, 2))
        ctk.CTkLabel(
            dict_card,
            text="Un mot par ligne ou séparés par des virgules (jamais corrigés par l'IA) :",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            wraplength=280,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 6))
        self._dict_textbox = ctk.CTkTextbox(dict_card, font=ctk.CTkFont(size=12))
        self._dict_textbox.pack(fill="both", expand=True, padx=14, pady=(0, 12))

    # ─── Onglet 4 : Historique ───────────────────────────────────────────────

    def _build_history_tab(self) -> None:
        tab = self._tab_history

        top = ctk.CTkFrame(tab, fg_color="transparent")
        top.pack(fill="x", padx=8, pady=(6, 8))
        ctk.CTkLabel(
            top,
            text="Historique & diff visuel des corrections",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        self._history_stats_label = ctk.CTkLabel(
            top,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self._history_stats_label.pack(side="left", padx=(16, 0))

        ctk.CTkButton(
            top,
            text="🗑️ Effacer",
            width=96,
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            command=self._on_clear_history,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            top,
            text="↺ Actualiser",
            width=106,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._refresh_history_view,
        ).pack(side="right")

        self._history_scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        self._history_scroll.pack(fill="both", expand=True, padx=4, pady=(0, 6))

    def _refresh_history_view(self) -> None:
        for child in self._history_scroll.winfo_children():
            child.destroy()

        entries = self.controller.get_history_snapshot()
        stats = self.controller.get_stats()
        if stats["count"] > 0:
            self._history_stats_label.configure(
                text=f"{stats['count']} entrée(s) · moy. {stats['avg_latency_ms']} ms · {stats['total_tokens']} tok"
            )
        else:
            self._history_stats_label.configure(text="")
        self._update_footer_stats()

        if not entries:
            ctk.CTkLabel(
                self._history_scroll,
                text="Aucune correction pour l'instant.\nTeste dans le bac à sable ou utilise un raccourci global !",
                font=ctk.CTkFont(size=13),
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(pady=48)
            return

        for entry in entries:
            self._render_history_card(entry)

    def _render_history_card(self, entry: HistoryEntry) -> None:
        card = ctk.CTkFrame(
            self._history_scroll,
            fg_color=CARD_BG,
            border_width=1,
            border_color=CARD_BORDER,
            corner_radius=10,
        )
        card.pack(fill="x", padx=4, pady=5)

        meta = ctk.CTkFrame(card, fg_color="transparent")
        meta.pack(fill="x", padx=12, pady=(8, 4))

        badge_color = "#C084FC" if entry.mode_name == "reformulate" else ACCENT_BLUE
        flags = []
        if entry.used_zero_selection:
            flags.append("Zéro-sélection")
        if entry.pasted_on_return:
            flags.append("Collé au retour")
        elif entry.clipboard_fallback:
            flags.append("Copié presse-papier")
        if entry.unchanged:
            flags.append("Déjà parfait")
        flag_str = f" · {' · '.join(flags)}" if flags else ""

        ctk.CTkLabel(
            meta,
            text=f"{entry.timestamp}  •  {entry.mode_label}  •  {entry.source} ({entry.profile_label}){flag_str}",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=badge_color,
        ).pack(side="left")

        tok_info = f"{entry.input_tokens}→{entry.output_tokens} tok"
        if entry.thought_tokens:
            tok_info += f" (+{entry.thought_tokens} réf.)"
        ctk.CTkLabel(
            meta,
            text=f"{entry.model} · {entry.latency_ms} ms · {tok_info}",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        ).pack(side="right")

        # Diff coloré compact
        before_short = entry.original_text if len(entry.original_text) <= 450 else entry.original_text[:447] + "…"
        after_short = entry.corrected_text if len(entry.corrected_text) <= 450 else entry.corrected_text[:447] + "…"
        line_count = max(2, min(6, max(before_short.count("\n"), after_short.count("\n")) + 1 + len(after_short) // 95))

        diff_box = tk.Text(
            card,
            height=line_count,
            wrap="word",
            bg="#111114",
            fg="#E4E4E7",
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            font=(UI_FONT, 10),
            highlightthickness=1,
            highlightbackground="#27272A",
        )
        diff_box.pack(fill="x", padx=12, pady=(2, 8))
        render_diff_into_textbox(diff_box, before_short, after_short)

        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkButton(
            btns,
            text="Copier l'original",
            width=125,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=lambda t=entry.original_text: self._copy_to_clipboard(t),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns,
            text="Copier le corrigé",
            width=125,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=lambda t=entry.corrected_text: self._copy_to_clipboard(t),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns,
            text="🐛 Signaler",
            width=96,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color="#27272A",
            hover_color="#B45309",
            command=lambda tid=entry.trace_id: self.open_feedback_dialog(source="history", linked_trace_id=tid),
        ).pack(side="right")

    # ─── Onglet 6 : Général & API ────────────────────────────────────────────

    def _build_general_tab(self) -> None:
        tab = ctk.CTkScrollableFrame(self._tab_general, fg_color="transparent")
        tab.pack(fill="both", expand=True)

        api_card = ctk.CTkFrame(tab, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        api_card.pack(fill="x", padx=8, pady=(6, 10))

        prov_top = ctk.CTkFrame(api_card, fg_color="transparent")
        prov_top.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            prov_top,
            text="Fournisseur IA & Clé API",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        self._provider_seg = ctk.CTkSegmentedButton(
            prov_top,
            values=[label for _, label in PROVIDER_CHOICES],
            command=self._on_provider_changed,
            height=30,
        )
        self._provider_seg.set(_PROVIDER_ID_TO_LABEL.get(self._draft_config.active_provider, "Google Gemini"))
        self._provider_seg.pack(side="right")

        self._api_help_lbl = ctk.CTkLabel(
            api_card,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            wraplength=780,
            justify="left",
        )
        self._api_help_lbl.pack(anchor="w", padx=16, pady=(2, 6))

        key_row = ctk.CTkFrame(api_card, fg_color="transparent")
        key_row.pack(fill="x", padx=16, pady=(0, 6))
        self._api_key_entry = ctk.CTkEntry(key_row, show="•", font=ctk.CTkFont(size=13))
        self._api_key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._reveal_btn = ctk.CTkButton(
            key_row,
            text="👁️ Afficher",
            width=105,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._toggle_api_key_visibility,
        )
        self._reveal_btn.pack(side="left", padx=(0, 8))
        self._test_conn_btn = ctk.CTkButton(
            key_row,
            text="🔌 Tester la connexion",
            width=160,
            command=self._on_test_connection,
        )
        self._test_conn_btn.pack(side="left")

        self._base_url_row = ctk.CTkFrame(api_card, fg_color="transparent")
        ctk.CTkLabel(
            self._base_url_row,
            text="URL de base OpenAI-compat :",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(side="left", padx=(0, 8))
        self._base_url_entry = ctk.CTkEntry(self._base_url_row, font=ctk.CTkFont(size=12))
        self._base_url_entry.pack(side="left", fill="x", expand=True)

        self._conn_status = ctk.CTkLabel(
            api_card,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self._conn_status.pack(fill="x", padx=16, pady=(2, 12))

        opts_card = ctk.CTkFrame(tab, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=12)
        opts_card.pack(fill="x", padx=8, pady=(0, 10))
        ctk.CTkLabel(
            opts_card,
            text="Mode Test, Système & Confidentialité",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(12, 8))

        self._test_mode_cb = ctk.CTkCheckBox(
            opts_card,
            text="Mode Test actif (clic gauche icône barre des tâches = fenêtre Retour + télémétrie enrichie)",
        )
        self._test_mode_cb.pack(anchor="w", padx=16, pady=4)

        fb_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        fb_row.pack(fill="x", padx=16, pady=(4, 6))
        ctk.CTkLabel(fb_row, text="Raccourci Fenêtre Retour :", font=ctk.CTkFont(size=12, weight="bold")).pack(
            side="left", padx=(0, 8)
        )
        self._fb_hk_entry = ctk.CTkEntry(fb_row, width=180, font=ctk.CTkFont(size=12))
        self._fb_hk_entry.pack(side="left", padx=(0, 8))
        self._fb_hk_btn = ctk.CTkButton(
            fb_row,
            text="🎙️ Capturer",
            width=105,
            height=28,
            fg_color="#27272A",
            hover_color="#3F3F46",
            command=self._start_feedback_hotkey_capture,
        )
        self._fb_hk_btn.pack(side="left")

        self._toast_cb = ctk.CTkCheckBox(
            opts_card,
            text="Afficher la discrète bulle d'état en bas à droite (ne vole jamais le focus)",
        )
        self._toast_cb.pack(anchor="w", padx=16, pady=4)

        startup_label = (
            "Lancer Tuxthographe automatiquement au démarrage de Windows (minimisé dans la barre)"
            if sys.platform == "win32"
            else "Lancer Tuxthographe automatiquement à l'ouverture de session (~/.config/autostart)"
        )
        self._startup_cb = ctk.CTkCheckBox(opts_card, text=startup_label)
        self._startup_cb.pack(anchor="w", padx=16, pady=4)

        self._persist_history_cb = ctk.CTkCheckBox(
            opts_card,
            text="Sauvegarder l'historique des 50 dernières corrections entre les sessions",
        )
        self._persist_history_cb.pack(anchor="w", padx=16, pady=(4, 12))

        actions = ctk.CTkFrame(tab, fg_color="transparent")
        actions.pack(fill="x", padx=8, pady=(6, 8))

        ctk.CTkButton(
            actions,
            text="💾 Enregistrer & Appliquer",
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#052E16",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=36,
            command=self._on_save_and_apply,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="📂 Dossier config",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=36,
            command=self._open_config_folder,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="📄 Ouvrir les logs",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=36,
            command=self._open_log_file,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="🔄 Mettre à jour",
            fg_color="#1E3A5F",
            hover_color="#1D4ED8",
            height=36,
            command=self._on_trigger_update,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="Réduire dans la barre",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=36,
            command=self.hide_to_tray,
        ).pack(side="left")

        ctk.CTkButton(
            actions,
            text="Quitter Tuxthographe",
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            height=36,
            command=self.quit_app,
        ).pack(side="right")

    # ─── Synchronisation champs <-> draft config ──────────────────────────────

    def _set_status(self, message: str, color: str = TEXT_MUTED) -> None:
        self._global_status.configure(text=message, text_color=color)
        self._modes_feedback.configure(text=message, text_color=color)

    def _update_footer_stats(self) -> None:
        stats = self.controller.get_stats()
        if stats["count"] > 0:
            self._footer_stats.configure(
                text=f"{stats['count']} corrections · moy. {stats['avg_latency_ms']} ms · {stats['total_tokens']} tok"
            )
        else:
            self._footer_stats.configure(text="0 correction")

    def _refresh_profile_menus(self) -> None:
        labels = [p.label for p in self._draft_config.profiles]
        if not labels:
            return
        self._profile_menu.configure(values=labels)
        self._sandbox_profile_menu.configure(values=labels)
        if self._sandbox_profile_menu.get() not in labels:
            self._sandbox_profile_menu.set(labels[0])

    def _load_all_fields(self) -> None:
        self._load_mode_fields(self._current_mode_tab)
        self._refresh_profile_menus()
        self._load_profile_fields(self._current_profile_id)

        self._zero_sel_menu.set(_ZERO_ID_TO_LABEL.get(self._draft_config.zero_selection_mode, ZERO_SELECTION_MODES[0][1]))
        self._on_left_menu.set(_LEFT_ID_TO_LABEL.get(self._draft_config.on_window_left, ON_WINDOW_LEFT_MODES[0][1]))
        self._max_chars_entry.delete(0, "end")
        self._max_chars_entry.insert(0, str(self._draft_config.zero_selection_max_chars))

        if self._draft_config.read_browser_url:
            self._read_url_cb.select()
        else:
            self._read_url_cb.deselect()

        if self._draft_config.send_window_title_to_ai:
            self._send_title_cb.select()
        else:
            self._send_title_cb.deselect()

        if self._draft_config.auto_submit_ai_prompt:
            self._auto_submit_ai_cb.select()
        else:
            self._auto_submit_ai_cb.deselect()

        self._dict_textbox.delete("1.0", "end")
        self._dict_textbox.insert("1.0", "\n".join(self._draft_config.personal_dictionary))

        self._selected_provider_tab = normalize_provider_id(self._draft_config.active_provider)
        self._provider_seg.set(_PROVIDER_ID_TO_LABEL.get(self._selected_provider_tab, "Google Gemini"))
        self._base_url_entry.delete(0, "end")
        self._base_url_entry.insert(0, self._draft_config.openai_base_url)
        self._load_provider_ui(self._selected_provider_tab)

        if self._draft_config.test_mode:
            self._test_mode_cb.select()
        else:
            self._test_mode_cb.deselect()

        self._fb_hk_entry.delete(0, "end")
        self._fb_hk_entry.insert(0, self._draft_config.feedback_hotkey)

        if self._draft_config.show_toast:
            self._toast_cb.select()
        else:
            self._toast_cb.deselect()

        if self._draft_config.start_with_windows:
            self._startup_cb.select()
        else:
            self._startup_cb.deselect()

        if self._draft_config.persist_history:
            self._persist_history_cb.select()
        else:
            self._persist_history_cb.deselect()

    def _load_mode_fields(self, mode_name: str) -> None:
        mode = self._draft_config.get_mode(mode_name)
        self._hk_entry.delete(0, "end")
        self._hk_entry.insert(0, mode.hotkey)

        if mode.model and mode.model not in self._model_choices:
            self._model_choices.insert(0, mode.model)
            self._model_combo.configure(values=self._model_choices)
        self._model_combo.set(mode.model)

        self._power_menu.set(_POWER_ID_TO_LABEL.get(mode.power_level, POWER_LEVELS[1][1]))
        self._temp_slider.set(max(0.0, min(1.0, mode.temperature)))
        self._temp_label.configure(text=f"{mode.temperature:.2f}")

        self._prompt_textbox.delete("1.0", "end")
        self._prompt_textbox.insert("1.0", mode.system_prompt)

    def _flush_mode_fields(self, mode_name: str) -> None:
        mode = self._draft_config.get_mode(mode_name)
        mode.hotkey = self._hk_entry.get().strip() or mode.hotkey
        mode.model = self._model_combo.get().strip() or mode.model
        power_label = self._power_menu.get()
        mode.power_level = _POWER_LABEL_TO_ID.get(power_label, "minimal")
        mode.temperature = round(float(self._temp_slider.get()), 2)
        mode.system_prompt = self._prompt_textbox.get("1.0", "end-1c")

    def _load_profile_fields(self, profile_id: str) -> None:
        prof = self._draft_config.get_profile_by_id(profile_id)
        self._current_profile_id = prof.id
        self._profile_menu.set(prof.label)
        self._profile_keywords_entry.delete(0, "end")
        self._profile_keywords_entry.insert(0, ", ".join(prof.keywords))
        self._profile_instruction_box.delete("1.0", "end")
        self._profile_instruction_box.insert("1.0", prof.instruction)
        self._del_profile_btn.configure(state="disabled" if prof.id == "default" else "normal")

    def _flush_profile_fields(self, profile_id: str) -> None:
        prof: ContextProfile = self._draft_config.get_profile_by_id(profile_id)
        raw_kw = self._profile_keywords_entry.get()
        prof.keywords = [k.strip().lower() for k in raw_kw.split(",") if k.strip()]
        prof.instruction = self._profile_instruction_box.get("1.0", "end-1c").strip()

    def _load_provider_ui(self, provider_id: str) -> None:
        pid = normalize_provider_id(provider_id)
        spec = PROVIDER_SPECS[pid]
        help_text = str(spec["key_help"])
        if sys.platform == "win32":
            help_text += " Chiffrée localement avec Windows DPAPI dans config.json."
        else:
            help_text += f" Variable env : {spec['env_var']} (ou stockée en chmod 600 dans config.json)."
        self._api_help_lbl.configure(text=help_text)
        self._model_lbl.configure(text=f"Modèle ({spec['short_label']}) :")

        self._api_key_entry.delete(0, "end")
        self._api_key_entry.insert(0, self._draft_config.get_stored_api_key(pid))

        if pid == "openai_compatible":
            self._base_url_row.pack(fill="x", padx=16, pady=(0, 6), before=self._conn_status)
        else:
            self._base_url_row.pack_forget()

        self._model_choices = preset_models_for_provider(pid)
        mode = self._draft_config.get_mode(self._current_mode_tab)
        if mode.model and mode.model not in self._model_choices:
            self._model_choices.insert(0, mode.model)
        self._model_combo.configure(values=self._model_choices)
        self._model_combo.set(mode.model)

    def _on_provider_changed(self, label: str) -> None:
        new_pid = _PROVIDER_LABEL_TO_ID.get(label, "gemini")
        # Sauvegarde la clé saisie pour l'ancien fournisseur avant de basculer
        old_pid = self._selected_provider_tab
        self._draft_config.set_provider_api_key(old_pid, self._api_key_entry.get().strip())
        self._draft_config.openai_base_url = self._base_url_entry.get().strip() or self._draft_config.openai_base_url
        self._flush_mode_fields(self._current_mode_tab)

        self._selected_provider_tab = new_pid
        self._draft_config.apply_provider_defaults(new_pid, force_models=False)
        self._load_provider_ui(new_pid)
        self._load_mode_fields(self._current_mode_tab)
        self._conn_status.configure(text="", text_color=TEXT_MUTED)
        self._set_status(
            f"Fournisseur basculé vers {get_provider_label(new_pid)} (clique Enregistrer & Appliquer).",
            ACCENT_AMBER,
        )

    def _flush_all_fields(self) -> None:
        self._flush_mode_fields(self._current_mode_tab)
        self._flush_profile_fields(self._current_profile_id)

        self._draft_config.zero_selection_mode = _ZERO_LABEL_TO_ID.get(self._zero_sel_menu.get(), "smart")
        self._draft_config.on_window_left = _LEFT_LABEL_TO_ID.get(self._on_left_menu.get(), "paste_on_return")
        try:
            self._draft_config.zero_selection_max_chars = max(100, int(self._max_chars_entry.get().strip()))
        except ValueError:
            self._draft_config.zero_selection_max_chars = 3000
        self._draft_config.read_browser_url = bool(self._read_url_cb.get())
        self._draft_config.send_window_title_to_ai = bool(self._send_title_cb.get())
        self._draft_config.auto_submit_ai_prompt = bool(self._auto_submit_ai_cb.get())

        raw_dict = self._dict_textbox.get("1.0", "end-1c")
        self._draft_config.personal_dictionary = parse_dictionary_text(raw_dict)

        self._draft_config.active_provider = self._selected_provider_tab
        self._draft_config.set_provider_api_key(self._selected_provider_tab, self._api_key_entry.get().strip())
        self._draft_config.openai_base_url = (
            self._base_url_entry.get().strip() or "https://api.openai.com/v1"
        )
        self._draft_config.test_mode = bool(self._test_mode_cb.get())
        self._draft_config.feedback_hotkey = self._fb_hk_entry.get().strip() or "Ctrl+Shift+F9"
        self._draft_config.show_toast = bool(self._toast_cb.get())
        self._draft_config.start_with_windows = bool(self._startup_cb.get())
        self._draft_config.persist_history = bool(self._persist_history_cb.get())

    def _refresh_status_banner(self) -> None:
        if self.controller.paused:
            self._status_badge.configure(text="● En pause", text_color=TEXT_MUTED)
            self._pause_btn.configure(text="Reprendre")
        else:
            self._status_badge.configure(text="● Prêt", text_color=ACCENT_GREEN)
            self._pause_btn.configure(text="Mettre en pause")

        self._header_subtitle.configure(
            text=f"v{__version__} · {get_provider_label(self.config.active_provider, short=True)}"
        )
        fast = self.config.fast_mode
        ref = self.config.reformulate_mode
        self._home_fast_hk.configure(text=fast.hotkey)
        self._home_fast_meta.configure(
            text=f"{fast.model} · {_POWER_ID_TO_LABEL.get(fast.power_level, fast.power_level)}"
        )
        self._home_ref_hk.configure(text=ref.hotkey)
        self._home_ref_meta.configure(
            text=f"{ref.model} · {_POWER_ID_TO_LABEL.get(ref.power_level, ref.power_level)}"
        )

    def _show_hotkey_warning(self, errors: list[str]) -> None:
        if not errors:
            self._warning_banner.pack_forget()
            return
        self._warning_banner.configure(text="⚠️ Raccourcis : " + " | ".join(errors))
        self._warning_banner.pack(fill="x", before=self._tabs)

    # ─── Événements utilisateur ──────────────────────────────────────────────

    def _on_mode_segment_changed(self, value: str) -> None:
        new_mode = "reformulate" if "Reformulation" in value else "fast"
        if new_mode == self._current_mode_tab:
            return
        self._flush_mode_fields(self._current_mode_tab)
        self._current_mode_tab = new_mode
        self._load_mode_fields(new_mode)
        self._modes_feedback.configure(text="")

    def _on_profile_selected(self, label: str) -> None:
        self._flush_profile_fields(self._current_profile_id)
        for p in self._draft_config.profiles:
            if p.label == label:
                self._load_profile_fields(p.id)
                return

    def _on_add_profile(self) -> None:
        self._flush_profile_fields(self._current_profile_id)
        dialog = ctk.CTkInputDialog(
            text="Nom du nouveau profil (ex. Anglais, Cours, Support Client) :",
            title="Nouveau profil de contexte",
        )
        name = (dialog.get_input() or "").strip()
        if not name:
            return
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "custom"
        existing_ids = {p.id for p in self._draft_config.profiles}
        pid = slug
        counter = 2
        while pid in existing_ids:
            pid = f"{slug}_{counter}"
            counter += 1
        new_prof = ContextProfile(
            id=pid,
            label=name,
            keywords=[],
            instruction=f"Contexte : {name}. Adapte le ton et la clarté en respectant le sens d'origine.",
        )
        # Insère avant le profil par défaut pour que les mots-clés soient testés en priorité.
        insert_idx = max(0, len(self._draft_config.profiles) - 1)
        for i, p in enumerate(self._draft_config.profiles):
            if p.id == "default":
                insert_idx = i
                break
        self._draft_config.profiles.insert(insert_idx, new_prof)
        self._refresh_profile_menus()
        self._load_profile_fields(pid)
        self._set_status(f"Profil '{name}' ajouté (clique Enregistrer & Appliquer).", ACCENT_AMBER)

    def _on_delete_profile(self) -> None:
        if self._current_profile_id == "default":
            return
        removed = self._draft_config.get_profile_by_id(self._current_profile_id)
        self._draft_config.profiles = [
            p for p in self._draft_config.profiles if p.id != self._current_profile_id
        ]
        self._refresh_profile_menus()
        next_id = self._draft_config.profiles[0].id if self._draft_config.profiles else "default"
        self._load_profile_fields(next_id)
        self._set_status(f"Profil '{removed.label}' supprimé (clique Enregistrer & Appliquer).", ACCENT_AMBER)

    def _on_reset_profiles(self) -> None:
        self._draft_config.profiles = default_profiles()
        self._refresh_profile_menus()
        self._load_profile_fields(self._draft_config.profiles[0].id)
        self._set_status("Profils par défaut restaurés (clique Enregistrer & Appliquer).", ACCENT_AMBER)

    def _on_clear_history(self) -> None:
        self.controller.clear_history()
        self._set_status("Historique effacé.", ACCENT_GREEN)

    def _on_temp_changed(self, val: float) -> None:
        self._temp_label.configure(text=f"{val:.2f}")

    def _on_sandbox_view_changed(self, value: str) -> None:
        if not self._last_sandbox_corrected:
            return
        self._render_sandbox_output(self._last_sandbox_original, self._last_sandbox_corrected)

    def _render_sandbox_output(self, original: str, corrected: str) -> None:
        self._last_sandbox_original = original
        self._last_sandbox_corrected = corrected
        mode = self._sandbox_view_toggle.get()
        if mode == "Diff coloré":
            render_diff_into_textbox(self._sandbox_output._textbox, original, corrected)
        else:
            self._sandbox_output._textbox.configure(state="normal")
            self._sandbox_output.delete("1.0", "end")
            self._sandbox_output.insert("1.0", corrected)

    def _on_reset_current_prompt(self) -> None:
        default_prompt = (
            DEFAULT_REFORMULATE_PROMPT if self._current_mode_tab == "reformulate" else DEFAULT_FAST_PROMPT
        )
        self._prompt_textbox.delete("1.0", "end")
        self._prompt_textbox.insert("1.0", default_prompt)
        self._set_status("Prompt v0.2 par défaut restauré (pense à enregistrer).", ACCENT_AMBER)

    def _on_preview_prompt(self) -> None:
        self._flush_all_fields()
        mode = self._draft_config.get_mode(self._current_mode_tab)
        profile = self._draft_config.get_profile_by_id(self._current_profile_id)
        rendered = render_system_prompt(
            mode_cfg=mode,
            profile=profile,
            personal_dictionary=self._draft_config.personal_dictionary,
            app_name="chrome.exe",
            window_title="Instagram • Direct - Google Chrome" if profile.id == "chat" else "Fenêtre exemple",
            url="https://www.instagram.com/direct/" if profile.id == "chat" else "",
            include_window_title=self._draft_config.send_window_title_to_ai,
        )

        win = ctk.CTkToplevel(self.root)
        win.title(f"Aperçu du prompt final — {mode.label}")
        win.geometry("700x480")
        win.transient(self.root)
        win.grab_set()

        ctk.CTkLabel(
            win,
            text=f"Modèle : {mode.model} · Puissance : {_POWER_ID_TO_LABEL.get(mode.power_level, mode.power_level)} · Temp : {mode.temperature:.2f}",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=ACCENT_BLUE,
        ).pack(anchor="w", padx=16, pady=(12, 6))

        box = ctk.CTkTextbox(win, font=ctk.CTkFont(family=MONO_FONT, size=12))
        box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        box.insert("1.0", rendered + "\n\n--- Message utilisateur encapsulé ---\n<texte>\n[ton texte ici]\n</texte>")
        box.configure(state="disabled")

        ctk.CTkButton(win, text="Fermer", width=110, command=win.destroy).pack(pady=(0, 12))

    def _start_hotkey_capture(self) -> None:
        if self._recording_hotkey_for is not None:
            return
        self._recording_hotkey_for = self._current_mode_tab
        # Suspend les raccourcis globaux pour ne pas déclencher une correction pendant la capture !
        self.controller.suspend_hotkeys()
        self._hk_record_btn.configure(text="Appuie…", fg_color=ACCENT_AMBER, text_color="#18181B")
        self._hk_hint.configure(text="Appuie sur ta combinaison ou F1–F12 / Pause (Échap = annuler)", text_color=ACCENT_AMBER)
        self.root.bind("<KeyPress>", self._on_hotkey_key_press)

    def _on_hotkey_key_press(self, event: tk.Event) -> None:
        if self._recording_hotkey_for is None:
            return
        keysym = event.keysym
        low = keysym.lower()

        if low == "escape":
            self._finish_hotkey_capture(None)
            return
        if low in (
            "control_l",
            "control_r",
            "shift_l",
            "shift_r",
            "alt_l",
            "alt_r",
            "win_l",
            "win_r",
            "super_l",
            "super_r",
            "meta_l",
            "meta_r",
            "num_lock",
            "caps_lock",
            "scroll_lock",
        ):
            return

        # FIX v0.2 : lit les VRAIS modificateurs Win32 (immunisé contre le bit NumLock 0x0008 de Tkinter !)
        parts = get_live_modifiers() if sys.platform == "win32" else []
        if not parts and sys.platform != "win32":
            state = int(event.state)
            if state & 0x0004:
                parts.append("Ctrl")
            if state & 0x0008:
                parts.append("Alt")
            if state & 0x0001:
                parts.append("Shift")

        key_name = _TK_KEYSYM_MAP.get(low)
        if not key_name:
            if len(keysym) == 1 and keysym.isalnum():
                key_name = keysym.upper()
            elif low.startswith("f") and low[1:].isdigit():
                key_name = keysym.upper()
            else:
                key_name = keysym.upper()

        candidate = "+".join(parts + [key_name]) if parts else key_name
        try:
            parse_hotkey(candidate)
        except ValueError as exc:
            self._hk_hint.configure(text=str(exc), text_color=ACCENT_RED)
            return

        self._finish_hotkey_capture(candidate)

    def _start_feedback_hotkey_capture(self) -> None:
        if self._recording_hotkey_for is not None:
            return
        self._recording_hotkey_for = "feedback"
        self.controller.suspend_hotkeys()
        self._fb_hk_btn.configure(text="Appuie…", fg_color=ACCENT_AMBER, text_color="#18181B")
        self.root.bind("<KeyPress>", self._on_hotkey_key_press)

    def _finish_hotkey_capture(self, candidate: Optional[str]) -> None:
        target = self._recording_hotkey_for
        self.root.unbind("<KeyPress>")
        self._recording_hotkey_for = None
        self._hk_record_btn.configure(text="🎙️ Capturer", fg_color="#27272A", text_color="#F4F4F5")
        self._fb_hk_btn.configure(text="🎙️ Capturer", fg_color="#27272A", text_color="#F4F4F5")
        errs = self.controller.resume_hotkeys()
        if errs:
            self._show_hotkey_warning(errs)
        if candidate:
            if target == "feedback":
                self._fb_hk_entry.delete(0, "end")
                self._fb_hk_entry.insert(0, candidate)
            else:
                self._hk_entry.delete(0, "end")
                self._hk_entry.insert(0, candidate)
                self._hk_hint.configure(text=f"Capturé : {candidate} (clique Enregistrer)", text_color=ACCENT_GREEN)
            self._set_status(f"Raccourci capturé : {candidate} (pense à enregistrer).", ACCENT_AMBER)
        else:
            self._hk_hint.configure(text="Ex: Ctrl+Shift+Space ou F8 / Pause", text_color=TEXT_MUTED)

    def _on_save_and_apply(self) -> None:
        if self._recording_hotkey_for is not None:
            self._finish_hotkey_capture(None)
        self._flush_all_fields()

        hk_checks = [
            ("Correction Rapide", self._draft_config.fast_mode.hotkey),
            ("Reformulation Soignée", self._draft_config.reformulate_mode.hotkey),
        ]
        if self._draft_config.test_mode and self._draft_config.feedback_hotkey:
            hk_checks.append(("Fenêtre Retour Test", self._draft_config.feedback_hotkey))

        for label, hk in hk_checks:
            try:
                parse_hotkey(hk)
            except ValueError as exc:
                self._set_status(f"{label} : {exc}", ACCENT_RED)
                return

        if self._draft_config.start_with_windows != self.config.start_with_windows:
            set_autostart(self._draft_config.start_with_windows)

        self.config = copy.deepcopy(self._draft_config)
        self.tray.set_test_mode(self.config.test_mode)
        errors = self.controller.apply_config(self.config, persist=True)
        self._refresh_status_banner()
        self._show_hotkey_warning(errors)
        if self._debug_tab is not None:
            self._debug_tab.refresh()

        if errors:
            self._set_status("Enregistré (voir bandeau en haut).", ACCENT_AMBER)
        else:
            self._set_status("Paramètres enregistrés et appliqués ✅", ACCENT_GREEN)
            self.toast.show("Paramètres enregistrés", "success", 1800)

    def _on_toggle_pause(self) -> None:
        self.controller.set_paused(not self.controller.paused)
        self._refresh_status_banner()

    def _on_refresh_models(self) -> None:
        self._flush_all_fields()
        pid = self._draft_config.active_provider
        self._refresh_models_btn.configure(state="disabled", text="Chargement…")
        self.controller.list_models_async(
            on_done=lambda models: self.ui_queue.put(("models_loaded", models)),
            on_error=lambda err: self.ui_queue.put(("models_error", err)),
            provider=pid,
            api_key=self._draft_config.get_effective_api_key(pid),
            base_url=self._draft_config.openai_base_url,
        )

    def _toggle_api_key_visibility(self) -> None:
        self._show_api_key = not self._show_api_key
        self._api_key_entry.configure(show="" if self._show_api_key else "•")
        self._reveal_btn.configure(text="🙈 Masquer" if self._show_api_key else "👁️ Afficher")

    def _on_test_connection(self) -> None:
        self._flush_all_fields()
        pid = self._draft_config.active_provider
        draft_key = self._draft_config.get_effective_api_key(pid)
        self._test_conn_btn.configure(state="disabled", text="Test en cours…")
        self._conn_status.configure(
            text=f"Connexion à {get_provider_label(pid)}…",
            text_color=ACCENT_BLUE,
        )

        def _done(ok: bool, msg: str) -> None:
            self.ui_queue.put(("conn_result", (ok, msg)))

        self.controller.test_connection_async(
            _done,
            api_key=draft_key,
            provider=pid,
            base_url=self._draft_config.openai_base_url,
            model=self._draft_config.fast_mode.model,
        )

    def _export_reports_action(self):
        paths = self.controller.export_debug_reports()
        self.toast.show(f"Rapport exporté : {paths[0].name}", "success", 2800)
        return paths

    def open_feedback_dialog(
        self,
        source: str = "ui",
        snapshot: Optional[dict] = None,
        linked_trace_id: str = "",
    ) -> None:
        if self._feedback_dialog is not None:
            try:
                if self._feedback_dialog.winfo_exists():
                    self._feedback_dialog.lift()
                    self._feedback_dialog.focus_force()
                    return
            except Exception:
                pass

        snap = snapshot if isinstance(snapshot, dict) else self.controller.capture_feedback_context(source=source)

        def _on_submitted(report, paths) -> None:
            if self._debug_tab is not None:
                self._debug_tab.refresh()
            self._set_status(f"Retour test enregistré → {paths[0].name}", ACCENT_GREEN)
            self.toast.show(f"Retour enregistré ({paths[0].name})", "success", 2400)

        self._feedback_dialog = FeedbackDialog(
            master=self.root,
            controller=self.controller,
            active_window_snapshot=snap,
            linked_trace_id=linked_trace_id,
            ico_path=self._ico_path,
            on_open_main=self.show_window,
            on_submitted=_on_submitted,
        )

    def _run_sandbox(self, mode_name: str) -> None:
        # FIX v0.2 : ne modifie PAS self.config sans que l'utilisateur ait cliqué Enregistrer !
        self._flush_all_fields()
        temp_cfg = copy.deepcopy(self._draft_config)
        text = self._sandbox_input.get("1.0", "end-1c")
        selected_label = self._sandbox_profile_menu.get()
        profile_id = "default"
        for p in temp_cfg.profiles:
            if p.label == selected_label:
                profile_id = p.id
                break

        self._sandbox_fast_btn.configure(state="disabled")
        self._sandbox_ref_btn.configure(state="disabled")
        self._sandbox_stats.configure(text="Appel à Gemini en cours…", text_color=ACCENT_BLUE)

        def _worker() -> None:
            try:
                res = self.controller.run_sandbox_test(text, mode_name, profile_id, config_override=temp_cfg)
                self.ui_queue.put(("sandbox_ok", (text, res)))
            except Exception as exc:
                self.ui_queue.put(("sandbox_error", str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def _copy_to_clipboard(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.toast.show("Copié dans le presse-papier", "info", 1500)

    def _open_config_folder(self) -> None:
        folder = get_config_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(folder))
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def _open_log_file(self) -> None:
        log_path = get_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if not log_path.exists():
            log_path.write_text("", encoding="utf-8")
        if sys.platform == "win32":
            os.startfile(str(log_path))
        else:
            subprocess.Popen(["xdg-open", str(log_path)])

    def _on_trigger_update(self) -> None:
        status = get_install_status()
        ok, msg = launch_updater()
        color = ACCENT_GREEN if ok else ACCENT_AMBER
        if ok and status.get("update_available"):
            msg = f"Nouvelle version {status['source_version']} détectée — {msg}"
        self._set_status(msg, color)
        self.toast.show(msg, "info" if ok else "warning", 3200)

    # ─── Boucle d'événements inter-threads ───────────────────────────────────

    def _poll_queue(self) -> None:
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                self._handle_ui_event(kind, payload)
        except queue.Empty:
            pass
        self.root.after(50, self._poll_queue)

    def _handle_ui_event(self, kind: str, payload: object) -> None:
        if kind == "toast" and isinstance(payload, tuple):
            msg, level = payload
            self.toast.show(str(msg), str(level))
        elif kind == "tray_state":
            self.tray.set_state(str(payload))
        elif kind == "hotkey_status" and isinstance(payload, list):
            self._show_hotkey_warning(payload)
        elif kind == "history_updated":
            self._refresh_history_view()
        elif kind == "trace_recorded":
            if self._debug_tab is not None:
                self._debug_tab.refresh()
        elif kind == "open_feedback":
            snap = payload if isinstance(payload, dict) else None
            self.open_feedback_dialog(source="tray", snapshot=snap)
        elif kind == "export_report":
            paths = self._export_reports_action()
            self._set_status(f"Rapport exporté : {paths[0].name}", ACCENT_GREEN)
        elif kind == "open_window":
            self.show_window()
        elif kind == "toggle_pause":
            self._on_toggle_pause()
        elif kind == "quit_app":
            self.quit_app()
        elif kind == "models_loaded" and isinstance(payload, list):
            self._refresh_models_btn.configure(state="normal", text="🔄 Charger les modèles API")
            if payload:
                current = self._model_combo.get().strip()
                merged = list(payload)
                for p in preset_models_for_provider(self._draft_config.active_provider):
                    if p not in merged:
                        merged.append(p)
                self._model_choices = merged
                self._model_combo.configure(values=merged)
                if current:
                    self._model_combo.set(current)
                self._set_status(f"{len(payload)} modèles chargés ✅", ACCENT_GREEN)
            else:
                self._set_status("Aucun modèle texte trouvé.", ACCENT_AMBER)
        elif kind == "models_error":
            self._refresh_models_btn.configure(state="normal", text="🔄 Charger les modèles API")
            self._set_status(f"Erreur modèles : {str(payload)[:80]}", ACCENT_RED)
        elif kind == "conn_result" and isinstance(payload, tuple):
            ok, msg = payload
            self._test_conn_btn.configure(state="normal", text="🔌 Tester la connexion")
            self._conn_status.configure(text=msg, text_color=ACCENT_GREEN if ok else ACCENT_RED)
        elif kind == "sandbox_ok" and isinstance(payload, tuple):
            original_text, res = payload
            self._sandbox_fast_btn.configure(state="normal")
            self._sandbox_ref_btn.configure(state="normal")
            self._render_sandbox_output(original_text, res.text)
            hist = self.controller.get_history_snapshot()
            if hist:
                self._last_sandbox_trace_id = hist[0].trace_id
            tok = f"{res.input_tokens}→{res.output_tokens} tok"
            if res.thought_tokens:
                tok += f" (+{res.thought_tokens} réf.)"
            note = f" · {res.fallback_note}" if res.fallback_note else ""
            self._sandbox_stats.configure(
                text=f"{res.model} · {res.latency_ms} ms · {tok}{note}",
                text_color=ACCENT_GREEN,
            )
        elif kind == "sandbox_error":
            self._sandbox_fast_btn.configure(state="normal")
            self._sandbox_ref_btn.configure(state="normal")
            self._sandbox_stats.configure(text=f"Erreur : {str(payload)[:100]}", text_color=ACCENT_RED)

    # ─── Cycle de vie ────────────────────────────────────────────────────────

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_to_tray(self) -> None:
        if self._recording_hotkey_for is not None:
            self._finish_hotkey_capture(None)
        if self._enable_tray:
            self.root.withdraw()
            if self.config.show_toast:
                self.toast.show("Tuxthographe continue en arrière-plan", "info", 1800)
        else:
            self.quit_app()

    def quit_app(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._recording_hotkey_for is not None:
            try:
                self.root.unbind("<KeyPress>")
            except Exception:
                pass
            self._recording_hotkey_for = None
        self.controller.stop_hotkeys()
        self.tray.stop()
        self.toast.destroy()
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()
