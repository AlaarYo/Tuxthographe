"""Interface graphique CustomTkinter sobre, professionnelle et accessible (WCAG) pour Tuxthographe."""

from __future__ import annotations

import copy
import difflib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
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
    export_portable_config,
    get_autostart,
    get_config_path,
    import_portable_config,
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
from tuxthographe.theme import (
    DARK_PALETTE,
    THEME_MODES,
    TOAST_DURATION_CHOICES,
    UI_SCALE_CHOICES,
    ThemePalette,
    resolve_theme_palette,
)
from tuxthographe.toast import StatusToast
from tuxthographe.tray_icon import TrayManager
from tuxthographe.updater import (
    GitHubUpdateChecker,
    UpdateCheckResult,
    get_install_status,
    launch_updater,
)

parse_hotkey = platform_ops.parse_hotkey
get_live_modifiers = platform_ops.get_live_modifiers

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

_NAV_ITEMS: list[tuple[str, str, str]] = [
    ("home", "Accueil", "Ctrl+1"),
    ("modes", "Modes & Prompts", "Ctrl+2"),
    ("context", "Contextes", "Ctrl+3"),
    ("history", "Historique", "Ctrl+4"),
    ("debug", "Diagnostic", "Ctrl+5"),
    ("settings", "Paramètres", "Ctrl+6"),
]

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


class TuxthographeApp:
    """Fenêtre principale des réglages, du bac à sable, de l'historique et du diagnostic."""

    def __init__(
        self,
        config: AppConfig,
        controller: TuxthographeController,
        ui_queue: "queue.Queue[tuple[str, object]]",
        start_minimized: bool = False,
        enable_tray: bool = True,
        crash_guard: Optional[object] = None,
    ) -> None:
        self.config = config
        self._draft_config = copy.deepcopy(config)
        self.controller = controller
        self.ui_queue = ui_queue
        self._start_minimized = start_minimized
        self._enable_tray = enable_tray
        self._crash_guard = crash_guard
        self._update_cancel_event = threading.Event()
        self._available_update: Optional[UpdateCheckResult] = None
        self._destroyed = False

        self._palette: ThemePalette = resolve_theme_palette(config.theme_mode)
        ctk.set_appearance_mode("light" if self._palette.is_light else "dark")
        ctk.set_default_color_theme("blue")
        try:
            ctk.set_widget_scaling(float(config.ui_scale))
        except Exception:
            pass

        self._model_choices = preset_models_for_provider(config.active_provider)
        self._active_page = "home"
        self._current_mode_tab = "fast"
        self._current_profile_id = config.profiles[0].id if config.profiles else "default"
        self._recording_hotkey_for: Optional[str] = None
        self._show_api_key = False
        self._last_sandbox_original = ""
        self._last_sandbox_corrected = ""
        self._last_sandbox_trace_id = ""
        self._history_filter_mode = "Tous"
        self._dirty = False
        self._suppress_dirty = True
        self._feedback_dialog: Optional[FeedbackDialog] = None
        self._debug_tab: Optional[DebugReportsTab] = None
        self._selected_provider_tab = normalize_provider_id(config.active_provider)
        self._last_status_msg = "Prêt."
        self._last_status_kind = "muted"

        self._ico_path = Path(__file__).resolve().parent.parent / "assets" / "tux_professor.ico"
        if sys.platform == "win32" and not self._ico_path.exists():
            try:
                save_tux_ico(self._ico_path)
            except Exception:
                pass

        self.root = ctk.CTk()
        if self._start_minimized:
            self.root.withdraw()

        os_label = "Windows" if sys.platform == "win32" else "Linux"
        self.root.title(f"Tuxthographe {__version__} — {os_label}")
        self.root.geometry("1040x740")
        self.root.minsize(860, 620)
        self.root.configure(fg_color=self._palette.window_bg)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        _apply_window_icon(self.root, self._ico_path)
        if self._crash_guard is not None and hasattr(self._crash_guard, "attach_tk"):
            try:
                self._crash_guard.attach_tk(self.root)
            except Exception:
                pass

        tux_img = create_tux_icon(state="ready", size=96, show_status_dot=False)
        self._header_logo = ctk.CTkImage(light_image=tux_img, dark_image=tux_img, size=(30, 30))

        self._draft_config.start_with_windows = get_autostart()
        self.config.start_with_windows = self._draft_config.start_with_windows

        self.toast = StatusToast(
            self.root,
            palette=self._palette,
            ui_scale=self.config.ui_scale,
            duration_scale=self.config.toast_duration_scale,
        )
        self.tray = TrayManager(
            self.ui_queue,
            lambda: self.controller.paused,
            test_mode=self.config.test_mode,
            on_before_feedback=lambda: self.controller.capture_feedback_context(source="tray"),
        )

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._nav_indicators: dict[str, ctk.CTkFrame] = {}
        self._pages: dict[str, ctk.CTkScrollableFrame] = {}

        self._build_shell()
        self._load_all_fields()
        self._refresh_status_banner()
        self._refresh_history_view()
        self._update_footer_stats()
        self._bind_shortcuts()
        self._select_page(self._active_page)
        self._set_dirty(False)
        self._suppress_dirty = False

        if self._enable_tray:
            tray_ok = self.tray.start()
            if not tray_ok and self._start_minimized:
                self.root.deiconify()
                self._set_status("Zone de notification indisponible — fenêtre maintenue ouverte.", "warning")

        hk_errors = self.controller.start_hotkeys()
        if hk_errors:
            self._show_hotkey_warning(hk_errors)

        self.root.after(50, self._poll_queue)
        if self._crash_guard is not None and hasattr(self._crash_guard, "load_pending_crash"):
            self.root.after(700, self._check_pending_crash_subtle)
        if self.config.auto_check_updates and getattr(self.controller, "_is_real_ops", False):
            checker = GitHubUpdateChecker(
                interval_hours=int(getattr(self.config, "update_check_interval_hours", 0)),
                network_probe=getattr(self.controller, "network_probe", None),
            )
            checker.schedule_startup_check(
                delay_s=5.0,
                current_version=__version__,
                ignored_version=str(getattr(self.config, "ignored_update_version", "") or ""),
                allow_prerelease=bool(getattr(self.config, "include_prerelease_updates", False)),
                on_result=lambda res: self.ui_queue.put(("update_available", res)) if res.update_available else None,
                cancel_event=self._update_cancel_event,
            )

    def _check_pending_crash_subtle(self) -> None:
        """Notification discrète (sans modale bloquante) si un crash récent est enregistré."""
        if self._destroyed or self._crash_guard is None:
            return
        try:
            pending = self._crash_guard.load_pending_crash()
        except Exception:
            return
        if not pending:
            return
        msg = "Une erreur inattendue a été enregistrée lors de la dernière session (rapport anonyme prêt)."
        self._set_status(msg, "warning")
        if self.config.show_toast:
            self.toast.show(msg, "warning", 5000)

    # ─── Utilitaires style & dirty tracking ──────────────────────────────────

    def _font(self, size: int = 12, weight: str = "normal", mono: bool = False) -> ctk.CTkFont:
        return ctk.CTkFont(family=MONO_FONT if mono else UI_FONT, size=size, weight=weight)

    def _card(self, parent: tk.Misc) -> ctk.CTkFrame:
        p = self._palette
        return ctk.CTkFrame(
            parent,
            fg_color=p.surface,
            border_width=p.border_width,
            border_color=p.border,
            corner_radius=10,
        )

    def _opt_menu_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.btn_secondary_bg,
            "button_color": p.btn_secondary_bg,
            "button_hover_color": p.btn_secondary_hover,
            "text_color": p.btn_secondary_text,
            "dropdown_fg_color": p.surface,
            "dropdown_hover_color": p.surface_hover,
            "dropdown_text_color": p.text_primary,
        }

    def _sec_btn_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.btn_secondary_bg,
            "hover_color": p.btn_secondary_hover,
            "text_color": p.btn_secondary_text,
            "border_width": 1 if p.border_width == 2 else 0,
            "border_color": p.border,
        }

    def _prim_btn_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.accent,
            "hover_color": p.accent_hover,
            "text_color": p.text_on_accent,
        }

    def _cb_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "text_color": p.text_primary,
            "fg_color": p.accent,
            "hover_color": p.accent_hover,
            "border_color": p.border_strong,
            "checkmark_color": p.text_on_accent,
        }

    def _entry_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.input_bg,
            "text_color": p.text_primary,
            "border_color": p.border_strong if p.border_width == 2 else p.border,
            "border_width": p.border_width,
        }

    def _textbox_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.input_bg,
            "text_color": p.text_primary,
            "border_color": p.border_strong if p.border_width == 2 else p.border,
            "border_width": p.border_width,
        }

    def _seg_kwargs(self) -> dict[str, object]:
        p = self._palette
        return {
            "fg_color": p.surface_alt,
            "selected_color": p.accent,
            "selected_hover_color": p.accent_hover,
            "unselected_color": p.btn_secondary_bg,
            "unselected_hover_color": p.btn_secondary_hover,
            "text_color": p.text_primary,
        }

    def _status_color(self, kind: str) -> str:
        p = self._palette
        if kind == "success":
            return p.success_text
        if kind == "warning":
            return p.warning_text
        if kind == "error":
            return p.danger_text
        if kind == "accent":
            return p.accent_text
        return p.text_muted

    def _set_status(self, message: str, color_or_kind: str = "muted") -> None:
        self._last_status_msg = message
        if color_or_kind in ("muted", "success", "warning", "error", "accent"):
            self._last_status_kind = color_or_kind
            color = self._status_color(color_or_kind)
        else:
            color = color_or_kind
        self._global_status.configure(text=message, text_color=color)
        if hasattr(self, "_modes_feedback"):
            self._modes_feedback.configure(text=message, text_color=color)

    def _mark_dirty(self, *_args) -> None:
        if self._suppress_dirty:
            return
        self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = bool(dirty)
        p = self._palette
        if hasattr(self, "_dirty_badge"):
            if self._dirty:
                self._dirty_badge.configure(
                    text="Modifications non enregistrées",
                    text_color=p.warning_text,
                )
                self._dirty_badge.pack(side="left", padx=(10, 0))
                self._revert_btn.pack(side="right", padx=(0, 8))
            else:
                self._dirty_badge.pack_forget()
                self._revert_btn.pack_forget()

    def _is_accessible_diff(self) -> bool:
        return bool(self._draft_config.accessible_diff_markers or self._palette.name == "high_contrast")

    def _needs_api_key(self) -> bool:
        pid = normalize_provider_id(self.config.active_provider)
        if pid == "openai_compatible":
            url = (self.config.openai_base_url or "").lower()
            if any(h in url for h in ("127.0.0.1", "localhost", "192.168.", "10.")):
                return False
            return False
        return not bool(self.config.get_effective_api_key(pid))

    # ─── Construction du shell (Sidebar + Pages + Barre inférieure) ──────────

    def _build_shell(self) -> None:
        p = self._palette
        self._root_container = ctk.CTkFrame(self.root, fg_color=p.window_bg, corner_radius=0)
        self._root_container.pack(fill="both", expand=True)

        # Barre inférieure globale (packée d'abord pour rester toujours visible)
        footer = ctk.CTkFrame(
            self._root_container,
            fg_color=p.sidebar_bg,
            corner_radius=0,
            height=48,
            border_width=1,
            border_color=p.border,
        )
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        left_footer = ctk.CTkFrame(footer, fg_color="transparent")
        left_footer.pack(side="left", padx=16, fill="y")

        self._global_status = ctk.CTkLabel(
            left_footer,
            text=self._last_status_msg,
            font=self._font(12),
            text_color=self._status_color(self._last_status_kind),
            anchor="w",
        )
        self._global_status.pack(side="left")

        self._dirty_badge = ctk.CTkLabel(
            left_footer,
            text="Modifications non enregistrées",
            font=self._font(11, "bold"),
            text_color=p.warning_text,
        )

        right_footer = ctk.CTkFrame(footer, fg_color="transparent")
        right_footer.pack(side="right", padx=14, fill="y")

        self._save_btn = ctk.CTkButton(
            right_footer,
            text="Enregistrer",
            width=126,
            height=32,
            font=self._font(12, "bold"),
            command=self._on_save_and_apply,
            **self._prim_btn_kwargs(),
        )
        self._save_btn.pack(side="right", pady=8)

        self._revert_btn = ctk.CTkButton(
            right_footer,
            text="Annuler",
            width=88,
            height=32,
            font=self._font(12),
            command=self._on_revert_draft,
            **self._sec_btn_kwargs(),
        )

        self._footer_stats = ctk.CTkLabel(
            right_footer,
            text="",
            font=self._font(11),
            text_color=p.text_muted,
            anchor="e",
        )
        self._footer_stats.pack(side="right", padx=(0, 14))

        # Zone principale : Sidebar gauche + Contenu droit
        middle = ctk.CTkFrame(self._root_container, fg_color=p.window_bg, corner_radius=0)
        middle.pack(fill="both", expand=True)

        sidebar = ctk.CTkFrame(
            middle,
            fg_color=p.sidebar_bg,
            corner_radius=0,
            width=212,
            border_width=1,
            border_color=p.border,
        )
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(16, 14))
        ctk.CTkLabel(brand, image=self._header_logo, text="").pack(side="left", padx=(0, 10))
        brand_txt = ctk.CTkFrame(brand, fg_color="transparent")
        brand_txt.pack(side="left", fill="x")
        ctk.CTkLabel(
            brand_txt,
            text="Tuxthographe",
            font=self._font(15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(anchor="w")
        self._header_subtitle = ctk.CTkLabel(
            brand_txt,
            text=f"v{__version__} · {get_provider_label(self.config.active_provider, short=True)}",
            font=self._font(11),
            text_color=p.text_muted,
            anchor="w",
        )
        self._header_subtitle.pack(anchor="w")

        nav_sep = ctk.CTkFrame(sidebar, fg_color=p.border, height=1)
        nav_sep.pack(fill="x", padx=14, pady=(0, 10))

        self._nav_buttons.clear()
        self._nav_indicators.clear()
        for page_id, label, _shortcut in _NAV_ITEMS:
            row = ctk.CTkFrame(sidebar, fg_color="transparent", height=38)
            row.pack(fill="x", padx=10, pady=2)
            row.pack_propagate(False)

            ind = ctk.CTkFrame(row, fg_color="transparent", width=4, corner_radius=2)
            ind.pack(side="left", fill="y", pady=4)

            btn = ctk.CTkButton(
                row,
                text=label,
                anchor="w",
                height=34,
                corner_radius=8,
                font=self._font(13),
                fg_color="transparent",
                hover_color=p.nav_hover_bg,
                text_color=p.nav_inactive_text,
                command=lambda pid=page_id: self._select_page(pid),
            )
            btn.pack(side="left", fill="both", expand=True, padx=(4, 0))
            self._nav_indicators[page_id] = ind
            self._nav_buttons[page_id] = btn

        # Bas de sidebar : statut, pause, retour test (si actif), aide raccourcis
        sb_bottom = ctk.CTkFrame(sidebar, fg_color="transparent")
        sb_bottom.pack(side="bottom", fill="x", padx=14, pady=14)

        sep2 = ctk.CTkFrame(sb_bottom, fg_color=p.border, height=1)
        sep2.pack(fill="x", pady=(0, 10))

        self._status_badge = ctk.CTkLabel(
            sb_bottom,
            text="✓ Prêt",
            font=self._font(12, "bold"),
            text_color=p.success_text,
            anchor="w",
        )
        self._status_badge.pack(fill="x", pady=(0, 8))

        self._pause_btn = ctk.CTkButton(
            sb_bottom,
            text="Mettre en pause",
            height=32,
            font=self._font(12),
            command=self._on_toggle_pause,
            **self._sec_btn_kwargs(),
        )
        self._pause_btn.pack(fill="x", pady=(0, 6))

        self._feedback_btn = ctk.CTkButton(
            sb_bottom,
            text="Retour rapide",
            height=32,
            font=self._font(12),
            command=lambda: self.open_feedback_dialog(source="ui"),
            **self._sec_btn_kwargs(),
        )
        if self.config.test_mode:
            self._feedback_btn.pack(fill="x", pady=(0, 6))

        ctk.CTkButton(
            sb_bottom,
            text="Raccourcis (F1)",
            height=28,
            font=self._font(11),
            fg_color="transparent",
            hover_color=p.nav_hover_bg,
            text_color=p.text_muted,
            anchor="w",
            command=self._on_open_shortcuts_help,
        ).pack(fill="x")

        ctk.CTkButton(
            sb_bottom,
            text="À propos & Crédits",
            height=28,
            font=self._font(11),
            fg_color="transparent",
            hover_color=p.nav_hover_bg,
            text_color=p.text_muted,
            anchor="w",
            command=self._on_open_about_dialog,
        ).pack(fill="x")

        # Conteneur droit : bandeau d'alerte + pages scrollables
        content_wrap = ctk.CTkFrame(middle, fg_color=p.window_bg, corner_radius=0)
        content_wrap.pack(side="left", fill="both", expand=True)

        self._warning_banner = ctk.CTkLabel(
            content_wrap,
            text="",
            fg_color=p.warning_bg,
            text_color=p.warning_text,
            font=self._font(12),
            padx=18,
            pady=8,
            anchor="w",
            justify="left",
            wraplength=760,
        )

        self._page_host = ctk.CTkFrame(content_wrap, fg_color=p.window_bg, corner_radius=0)
        self._page_host.pack(fill="both", expand=True)

        self._pages.clear()
        for page_id, _label, _shortcut in _NAV_ITEMS:
            frame = ctk.CTkScrollableFrame(
                self._page_host,
                fg_color=p.window_bg,
                corner_radius=0,
            )
            self._pages[page_id] = frame

        self._build_home_page(self._pages["home"])
        self._build_modes_page(self._pages["modes"])
        self._build_context_page(self._pages["context"])
        self._build_history_page(self._pages["history"])
        self._debug_tab = DebugReportsTab(
            parent=self._pages["debug"],
            controller=self.controller,
            on_new_feedback=lambda tid: self.open_feedback_dialog(source="ui", linked_trace_id=tid),
            on_export_reports=self._export_reports_action,
            on_copy_text=self._copy_to_clipboard,
            on_status=self._set_status,
            palette=self._palette,
        )
        self._build_settings_page(self._pages["settings"])

    def _page_title(self, parent: tk.Misc, title: str, subtitle: str = "") -> None:
        p = self._palette
        hdr = ctk.CTkFrame(parent, fg_color="transparent")
        hdr.pack(fill="x", padx=12, pady=(8, 12))
        ctk.CTkLabel(
            hdr,
            text=title,
            font=self._font(20, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(anchor="w")
        if subtitle:
            ctk.CTkLabel(
                hdr,
                text=subtitle,
                font=self._font(12),
                text_color=p.text_muted,
                anchor="w",
            ).pack(anchor="w", pady=(2, 0))

    def _select_page(self, page_id: str) -> None:
        if page_id not in self._pages:
            return
        self._active_page = page_id
        p = self._palette
        for pid, frame in self._pages.items():
            if pid == page_id:
                frame.pack(fill="both", expand=True, padx=10, pady=6)
                self._nav_buttons[pid].configure(
                    fg_color=p.nav_active_bg,
                    text_color=p.nav_active_text,
                    font=self._font(13, "bold"),
                )
                self._nav_indicators[pid].configure(fg_color=p.accent)
            else:
                frame.pack_forget()
                self._nav_buttons[pid].configure(
                    fg_color="transparent",
                    text_color=p.nav_inactive_text,
                    font=self._font(13),
                )
                self._nav_indicators[pid].configure(fg_color="transparent")
        if page_id == "debug" and self._debug_tab is not None:
            self._debug_tab.refresh()
        elif page_id == "history":
            self._refresh_history_view()
        elif page_id == "home":
            self._refresh_undo_button()

    def _rebuild_for_theme(self, theme_mode: str, ui_scale: float) -> None:
        """Reconstruit l'interface en direct lors d'un changement de thème ou d'échelle UI."""
        self._flush_all_fields()
        saved_draft = copy.deepcopy(self._draft_config)
        saved_page = self._active_page
        saved_mode = self._current_mode_tab
        saved_profile = self._current_profile_id
        saved_dirty = self._dirty
        saved_sandbox_in = self._sandbox_input.get("1.0", "end-1c") if hasattr(self, "_sandbox_input") else ""
        saved_search = self._history_search_entry.get() if hasattr(self, "_history_search_entry") else ""

        self._palette = resolve_theme_palette(theme_mode)
        ctk.set_appearance_mode("light" if self._palette.is_light else "dark")
        try:
            ctk.set_widget_scaling(float(ui_scale))
        except Exception:
            pass
        self.root.configure(fg_color=self._palette.window_bg)
        self.toast.apply_theme(
            self._palette,
            ui_scale=ui_scale,
            duration_scale=saved_draft.toast_duration_scale,
        )

        self._suppress_dirty = True
        self._root_container.destroy()
        self._build_shell()

        self._draft_config = saved_draft
        self._current_mode_tab = saved_mode
        self._current_profile_id = saved_profile
        self._load_all_fields()
        if saved_sandbox_in:
            self._sandbox_input.delete("1.0", "end")
            self._sandbox_input.insert("1.0", saved_sandbox_in)
        if saved_search and hasattr(self, "_history_search_entry"):
            self._history_search_entry.insert(0, saved_search)
        if self._last_sandbox_corrected:
            self._render_sandbox_output(self._last_sandbox_original, self._last_sandbox_corrected)

        self._refresh_status_banner()
        self._refresh_history_view()
        self._update_footer_stats()
        self._show_hotkey_warning(self.controller.hotkey_errors)
        self._select_page(saved_page)
        self._set_dirty(saved_dirty)
        self._suppress_dirty = False

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-s>", lambda _e: self._on_save_and_apply())
        self.root.bind("<Control-S>", lambda _e: self._on_save_and_apply())
        self.root.bind("<Control-p>", lambda _e: self._on_toggle_pause())
        self.root.bind("<Control-P>", lambda _e: self._on_toggle_pause())
        self.root.bind("<F1>", lambda _e: self._on_open_shortcuts_help())
        for idx, (pid, _lbl, _sc) in enumerate(_NAV_ITEMS, start=1):
            self.root.bind(f"<Control-Key-{idx}>", lambda _e, page=pid: self._select_page(page))

    # ─── Page 1 : Accueil ────────────────────────────────────────────────────

    def _build_home_page(self, tab: ctk.CTkScrollableFrame) -> None:
        p = self._palette
        self._page_title(
            tab,
            "Accueil",
            "Raccourcis actifs et zone d'essai rapide sans quitter Tuxthographe.",
        )

        # Bandeau d'onboarding (affiché si clé API manquante)
        self._onboarding_card = ctk.CTkFrame(
            tab,
            fg_color=p.warning_bg,
            border_width=p.border_width,
            border_color=p.warning_text,
            corner_radius=10,
        )
        onb_row = ctk.CTkFrame(self._onboarding_card, fg_color="transparent")
        onb_row.pack(fill="x", padx=16, pady=12)
        self._onboarding_lbl = ctk.CTkLabel(
            onb_row,
            text="! Aucune clé API configurée pour le fournisseur actif.",
            font=self._font(12, "bold"),
            text_color=p.warning_text,
            anchor="w",
        )
        self._onboarding_lbl.pack(side="left")
        ctk.CTkButton(
            onb_row,
            text="Configurer la clé API",
            height=30,
            command=self._jump_to_api_key,
            **self._prim_btn_kwargs(),
        ).pack(side="right")

        # 2 cartes de raccourcis sobres
        cards = ctk.CTkFrame(tab, fg_color="transparent")
        cards.pack(fill="x", padx=12, pady=(0, 14))
        cards.grid_columnconfigure((0, 1), weight=1)

        fast_card = self._card(cards)
        fast_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        fc_top = ctk.CTkFrame(fast_card, fg_color="transparent")
        fc_top.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            fc_top,
            text="Correction rapide",
            font=self._font(13, "bold"),
            text_color=p.accent_text,
        ).pack(side="left")
        ctk.CTkButton(
            fc_top,
            text="Modifier",
            width=68,
            height=24,
            font=self._font(11),
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.text_muted,
            command=lambda: self._open_mode_editor("fast"),
        ).pack(side="right")
        self._home_fast_hk = ctk.CTkLabel(
            fast_card,
            text="",
            font=self._font(18, "bold", mono=True),
            text_color=p.text_primary,
        )
        self._home_fast_hk.pack(anchor="w", padx=16)
        self._home_fast_meta = ctk.CTkLabel(
            fast_card,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
        )
        self._home_fast_meta.pack(anchor="w", padx=16, pady=(4, 14))

        ref_card = self._card(cards)
        ref_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        rc_top = ctk.CTkFrame(ref_card, fg_color="transparent")
        rc_top.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            rc_top,
            text="Reformulation soignée",
            font=self._font(13, "bold"),
            text_color=p.accent_text,
        ).pack(side="left")
        ctk.CTkButton(
            rc_top,
            text="Modifier",
            width=68,
            height=24,
            font=self._font(11),
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.text_muted,
            command=lambda: self._open_mode_editor("reformulate"),
        ).pack(side="right")
        self._home_ref_hk = ctk.CTkLabel(
            ref_card,
            text="",
            font=self._font(18, "bold", mono=True),
            text_color=p.text_primary,
        )
        self._home_ref_hk.pack(anchor="w", padx=16)
        self._home_ref_meta = ctk.CTkLabel(
            ref_card,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
        )
        self._home_ref_meta.pack(anchor="w", padx=16, pady=(4, 14))

        # Zone d'essai
        sandbox = self._card(tab)
        sandbox.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        top_row = ctk.CTkFrame(sandbox, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(
            top_row,
            text="Zone d'essai",
            font=self._font(15, "bold"),
            text_color=p.text_primary,
        ).pack(side="left")

        ctx_box = ctk.CTkFrame(top_row, fg_color="transparent")
        ctx_box.pack(side="right")
        ctk.CTkLabel(
            ctx_box,
            text="Contexte simulé",
            font=self._font(12),
            text_color=p.text_muted,
        ).pack(side="left", padx=(0, 8))
        self._sandbox_profile_menu = ctk.CTkOptionMenu(
            ctx_box,
            values=[pr.label for pr in self._draft_config.profiles],
            width=190,
            **self._opt_menu_kwargs(),
        )
        self._sandbox_profile_menu.pack(side="left")

        self._sandbox_input = ctk.CTkTextbox(
            sandbox,
            height=96,
            font=self._font(13),
            **self._textbox_kwargs(),
        )
        self._sandbox_input.pack(fill="x", padx=16, pady=(2, 10))
        self._sandbox_input.insert(
            "1.0",
            "Chacque faute d ortographe en francais et un marqeur social inportant entre les diferente classe social. Corigé ses faute floute ces différances.",
        )
        self._sandbox_input.bind("<Control-Return>", lambda _e: self._run_sandbox("fast"))

        btn_row = ctk.CTkFrame(sandbox, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 10))
        self._sandbox_fast_btn = ctk.CTkButton(
            btn_row,
            text="Corriger",
            width=120,
            height=34,
            font=self._font(12, "bold"),
            command=lambda: self._run_sandbox("fast"),
            **self._prim_btn_kwargs(),
        )
        self._sandbox_fast_btn.pack(side="left", padx=(0, 8))
        self._sandbox_ref_btn = ctk.CTkButton(
            btn_row,
            text="Reformuler",
            width=126,
            height=34,
            font=self._font(12, "bold"),
            command=lambda: self._run_sandbox("reformulate"),
            **self._sec_btn_kwargs(),
        )
        self._sandbox_ref_btn.pack(side="left", padx=(0, 8))

        self._undo_last_btn = ctk.CTkButton(
            btn_row,
            text="Copier le dernier original",
            height=34,
            font=self._font(11),
            command=self._on_copy_last_undo,
            **self._sec_btn_kwargs(),
        )

        self._sandbox_stats = ctk.CTkLabel(
            btn_row,
            text="Ctrl+Entrée pour corriger rapidement.",
            font=self._font(12),
            text_color=p.text_muted,
        )
        self._sandbox_stats.pack(side="right")

        out_header = ctk.CTkFrame(sandbox, fg_color="transparent")
        out_header.pack(fill="x", padx=16, pady=(4, 4))
        ctk.CTkLabel(
            out_header,
            text="Résultat",
            font=self._font(12, "bold"),
            text_color=p.text_secondary,
        ).pack(side="left")

        self._sandbox_view_toggle = ctk.CTkSegmentedButton(
            out_header,
            values=["Diff", "Texte final"],
            command=self._on_sandbox_view_changed,
            height=28,
            **self._seg_kwargs(),
        )
        self._sandbox_view_toggle.set("Diff")
        self._sandbox_view_toggle.pack(side="right")

        ctk.CTkButton(
            out_header,
            text="Signaler",
            width=82,
            height=28,
            font=self._font(11),
            command=lambda: self.open_feedback_dialog(
                source="sandbox",
                linked_trace_id=self._last_sandbox_trace_id,
            ),
            **self._sec_btn_kwargs(),
        ).pack(side="right", padx=(0, 6))

        ctk.CTkButton(
            out_header,
            text="Copier le résultat",
            width=126,
            height=28,
            font=self._font(11),
            command=self._copy_sandbox_result,
            **self._sec_btn_kwargs(),
        ).pack(side="right", padx=(0, 6))

        self._sandbox_output = ctk.CTkTextbox(
            sandbox,
            height=130,
            font=self._font(13),
            **self._textbox_kwargs(),
        )
        self._sandbox_output.pack(fill="both", expand=True, padx=16, pady=(2, 16))

    # ─── Page 2 : Modes & Prompts ────────────────────────────────────────────

    def _build_modes_page(self, tab: ctk.CTkScrollableFrame) -> None:
        p = self._palette
        self._page_title(
            tab,
            "Modes & Prompts",
            "Configure le raccourci, le modèle IA, le niveau de réflexion, le délai et les instructions de chaque mode.",
        )

        top_bar = ctk.CTkFrame(tab, fg_color="transparent")
        top_bar.pack(fill="x", padx=12, pady=(0, 10))
        self._mode_selector = ctk.CTkSegmentedButton(
            top_bar,
            values=["Correction rapide", "Reformulation soignée"],
            command=self._on_mode_segment_changed,
            height=34,
            **self._seg_kwargs(),
        )
        self._mode_selector.set("Correction rapide" if self._current_mode_tab == "fast" else "Reformulation soignée")
        self._mode_selector.pack(side="left")

        self._modes_feedback = ctk.CTkLabel(
            top_bar,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
        )
        self._modes_feedback.pack(side="right")

        form = self._card(tab)
        form.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        form.grid_columnconfigure(1, weight=1)

        # Raccourci global
        ctk.CTkLabel(
            form, text="Raccourci global", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(16, 8))
        hk_row = ctk.CTkFrame(form, fg_color="transparent")
        hk_row.grid(row=0, column=1, sticky="ew", padx=16, pady=(16, 8))
        self._hk_entry = ctk.CTkEntry(hk_row, width=210, font=self._font(13, mono=True), **self._entry_kwargs())
        self._hk_entry.pack(side="left", padx=(0, 8))
        self._hk_entry.bind("<KeyRelease>", self._mark_dirty)
        self._hk_record_btn = ctk.CTkButton(
            hk_row,
            text="Capturer",
            width=100,
            height=32,
            command=self._start_hotkey_capture,
            **self._sec_btn_kwargs(),
        )
        self._hk_record_btn.pack(side="left")
        self._hk_hint = ctk.CTkLabel(
            hk_row,
            text="Ex. Ctrl+Shift+Space, F8 ou Pause",
            font=self._font(11),
            text_color=p.text_muted,
        )
        self._hk_hint.pack(side="left", padx=(12, 0))

        # Modèle IA
        self._model_lbl = ctk.CTkLabel(
            form, text="Modèle IA", font=self._font(12, "bold"), text_color=p.text_primary
        )
        self._model_lbl.grid(row=1, column=0, sticky="w", padx=16, pady=8)
        model_row = ctk.CTkFrame(form, fg_color="transparent")
        model_row.grid(row=1, column=1, sticky="ew", padx=16, pady=8)
        self._model_combo = ctk.CTkComboBox(
            model_row,
            values=self._model_choices,
            width=260,
            command=lambda _v: self._mark_dirty(),
            fg_color=p.input_bg,
            border_color=p.border,
            button_color=p.btn_secondary_bg,
            button_hover_color=p.btn_secondary_hover,
            text_color=p.text_primary,
            dropdown_fg_color=p.surface,
            dropdown_text_color=p.text_primary,
        )
        self._model_combo.pack(side="left", padx=(0, 8))
        self._refresh_models_btn = ctk.CTkButton(
            model_row,
            text="Actualiser la liste",
            width=148,
            height=32,
            command=self._on_refresh_models,
            **self._sec_btn_kwargs(),
        )
        self._refresh_models_btn.pack(side="left")

        # Puissance / Réflexion
        ctk.CTkLabel(
            form, text="Niveau de réflexion", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=2, column=0, sticky="w", padx=16, pady=8)
        power_row = ctk.CTkFrame(form, fg_color="transparent")
        power_row.grid(row=2, column=1, sticky="ew", padx=16, pady=8)
        self._power_menu = ctk.CTkOptionMenu(
            power_row,
            values=[lbl for _, lbl in POWER_LEVELS],
            width=230,
            command=lambda _v: self._mark_dirty(),
            **self._opt_menu_kwargs(),
        )
        self._power_menu.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(
            power_row, text="Température", font=self._font(12), text_color=p.text_secondary
        ).pack(side="left", padx=(0, 8))
        self._temp_slider = ctk.CTkSlider(
            power_row,
            from_=0.0,
            to=1.0,
            number_of_steps=20,
            width=140,
            button_color=p.accent,
            button_hover_color=p.accent_hover,
            progress_color=p.accent,
            command=self._on_temp_changed,
        )
        self._temp_slider.pack(side="left")
        self._temp_label = ctk.CTkLabel(
            power_row,
            text="0.10",
            width=44,
            font=self._font(12, "bold", mono=True),
            text_color=p.text_primary,
        )
        self._temp_label.pack(side="left", padx=(6, 0))

        # Délai maximal (timeout)
        ctk.CTkLabel(
            form, text="Délai maximal (s)", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=3, column=0, sticky="w", padx=16, pady=8)
        timeout_row = ctk.CTkFrame(form, fg_color="transparent")
        timeout_row.grid(row=3, column=1, sticky="ew", padx=16, pady=8)
        self._timeout_entry = ctk.CTkEntry(timeout_row, width=84, font=self._font(12, mono=True), **self._entry_kwargs())
        self._timeout_entry.pack(side="left")
        self._timeout_entry.bind("<KeyRelease>", self._mark_dirty)
        ctk.CTkLabel(
            timeout_row,
            text="Minimum 10 secondes (requis par certaines API).",
            font=self._font(11),
            text_color=p.text_muted,
        ).pack(side="left", padx=(10, 0))

        # Prompt système
        prompt_header = ctk.CTkFrame(form, fg_color="transparent")
        prompt_header.grid(row=4, column=0, columnspan=2, sticky="ew", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            prompt_header,
            text="Prompt système",
            font=self._font(12, "bold"),
            text_color=p.text_primary,
        ).pack(side="left")
        ctk.CTkLabel(
            prompt_header,
            text="Variables : {context_instruction} · {dictionary_instruction}",
            font=self._font(11),
            text_color=p.text_muted,
        ).pack(side="left", padx=(12, 0))

        self._prompt_textbox = ctk.CTkTextbox(
            form,
            height=220,
            font=self._font(12, mono=True),
            **self._textbox_kwargs(),
        )
        self._prompt_textbox.grid(row=5, column=0, columnspan=2, sticky="nsew", padx=16, pady=(0, 10))
        self._prompt_textbox.bind("<KeyRelease>", self._mark_dirty)
        form.grid_rowconfigure(5, weight=1)

        footer = ctk.CTkFrame(form, fg_color="transparent")
        footer.grid(row=6, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 14))
        ctk.CTkButton(
            footer,
            text="Réinitialiser ce prompt",
            height=32,
            command=self._on_reset_current_prompt,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            footer,
            text="Aperçu du prompt final",
            height=32,
            command=self._on_preview_prompt,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            footer,
            text="Appliquer le nouveau prompt naturel",
            height=32,
            command=self._on_apply_natural_reformulate_prompt,
            **self._sec_btn_kwargs(),
        ).pack(side="left")

    # ─── Page 3 : Contextes ──────────────────────────────────────────────────

    def _build_context_page(self, tab: ctk.CTkScrollableFrame) -> None:
        p = self._palette
        self._page_title(
            tab,
            "Contextes & Zéro Sélection",
            "Adapte le ton selon l'application active et règle les garde-fous de confidentialité.",
        )

        zs_card = self._card(tab)
        zs_card.pack(fill="x", padx=12, pady=(0, 12))
        zs_card.grid_columnconfigure(1, weight=1)
        zs_card.grid_columnconfigure(3, weight=0)

        ctk.CTkLabel(
            zs_card, text="Mode Zéro Sélection", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 6))
        self._zero_sel_menu = ctk.CTkOptionMenu(
            zs_card,
            values=[lbl for _, lbl in ZERO_SELECTION_MODES],
            width=265,
            command=lambda _v: self._mark_dirty(),
            **self._opt_menu_kwargs(),
        )
        self._zero_sel_menu.grid(row=0, column=1, sticky="w", padx=8, pady=(14, 6))

        limits_box = ctk.CTkFrame(zs_card, fg_color="transparent")
        limits_box.grid(row=0, column=2, sticky="e", padx=16, pady=(14, 6))
        ctk.CTkLabel(limits_box, text="Max car.", font=self._font(12), text_color=p.text_secondary).pack(
            side="left", padx=(0, 6)
        )
        self._max_chars_entry = ctk.CTkEntry(limits_box, width=72, font=self._font(12, mono=True), **self._entry_kwargs())
        self._max_chars_entry.pack(side="left", padx=(0, 12))
        self._max_chars_entry.bind("<KeyRelease>", self._mark_dirty)

        ctk.CTkLabel(limits_box, text="Max lignes", font=self._font(12), text_color=p.text_secondary).pack(
            side="left", padx=(0, 6)
        )
        self._max_lines_entry = ctk.CTkEntry(limits_box, width=60, font=self._font(12, mono=True), **self._entry_kwargs())
        self._max_lines_entry.pack(side="left")
        self._max_lines_entry.bind("<KeyRelease>", self._mark_dirty)

        ctk.CTkLabel(
            zs_card, text="Si fenêtre quittée", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=1, column=0, sticky="w", padx=16, pady=6)
        self._on_left_menu = ctk.CTkOptionMenu(
            zs_card,
            values=[lbl for _, lbl in ON_WINDOW_LEFT_MODES],
            width=310,
            command=lambda _v: self._mark_dirty(),
            **self._opt_menu_kwargs(),
        )
        self._on_left_menu.grid(row=1, column=1, columnspan=2, sticky="w", padx=8, pady=6)

        cb_frame = ctk.CTkFrame(zs_card, fg_color="transparent")
        cb_frame.grid(row=2, column=0, columnspan=3, sticky="ew", padx=16, pady=(6, 14))
        self._read_url_cb = ctk.CTkCheckBox(
            cb_frame,
            text="Lire l'URL du navigateur lorsque le titre de fenêtre est ambigu",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._read_url_cb.pack(anchor="w", pady=3)
        self._send_title_cb = ctk.CTkCheckBox(
            cb_frame,
            text="Envoyer le titre complet de fenêtre à l'IA (réduit la confidentialité)",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._send_title_cb.pack(anchor="w", pady=3)
        self._auto_submit_ai_cb = ctk.CTkCheckBox(
            cb_frame,
            text="Valider automatiquement avec Entrée après reformulation d'un Prompt IA",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._auto_submit_ai_cb.pack(anchor="w", pady=3)

        # Grille 2 colonnes : Profils et Dictionnaire personnel
        split = ctk.CTkFrame(tab, fg_color="transparent")
        split.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        split.grid_columnconfigure(0, weight=3)
        split.grid_columnconfigure(1, weight=2)

        prof_card = self._card(split)
        prof_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        prof_top = ctk.CTkFrame(prof_card, fg_color="transparent")
        prof_top.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(
            prof_top, text="Profil", font=self._font(13, "bold"), text_color=p.text_primary
        ).pack(side="left", padx=(0, 8))
        self._profile_menu = ctk.CTkOptionMenu(
            prof_top,
            values=[pr.label for pr in self._draft_config.profiles],
            command=self._on_profile_selected,
            width=175,
            **self._opt_menu_kwargs(),
        )
        self._profile_menu.pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            prof_top,
            text="Nouveau",
            width=78,
            height=30,
            command=self._on_add_profile,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 6))
        self._del_profile_btn = ctk.CTkButton(
            prof_top,
            text="Supprimer",
            width=84,
            height=30,
            fg_color=p.danger_btn_bg,
            hover_color=p.danger_btn_hover,
            text_color=p.danger_btn_text,
            command=self._on_delete_profile,
        )
        self._del_profile_btn.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            prof_top,
            text="Défaut",
            width=66,
            height=30,
            command=self._on_reset_profiles,
            **self._sec_btn_kwargs(),
        ).pack(side="right")

        ctk.CTkLabel(
            prof_card,
            text="Mots-clés (séparés par des virgules : exécutable, titre ou URL)",
            font=self._font(12),
            text_color=p.text_muted,
        ).pack(anchor="w", padx=16, pady=(2, 3))
        self._profile_keywords_entry = ctk.CTkEntry(prof_card, font=self._font(12), **self._entry_kwargs())
        self._profile_keywords_entry.pack(fill="x", padx=16, pady=(0, 10))
        self._profile_keywords_entry.bind("<KeyRelease>", self._mark_dirty)

        ctk.CTkLabel(
            prof_card,
            text="Consigne de ton injectée au prompt pour ce contexte",
            font=self._font(12),
            text_color=p.text_muted,
        ).pack(anchor="w", padx=16, pady=(2, 3))
        self._profile_instruction_box = ctk.CTkTextbox(
            prof_card,
            height=200,
            font=self._font(12),
            **self._textbox_kwargs(),
        )
        self._profile_instruction_box.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._profile_instruction_box.bind("<KeyRelease>", self._mark_dirty)

        dict_card = self._card(split)
        dict_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        dict_top = ctk.CTkFrame(dict_card, fg_color="transparent")
        dict_top.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            dict_top, text="Dictionnaire personnel", font=self._font(13, "bold"), text_color=p.text_primary
        ).pack(side="left")
        self._dict_count_lbl = ctk.CTkLabel(
            dict_top, text="", font=self._font(11), text_color=p.text_muted
        )
        self._dict_count_lbl.pack(side="right")

        ctk.CTkLabel(
            dict_card,
            text="Un mot par ligne ou séparés par des virgules (jamais modifiés par l'IA).",
            font=self._font(11),
            text_color=p.text_muted,
            wraplength=260,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))
        self._dict_textbox = ctk.CTkTextbox(
            dict_card,
            height=245,
            font=self._font(12),
            **self._textbox_kwargs(),
        )
        self._dict_textbox.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._dict_textbox.bind("<KeyRelease>", self._on_dict_modified)

    def _on_dict_modified(self, _e=None) -> None:
        self._update_dict_count()
        self._mark_dirty()

    def _update_dict_count(self) -> None:
        if not hasattr(self, "_dict_count_lbl"):
            return
        words = parse_dictionary_text(self._dict_textbox.get("1.0", "end-1c"))
        self._dict_count_lbl.configure(text=f"{len(words)} mot(s)")

    # ─── Page 4 : Historique ─────────────────────────────────────────────────

    def _build_history_page(self, tab: ctk.CTkScrollableFrame) -> None:
        p = self._palette
        self._page_title(
            tab,
            "Historique",
            "Recherche, filtre et compare les dernières corrections effectuées.",
        )

        toolbar = ctk.CTkFrame(tab, fg_color="transparent")
        toolbar.pack(fill="x", padx=12, pady=(0, 10))

        self._history_search_entry = ctk.CTkEntry(
            toolbar,
            placeholder_text="Rechercher dans le texte, la source ou le profil…",
            width=280,
            font=self._font(12),
            **self._entry_kwargs(),
        )
        self._history_search_entry.pack(side="left", padx=(0, 8))
        self._history_search_entry.bind("<KeyRelease>", lambda _e: self._refresh_history_view())

        self._history_filter_seg = ctk.CTkSegmentedButton(
            toolbar,
            values=["Tous", "Rapide", "Reformulation"],
            command=self._on_history_filter_changed,
            height=30,
            **self._seg_kwargs(),
        )
        self._history_filter_seg.set(self._history_filter_mode)
        self._history_filter_seg.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            toolbar,
            text="Effacer",
            width=82,
            height=30,
            fg_color=p.danger_btn_bg,
            hover_color=p.danger_btn_hover,
            text_color=p.danger_btn_text,
            command=self._on_clear_history,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            toolbar,
            text="Actualiser",
            width=92,
            height=30,
            command=self._refresh_history_view,
            **self._sec_btn_kwargs(),
        ).pack(side="right")

        self._history_stats_label = ctk.CTkLabel(
            tab,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
            anchor="w",
        )
        self._history_stats_label.pack(fill="x", padx=14, pady=(0, 6))

        self._history_container = ctk.CTkFrame(tab, fg_color="transparent")
        self._history_container.pack(fill="both", expand=True, padx=12, pady=(0, 10))

    def _on_history_filter_changed(self, value: str) -> None:
        self._history_filter_mode = value
        self._refresh_history_view()

    def _refresh_history_view(self) -> None:
        if not hasattr(self, "_history_container"):
            return
        for child in self._history_container.winfo_children():
            child.destroy()

        all_entries = self.controller.get_history_snapshot()
        query = self._history_search_entry.get().strip().lower() if hasattr(self, "_history_search_entry") else ""
        filtered: list[HistoryEntry] = []
        for e in all_entries:
            if self._history_filter_mode == "Rapide" and e.mode_name != "fast":
                continue
            if self._history_filter_mode == "Reformulation" and e.mode_name != "reformulate":
                continue
            if query:
                hay = f"{e.original_text} {e.corrected_text} {e.source} {e.profile_label} {e.model}".lower()
                if query not in hay:
                    continue
            filtered.append(e)

        stats = self.controller.get_stats()
        if stats["count"] > 0:
            shown = f" ({len(filtered)} affichée(s))" if len(filtered) != stats["count"] else ""
            self._history_stats_label.configure(
                text=f"{stats['count']} entrée(s){shown} · latence moy. {stats['avg_latency_ms']} ms · {stats['total_tokens']} jetons"
            )
        else:
            self._history_stats_label.configure(text="")
        self._update_footer_stats()

        if not filtered:
            msg = (
                "Aucun résultat ne correspond à ce filtre."
                if all_entries
                else "Aucune correction enregistrée pour l'instant.\nUtilise la zone d'essai ou un raccourci global."
            )
            ctk.CTkLabel(
                self._history_container,
                text=msg,
                font=self._font(13),
                text_color=self._palette.text_muted,
                justify="center",
            ).pack(pady=40)
            return

        for entry in filtered:
            self._render_history_card(entry)

    def _render_history_card(self, entry: HistoryEntry) -> None:
        p = self._palette
        card = self._card(self._history_container)
        card.pack(fill="x", pady=5)

        meta = ctk.CTkFrame(card, fg_color="transparent")
        meta.pack(fill="x", padx=14, pady=(10, 4))

        flags = []
        if entry.used_zero_selection:
            flags.append("Zéro-sélection")
        if entry.pasted_on_return:
            flags.append("Collé au retour")
        elif entry.clipboard_fallback:
            flags.append("Presse-papier")
        if entry.unchanged:
            flags.append("Inchangé")
        flag_str = f" · {' · '.join(flags)}" if flags else ""

        ctk.CTkLabel(
            meta,
            text=f"{entry.timestamp}  ·  {entry.mode_label}  ·  {entry.source} ({entry.profile_label}){flag_str}",
            font=self._font(12, "bold"),
            text_color=p.accent_text,
        ).pack(side="left")

        tok_info = f"{entry.input_tokens}→{entry.output_tokens} tok"
        if entry.thought_tokens:
            tok_info += f" (+{entry.thought_tokens} réf.)"
        ctk.CTkLabel(
            meta,
            text=f"{entry.model} · {entry.latency_ms} ms · {tok_info}",
            font=self._font(11),
            text_color=p.text_muted,
        ).pack(side="right")

        before_short = entry.original_text if len(entry.original_text) <= 450 else entry.original_text[:447] + "…"
        after_short = entry.corrected_text if len(entry.corrected_text) <= 450 else entry.corrected_text[:447] + "…"
        line_count = max(
            2,
            min(6, max(before_short.count("\n"), after_short.count("\n")) + 1 + len(after_short) // 95),
        )

        diff_box = tk.Text(
            card,
            height=line_count,
            wrap="word",
            bg=p.input_bg,
            fg=p.diff_eq_fg,
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            font=(UI_FONT, max(10, round(10 * self._draft_config.ui_scale))),
            highlightthickness=p.border_width,
            highlightbackground=p.border,
        )
        diff_box.pack(fill="x", padx=14, pady=(2, 8))
        render_diff_into_textbox(
            diff_box,
            before_short,
            after_short,
            palette=p,
            accessible_markers=self._is_accessible_diff(),
        )

        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkButton(
            btns,
            text="Copier l'original",
            width=126,
            height=28,
            font=self._font(11),
            command=lambda t=entry.original_text: self._copy_to_clipboard(t),
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns,
            text="Copier le corrigé",
            width=126,
            height=28,
            font=self._font(11),
            command=lambda t=entry.corrected_text: self._copy_to_clipboard(t),
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btns,
            text="Tester dans l'essai",
            width=136,
            height=28,
            font=self._font(11),
            command=lambda t=entry.original_text: self._load_into_sandbox(t),
            **self._sec_btn_kwargs(),
        ).pack(side="left")
        ctk.CTkButton(
            btns,
            text="Signaler",
            width=82,
            height=28,
            font=self._font(11),
            command=lambda tid=entry.trace_id: self.open_feedback_dialog(source="history", linked_trace_id=tid),
            **self._sec_btn_kwargs(),
        ).pack(side="right")

    # ─── Page 6 : Paramètres ─────────────────────────────────────────────────

    def _build_settings_page(self, tab: ctk.CTkScrollableFrame) -> None:
        p = self._palette
        self._page_title(
            tab,
            "Paramètres",
            "Fournisseur IA, apparence, accessibilité, système et sauvegarde de configuration.",
        )

        # Carte 1 : Fournisseur IA & Clé API
        api_card = self._card(tab)
        api_card.pack(fill="x", padx=12, pady=(0, 12))

        prov_top = ctk.CTkFrame(api_card, fg_color="transparent")
        prov_top.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            prov_top,
            text="Fournisseur IA et clé API",
            font=self._font(14, "bold"),
            text_color=p.text_primary,
        ).pack(side="left")

        self._provider_seg = ctk.CTkSegmentedButton(
            prov_top,
            values=[lbl for _, lbl in PROVIDER_CHOICES],
            command=self._on_provider_changed,
            height=30,
            **self._seg_kwargs(),
        )
        self._provider_seg.set(_PROVIDER_ID_TO_LABEL.get(self._draft_config.active_provider, "Google Gemini"))
        self._provider_seg.pack(side="right")

        self._api_help_lbl = ctk.CTkLabel(
            api_card,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
            wraplength=760,
            justify="left",
        )
        self._api_help_lbl.pack(anchor="w", padx=16, pady=(2, 8))

        key_row = ctk.CTkFrame(api_card, fg_color="transparent")
        key_row.pack(fill="x", padx=16, pady=(0, 8))
        self._api_key_entry = ctk.CTkEntry(
            key_row,
            show="•" if not self._show_api_key else "",
            font=self._font(13, mono=True),
            **self._entry_kwargs(),
        )
        self._api_key_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._api_key_entry.bind("<KeyRelease>", self._mark_dirty)

        self._reveal_btn = ctk.CTkButton(
            key_row,
            text="Masquer" if self._show_api_key else "Afficher",
            width=92,
            height=32,
            command=self._toggle_api_key_visibility,
            **self._sec_btn_kwargs(),
        )
        self._reveal_btn.pack(side="left", padx=(0, 8))
        self._test_conn_btn = ctk.CTkButton(
            key_row,
            text="Tester la connexion",
            width=154,
            height=32,
            command=self._on_test_connection,
            **self._prim_btn_kwargs(),
        )
        self._test_conn_btn.pack(side="left")

        self._base_url_row = ctk.CTkFrame(api_card, fg_color="transparent")
        ctk.CTkLabel(
            self._base_url_row,
            text="URL de base OpenAI-compat",
            font=self._font(12),
            text_color=p.text_secondary,
        ).pack(side="left", padx=(0, 8))
        self._base_url_entry = ctk.CTkEntry(
            self._base_url_row,
            font=self._font(12, mono=True),
            **self._entry_kwargs(),
        )
        self._base_url_entry.pack(side="left", fill="x", expand=True)
        self._base_url_entry.bind("<KeyRelease>", self._mark_dirty)

        self._conn_status = ctk.CTkLabel(
            api_card,
            text="",
            font=self._font(12),
            text_color=p.text_muted,
            anchor="w",
        )
        self._conn_status.pack(fill="x", padx=16, pady=(2, 14))

        # Carte 2 : Apparence & Accessibilité
        a11y_card = self._card(tab)
        a11y_card.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkLabel(
            a11y_card,
            text="Apparence et accessibilité",
            font=self._font(14, "bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=16, pady=(14, 10))

        grid_a11y = ctk.CTkFrame(a11y_card, fg_color="transparent")
        grid_a11y.pack(fill="x", padx=16, pady=(0, 8))
        grid_a11y.grid_columnconfigure((1, 3), weight=1)

        ctk.CTkLabel(grid_a11y, text="Thème", font=self._font(12, "bold"), text_color=p.text_primary).grid(
            row=0, column=0, sticky="w", padx=(0, 10), pady=6
        )
        self._theme_menu = ctk.CTkOptionMenu(
            grid_a11y,
            values=[lbl for _, lbl in THEME_MODES],
            width=190,
            command=self._on_theme_selected,
            **self._opt_menu_kwargs(),
        )
        self._theme_menu.grid(row=0, column=1, sticky="w", pady=6)

        ctk.CTkLabel(grid_a11y, text="Échelle d'interface", font=self._font(12, "bold"), text_color=p.text_primary).grid(
            row=0, column=2, sticky="w", padx=(20, 10), pady=6
        )
        self._scale_menu = ctk.CTkOptionMenu(
            grid_a11y,
            values=[lbl for _, lbl in UI_SCALE_CHOICES],
            width=190,
            command=self._on_scale_selected,
            **self._opt_menu_kwargs(),
        )
        self._scale_menu.grid(row=0, column=3, sticky="w", pady=6)

        ctk.CTkLabel(
            grid_a11y, text="Durée des notifications", font=self._font(12, "bold"), text_color=p.text_primary
        ).grid(row=1, column=0, sticky="w", padx=(0, 10), pady=6)
        self._duration_menu = ctk.CTkOptionMenu(
            grid_a11y,
            values=[lbl for _, lbl in TOAST_DURATION_CHOICES],
            width=190,
            command=self._on_duration_selected,
            **self._opt_menu_kwargs(),
        )
        self._duration_menu.grid(row=1, column=1, sticky="w", pady=6)

        a11y_cbs = ctk.CTkFrame(a11y_card, fg_color="transparent")
        a11y_cbs.pack(fill="x", padx=16, pady=(4, 14))
        self._sound_cb = ctk.CTkCheckBox(
            a11y_cbs,
            text="Émettre des signaux sonores discrets (succès, avertissement, erreur)",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._sound_cb.pack(anchor="w", pady=3)
        self._acc_diff_cb = ctk.CTkCheckBox(
            a11y_cbs,
            text="Ajouter des marqueurs textuels dans les différences ([-supprimé-] / [+ajouté+])",
            command=self._on_acc_diff_toggled,
            **self._cb_kwargs(),
        )
        self._acc_diff_cb.pack(anchor="w", pady=3)
        self._reduced_motion_cb = ctk.CTkCheckBox(
            a11y_cbs,
            text="Réduire les effets visuels",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._reduced_motion_cb.pack(anchor="w", pady=3)

        # Carte 3 : Système & comportement
        opts_card = self._card(tab)
        opts_card.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkLabel(
            opts_card,
            text="Système et comportement",
            font=self._font(14, "bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=16, pady=(14, 8))

        self._toast_cb = ctk.CTkCheckBox(
            opts_card,
            text="Afficher la notification d'état en bas à droite (ne vole jamais le focus)",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._toast_cb.pack(anchor="w", padx=16, pady=3)

        startup_label = (
            "Lancer automatiquement au démarrage de Windows (réduit dans la zone de notification)"
            if sys.platform == "win32"
            else "Lancer automatiquement à l'ouverture de session (~/.config/autostart)"
        )
        self._startup_cb = ctk.CTkCheckBox(
            opts_card,
            text=startup_label,
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._startup_cb.pack(anchor="w", padx=16, pady=3)

        self._persist_history_cb = ctk.CTkCheckBox(
            opts_card,
            text="Sauvegarder l'historique des 50 dernières corrections entre les sessions",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._persist_history_cb.pack(anchor="w", padx=16, pady=3)

        self._test_mode_cb = ctk.CTkCheckBox(
            opts_card,
            text="Activer le mode diagnostic / retour rapide (raccourci dédié et clic barre des tâches)",
            command=self._mark_dirty,
            **self._cb_kwargs(),
        )
        self._test_mode_cb.pack(anchor="w", padx=16, pady=(3, 6))

        fb_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        fb_row.pack(fill="x", padx=16, pady=(2, 14))
        ctk.CTkLabel(
            fb_row, text="Raccourci retour rapide", font=self._font(12, "bold"), text_color=p.text_primary
        ).pack(side="left", padx=(0, 8))
        self._fb_hk_entry = ctk.CTkEntry(fb_row, width=180, font=self._font(12, mono=True), **self._entry_kwargs())
        self._fb_hk_entry.pack(side="left", padx=(0, 8))
        self._fb_hk_entry.bind("<KeyRelease>", self._mark_dirty)
        self._fb_hk_btn = ctk.CTkButton(
            fb_row,
            text="Capturer",
            width=96,
            height=30,
            command=self._start_feedback_hotkey_capture,
            **self._sec_btn_kwargs(),
        )
        self._fb_hk_btn.pack(side="left")

        # Carte 4 : Configuration & Maintenance (2 lignes nettes)
        maint_card = self._card(tab)
        maint_card.pack(fill="x", padx=12, pady=(0, 12))
        ctk.CTkLabel(
            maint_card,
            text="Configuration et maintenance",
            font=self._font(14, "bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=16, pady=(14, 10))

        row_a = ctk.CTkFrame(maint_card, fg_color="transparent")
        row_a.pack(fill="x", padx=16, pady=(0, 8))
        ctk.CTkButton(
            row_a,
            text="Importer config (.json)",
            height=32,
            command=self._on_import_config,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            row_a,
            text="Exporter config (.json)",
            height=32,
            command=self._on_export_config,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            row_a,
            text="Dossier configuration",
            height=32,
            command=self._open_config_folder,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            row_a,
            text="Ouvrir les logs",
            height=32,
            command=self._open_log_file,
            **self._sec_btn_kwargs(),
        ).pack(side="left")

        row_b = ctk.CTkFrame(maint_card, fg_color="transparent")
        row_b.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkButton(
            row_b,
            text="Mettre à jour",
            height=32,
            command=self._on_trigger_update,
            **self._sec_btn_kwargs(),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            row_b,
            text="Réduire dans la barre",
            height=32,
            command=self.hide_to_tray,
            **self._sec_btn_kwargs(),
        ).pack(side="left")
        ctk.CTkButton(
            row_b,
            text="Quitter Tuxthographe",
            height=32,
            fg_color=p.danger_btn_bg,
            hover_color=p.danger_btn_hover,
            text_color=p.danger_btn_text,
            command=self.quit_app,
        ).pack(side="right")

    # ─── Synchronisation champs <-> draft config ──────────────────────────────

    def _update_footer_stats(self) -> None:
        stats = self.controller.get_stats()
        if stats["count"] > 0:
            self._footer_stats.configure(
                text=f"{stats['count']} corrections · {stats['avg_latency_ms']} ms moy. · {stats['total_tokens']} tok"
            )
        else:
            self._footer_stats.configure(text="0 correction")

    def _refresh_undo_button(self) -> None:
        if not hasattr(self, "_undo_last_btn"):
            return
        if self.controller.get_last_undo():
            self._undo_last_btn.pack(side="left", padx=(0, 8))
        else:
            self._undo_last_btn.pack_forget()

    def _refresh_profile_menus(self) -> None:
        labels = [pr.label for pr in self._draft_config.profiles]
        if not labels:
            return
        self._profile_menu.configure(values=labels)
        self._sandbox_profile_menu.configure(values=labels)
        if self._sandbox_profile_menu.get() not in labels:
            self._sandbox_profile_menu.set(labels[0])

    def _load_all_fields(self) -> None:
        prev_suppress = self._suppress_dirty
        self._suppress_dirty = True
        try:
            self._load_mode_fields(self._current_mode_tab)
            self._refresh_profile_menus()
            self._load_profile_fields(self._current_profile_id)

            self._zero_sel_menu.set(
                _ZERO_ID_TO_LABEL.get(self._draft_config.zero_selection_mode, ZERO_SELECTION_MODES[0][1])
            )
            self._on_left_menu.set(
                _LEFT_ID_TO_LABEL.get(self._draft_config.on_window_left, ON_WINDOW_LEFT_MODES[0][1])
            )
            self._max_chars_entry.delete(0, "end")
            self._max_chars_entry.insert(0, str(self._draft_config.zero_selection_max_chars))
            self._max_lines_entry.delete(0, "end")
            self._max_lines_entry.insert(0, str(self._draft_config.zero_selection_max_lines))

            for cb, val in (
                (self._read_url_cb, self._draft_config.read_browser_url),
                (self._send_title_cb, self._draft_config.send_window_title_to_ai),
                (self._auto_submit_ai_cb, self._draft_config.auto_submit_ai_prompt),
                (self._test_mode_cb, self._draft_config.test_mode),
                (self._toast_cb, self._draft_config.show_toast),
                (self._startup_cb, self._draft_config.start_with_windows),
                (self._persist_history_cb, self._draft_config.persist_history),
                (self._sound_cb, self._draft_config.sound_feedback),
                (self._acc_diff_cb, self._draft_config.accessible_diff_markers),
                (self._reduced_motion_cb, self._draft_config.reduced_motion),
            ):
                if val:
                    cb.select()
                else:
                    cb.deselect()

            self._dict_textbox.delete("1.0", "end")
            self._dict_textbox.insert("1.0", "\n".join(self._draft_config.personal_dictionary))
            self._update_dict_count()

            self._selected_provider_tab = normalize_provider_id(self._draft_config.active_provider)
            self._provider_seg.set(_PROVIDER_ID_TO_LABEL.get(self._selected_provider_tab, "Google Gemini"))
            self._base_url_entry.delete(0, "end")
            self._base_url_entry.insert(0, self._draft_config.openai_base_url)
            self._load_provider_ui(self._selected_provider_tab)

            self._theme_menu.set(_THEME_ID_TO_LABEL.get(self._draft_config.theme_mode, THEME_MODES[0][1]))
            self._scale_menu.set(_closest_choice_label(self._draft_config.ui_scale, UI_SCALE_CHOICES))
            self._duration_menu.set(
                _closest_choice_label(self._draft_config.toast_duration_scale, TOAST_DURATION_CHOICES)
            )

            self._fb_hk_entry.delete(0, "end")
            self._fb_hk_entry.insert(0, self._draft_config.feedback_hotkey)
        finally:
            self._suppress_dirty = prev_suppress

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

        timeout_val = (
            self._draft_config.request_timeout_reformulate_s
            if mode_name == "reformulate"
            else self._draft_config.request_timeout_fast_s
        )
        self._timeout_entry.delete(0, "end")
        self._timeout_entry.insert(0, str(max(10, int(timeout_val))))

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
        try:
            t_val = max(10, int(self._timeout_entry.get().strip()))
        except ValueError:
            t_val = 35 if mode_name == "reformulate" else 12
        if mode_name == "reformulate":
            self._draft_config.request_timeout_reformulate_s = t_val
        else:
            self._draft_config.request_timeout_fast_s = t_val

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
        self._model_lbl.configure(text=f"Modèle ({spec['short_label']})")

        self._api_key_entry.delete(0, "end")
        self._api_key_entry.insert(0, self._draft_config.get_stored_api_key(pid))

        if pid == "openai_compatible":
            self._base_url_row.pack(fill="x", padx=16, pady=(0, 8), before=self._conn_status)
        else:
            self._base_url_row.pack_forget()

        self._model_choices = preset_models_for_provider(pid)
        mode = self._draft_config.get_mode(self._current_mode_tab)
        if mode.model and mode.model not in self._model_choices:
            self._model_choices.insert(0, mode.model)
        self._model_combo.configure(values=self._model_choices)
        self._model_combo.set(mode.model)

    def _flush_all_fields(self) -> None:
        self._flush_mode_fields(self._current_mode_tab)
        self._flush_profile_fields(self._current_profile_id)

        self._draft_config.zero_selection_mode = _ZERO_LABEL_TO_ID.get(self._zero_sel_menu.get(), "smart")
        self._draft_config.on_window_left = _LEFT_LABEL_TO_ID.get(self._on_left_menu.get(), "paste_on_return")
        try:
            self._draft_config.zero_selection_max_chars = max(100, int(self._max_chars_entry.get().strip()))
        except ValueError:
            self._draft_config.zero_selection_max_chars = 3000
        try:
            self._draft_config.zero_selection_max_lines = max(5, int(self._max_lines_entry.get().strip()))
        except ValueError:
            self._draft_config.zero_selection_max_lines = 40

        self._draft_config.read_browser_url = bool(self._read_url_cb.get())
        self._draft_config.send_window_title_to_ai = bool(self._send_title_cb.get())
        self._draft_config.auto_submit_ai_prompt = bool(self._auto_submit_ai_cb.get())

        self._draft_config.personal_dictionary = parse_dictionary_text(
            self._dict_textbox.get("1.0", "end-1c")
        )

        self._draft_config.active_provider = self._selected_provider_tab
        self._draft_config.set_provider_api_key(
            self._selected_provider_tab, self._api_key_entry.get().strip()
        )
        self._draft_config.openai_base_url = (
            self._base_url_entry.get().strip() or "https://api.openai.com/v1"
        )
        self._draft_config.theme_mode = _THEME_LABEL_TO_ID.get(self._theme_menu.get(), "system")
        self._draft_config.ui_scale = _SCALE_LABEL_TO_VAL.get(self._scale_menu.get(), 1.0)
        self._draft_config.toast_duration_scale = _DURATION_LABEL_TO_VAL.get(self._duration_menu.get(), 1.0)
        self._draft_config.sound_feedback = bool(self._sound_cb.get())
        self._draft_config.accessible_diff_markers = bool(self._acc_diff_cb.get())
        self._draft_config.reduced_motion = bool(self._reduced_motion_cb.get())

        self._draft_config.test_mode = bool(self._test_mode_cb.get())
        self._draft_config.feedback_hotkey = self._fb_hk_entry.get().strip() or "Ctrl+Shift+F9"
        self._draft_config.show_toast = bool(self._toast_cb.get())
        self._draft_config.start_with_windows = bool(self._startup_cb.get())
        self._draft_config.persist_history = bool(self._persist_history_cb.get())

    def _refresh_status_banner(self) -> None:
        p = self._palette
        if self.controller.paused:
            self._status_badge.configure(text="‖ En pause", text_color=p.text_muted)
            self._pause_btn.configure(text="Reprendre")
        elif self._needs_api_key():
            self._status_badge.configure(text="! Clé API requise", text_color=p.warning_text)
            self._pause_btn.configure(text="Mettre en pause")
        else:
            self._status_badge.configure(text="✓ Prêt", text_color=p.success_text)
            self._pause_btn.configure(text="Mettre en pause")

        if self._needs_api_key():
            label = get_provider_label(self.config.active_provider)
            self._onboarding_lbl.configure(text=f"! Aucune clé API configurée pour {label}.")
            self._onboarding_card.pack(fill="x", padx=12, pady=(0, 12), before=self._home_fast_hk.master.master)
        else:
            self._onboarding_card.pack_forget()

        if self.config.test_mode:
            self._feedback_btn.pack(fill="x", pady=(0, 6))
        else:
            self._feedback_btn.pack_forget()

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
        self._refresh_undo_button()

    def _show_hotkey_warning(self, errors: list[str]) -> None:
        if not errors:
            self._warning_banner.pack_forget()
            return
        self._warning_banner.configure(text="! Raccourcis : " + " | ".join(errors))
        self._warning_banner.pack(fill="x", before=self._page_host)

    # ─── Événements utilisateur ──────────────────────────────────────────────

    def _jump_to_api_key(self) -> None:
        self._select_page("settings")
        try:
            self._api_key_entry.focus_set()
        except Exception:
            pass

    def _open_mode_editor(self, mode_name: str) -> None:
        self._select_page("modes")
        seg_label = "Reformulation soignée" if mode_name == "reformulate" else "Correction rapide"
        self._mode_selector.set(seg_label)
        self._on_mode_segment_changed(seg_label)

    def _on_provider_changed(self, label: str) -> None:
        new_pid = _PROVIDER_LABEL_TO_ID.get(label, "gemini")
        old_pid = self._selected_provider_tab
        self._draft_config.set_provider_api_key(old_pid, self._api_key_entry.get().strip())
        self._draft_config.openai_base_url = (
            self._base_url_entry.get().strip() or self._draft_config.openai_base_url
        )
        self._flush_mode_fields(self._current_mode_tab)

        self._selected_provider_tab = new_pid
        self._draft_config.apply_provider_defaults(new_pid, force_models=False)
        self._load_provider_ui(new_pid)
        self._load_mode_fields(self._current_mode_tab)
        self._conn_status.configure(text="", text_color=self._palette.text_muted)
        self._mark_dirty()
        self._set_status(
            f"Fournisseur sélectionné : {get_provider_label(new_pid)} (clique Enregistrer).",
            "warning",
        )

    def _on_theme_selected(self, label: str) -> None:
        new_theme = _THEME_LABEL_TO_ID.get(label, "system")
        self._draft_config.theme_mode = new_theme
        self._mark_dirty()
        self._rebuild_for_theme(new_theme, self._draft_config.ui_scale)

    def _on_scale_selected(self, label: str) -> None:
        new_scale = _SCALE_LABEL_TO_VAL.get(label, 1.0)
        self._draft_config.ui_scale = new_scale
        self._mark_dirty()
        self._rebuild_for_theme(self._draft_config.theme_mode, new_scale)

    def _on_duration_selected(self, label: str) -> None:
        new_dur = _DURATION_LABEL_TO_VAL.get(label, 1.0)
        self._draft_config.toast_duration_scale = new_dur
        self.toast.apply_theme(self._palette, ui_scale=self._draft_config.ui_scale, duration_scale=new_dur)
        self._mark_dirty()

    def _on_acc_diff_toggled(self) -> None:
        self._draft_config.accessible_diff_markers = bool(self._acc_diff_cb.get())
        self._mark_dirty()
        if self._last_sandbox_corrected:
            self._render_sandbox_output(self._last_sandbox_original, self._last_sandbox_corrected)
        self._refresh_history_view()

    def _on_mode_segment_changed(self, value: str) -> None:
        new_mode = "reformulate" if "Reformulation" in value else "fast"
        if new_mode == self._current_mode_tab:
            return
        prev_suppress = self._suppress_dirty
        self._suppress_dirty = True
        try:
            self._flush_mode_fields(self._current_mode_tab)
            self._current_mode_tab = new_mode
            self._load_mode_fields(new_mode)
        finally:
            self._suppress_dirty = prev_suppress

    def _on_profile_selected(self, label: str) -> None:
        prev_suppress = self._suppress_dirty
        self._suppress_dirty = True
        try:
            self._flush_profile_fields(self._current_profile_id)
            for pr in self._draft_config.profiles:
                if pr.label == label:
                    self._load_profile_fields(pr.id)
                    return
        finally:
            self._suppress_dirty = prev_suppress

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
        existing_ids = {pr.id for pr in self._draft_config.profiles}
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
        insert_idx = next(
            (i for i, pr in enumerate(self._draft_config.profiles) if pr.id == "default"),
            len(self._draft_config.profiles),
        )
        self._draft_config.profiles.insert(insert_idx, new_prof)
        self._refresh_profile_menus()
        self._load_profile_fields(pid)
        self._mark_dirty()
        self._set_status(f"Profil '{name}' ajouté (clique Enregistrer).", "warning")

    def _on_delete_profile(self) -> None:
        if self._current_profile_id == "default":
            return
        removed = self._draft_config.get_profile_by_id(self._current_profile_id)
        if not messagebox.askyesno(
            "Supprimer le profil",
            f"Supprimer le profil « {removed.label} » ?",
        ):
            return
        self._draft_config.profiles = [
            pr for pr in self._draft_config.profiles if pr.id != self._current_profile_id
        ]
        self._refresh_profile_menus()
        next_id = self._draft_config.profiles[0].id if self._draft_config.profiles else "default"
        self._load_profile_fields(next_id)
        self._mark_dirty()
        self._set_status(f"Profil '{removed.label}' supprimé (clique Enregistrer).", "warning")

    def _on_reset_profiles(self) -> None:
        if not messagebox.askyesno(
            "Restaurer les profils par défaut",
            "Remplacer tous les profils actuels par les profils d'origine ?",
        ):
            return
        self._draft_config.profiles = default_profiles()
        self._refresh_profile_menus()
        self._load_profile_fields(self._draft_config.profiles[0].id)
        self._mark_dirty()
        self._set_status("Profils par défaut restaurés (clique Enregistrer).", "warning")

    def _on_clear_history(self) -> None:
        count = len(self.controller.get_history_snapshot())
        if count == 0:
            self._set_status("L'historique est déjà vide.", "muted")
            return
        if not messagebox.askyesno(
            "Effacer l'historique",
            f"Supprimer définitivement les {count} entrée(s) de l'historique ?",
        ):
            return
        self.controller.clear_history()
        self._set_status("Historique effacé.", "success")

    def _on_temp_changed(self, val: float) -> None:
        self._temp_label.configure(text=f"{val:.2f}")
        self._mark_dirty()

    def _on_sandbox_view_changed(self, _value: str) -> None:
        if not self._last_sandbox_corrected:
            return
        self._render_sandbox_output(self._last_sandbox_original, self._last_sandbox_corrected)

    def _render_sandbox_output(self, original: str, corrected: str) -> None:
        self._last_sandbox_original = original
        self._last_sandbox_corrected = corrected
        mode = self._sandbox_view_toggle.get()
        if mode == "Diff":
            render_diff_into_textbox(
                self._sandbox_output._textbox,
                original,
                corrected,
                palette=self._palette,
                accessible_markers=self._is_accessible_diff(),
            )
        else:
            self._sandbox_output._textbox.configure(state="normal")
            self._sandbox_output.delete("1.0", "end")
            self._sandbox_output.insert("1.0", corrected)

    def _copy_sandbox_result(self) -> None:
        if not self._last_sandbox_corrected:
            self._set_status("Aucun résultat d'essai à copier.", "muted")
            return
        self._copy_to_clipboard(self._last_sandbox_corrected)

    def _on_copy_last_undo(self) -> None:
        orig = self.controller.copy_last_original_to_clipboard()
        if orig:
            self._copy_to_clipboard(orig)
            self._set_status("Dernier texte d'origine copié.", "success")
        else:
            self._set_status("Aucun texte d'origine disponible.", "muted")

    def _load_into_sandbox(self, text: str) -> None:
        self._select_page("home")
        self._sandbox_input.delete("1.0", "end")
        self._sandbox_input.insert("1.0", text)
        self._sandbox_input.focus_set()

    def _on_apply_natural_reformulate_prompt(self) -> None:
        self._draft_config.apply_natural_reformulate_prompt()
        if self._current_mode_tab != "reformulate":
            self._mode_selector.set("Reformulation soignée")
            self._on_mode_segment_changed("Reformulation soignée")
        else:
            self._prompt_textbox.delete("1.0", "end")
            self._prompt_textbox.insert("1.0", DEFAULT_REFORMULATE_PROMPT)
        self._mark_dirty()
        self._set_status("Nouveau prompt naturel appliqué (clique Enregistrer).", "success")

    def _on_reset_current_prompt(self) -> None:
        default_prompt = (
            DEFAULT_REFORMULATE_PROMPT if self._current_mode_tab == "reformulate" else DEFAULT_FAST_PROMPT
        )
        self._prompt_textbox.delete("1.0", "end")
        self._prompt_textbox.insert("1.0", default_prompt)
        self._mark_dirty()
        self._set_status("Prompt par défaut restauré (clique Enregistrer).", "warning")

    def _on_preview_prompt(self) -> None:
        self._flush_all_fields()
        mode = self._draft_config.get_mode(self._current_mode_tab)
        profile = self._draft_config.get_profile_by_id(self._current_profile_id)
        fp_examples = (
            self._draft_config.get_style_footprint_examples(profile.id)
            if (
                self._current_mode_tab == "reformulate"
                and getattr(self._draft_config, "style_footprint_enabled", False)
            )
            else []
        )
        rendered = render_system_prompt(
            mode_cfg=mode,
            profile=profile,
            personal_dictionary=self._draft_config.personal_dictionary,
            app_name="chrome.exe",
            window_title="Instagram • Direct - Google Chrome" if profile.id == "chat" else "Fenêtre exemple",
            url="https://www.instagram.com/direct/" if profile.id == "chat" else "",
            include_window_title=self._draft_config.send_window_title_to_ai,
            natural_style_enabled=bool(getattr(self._draft_config, "natural_style_enabled", True)),
            style_footprint_examples=fp_examples,
        )
        full_text = rendered + "\n\n--- Message utilisateur encapsulé ---\n<texte>\n[ton texte ici]\n</texte>"

        p = self._palette
        win = ctk.CTkToplevel(self.root)
        win.title(f"Aperçu du prompt final — {mode.label}")
        win.geometry("720x500")
        win.configure(fg_color=p.window_bg)
        win.transient(self.root)
        win.grab_set()
        _apply_window_icon(win, self._ico_path)
        win.bind("<Escape>", lambda _e: win.destroy())

        ctk.CTkLabel(
            win,
            text=(
                f"Modèle : {mode.model} · Réflexion : "
                f"{_POWER_ID_TO_LABEL.get(mode.power_level, mode.power_level)} · Temp. : {mode.temperature:.2f}"
            ),
            font=self._font(12, "bold"),
            text_color=p.accent_text,
        ).pack(anchor="w", padx=16, pady=(14, 8))

        box = ctk.CTkTextbox(win, font=self._font(12, mono=True), **self._textbox_kwargs())
        box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        box.insert("1.0", full_text)
        box.configure(state="disabled")

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkButton(
            btn_row,
            text="Copier le prompt",
            command=lambda: self._copy_to_clipboard(full_text),
            **self._sec_btn_kwargs(),
        ).pack(side="left")
        ctk.CTkButton(
            btn_row,
            text="Fermer",
            width=100,
            command=win.destroy,
            **self._prim_btn_kwargs(),
        ).pack(side="right")

    def _on_open_shortcuts_help(self) -> None:
        p = self._palette
        win = ctk.CTkToplevel(self.root)
        win.title("Raccourcis clavier — Tuxthographe")
        win.geometry("480x380")
        win.configure(fg_color=p.window_bg)
        win.transient(self.root)
        win.grab_set()
        _apply_window_icon(win, self._ico_path)
        win.bind("<Escape>", lambda _e: win.destroy())

        ctk.CTkLabel(
            win,
            text="Raccourcis clavier et accessibilité",
            font=self._font(15, "bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=20, pady=(16, 10))

        lines = [
            ("Ctrl+1 à Ctrl+6", "Naviguer entre les sections"),
            ("Ctrl+S", "Enregistrer et appliquer les réglages"),
            ("Ctrl+P", "Mettre en pause / reprendre"),
            ("Ctrl+Entrée", "Tester dans la zone d'essai / envoyer un retour"),
            ("Échap", "Fermer une fenêtre secondaire"),
            ("F1", "Afficher cette aide"),
            (self.config.fast_mode.hotkey, "Correction rapide (global)"),
            (self.config.reformulate_mode.hotkey, "Reformulation soignée (global)"),
        ]
        card = self._card(win)
        card.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        for key_txt, desc_txt in lines:
            row = ctk.CTkFrame(card, fg_color="transparent")
            row.pack(fill="x", padx=14, pady=5)
            ctk.CTkLabel(
                row,
                text=key_txt,
                font=self._font(12, "bold", mono=True),
                text_color=p.accent_text,
                width=165,
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                row,
                text=desc_txt,
                font=self._font(12),
                text_color=p.text_primary,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

        ctk.CTkButton(win, text="Fermer", width=100, command=win.destroy, **self._prim_btn_kwargs()).pack(
            pady=(0, 14)
        )

    def _on_open_about_dialog(self) -> None:
        p = self._palette
        win = ctk.CTkToplevel(self.root)
        win.title("À propos & Crédits — Tuxthographe")
        win.geometry("620x520")
        win.configure(fg_color=p.window_bg)
        win.transient(self.root)
        win.grab_set()
        _apply_window_icon(win, self._ico_path)
        win.bind("<Escape>", lambda _e: win.destroy())

        ctk.CTkLabel(
            win,
            text=f"Tuxthographe v{__version__} — Note de l'autrice & Crédits",
            font=self._font(15, "bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=20, pady=(16, 10))

        credits_path = Path(__file__).resolve().parent.parent / "CREDITS.md"
        try:
            raw_text = credits_path.read_text(encoding="utf-8")
        except OSError:
            raw_text = (
                "Pourquoi Tuxthographe existe\n\n"
                "En France, la maîtrise de l'orthographe fonctionne souvent comme un marqueur social "
                "et un outil de domination. Tuxthographe a été créé pour aider un maximum de personnes "
                "face à cette discrimination."
            )

        # Nettoyage léger des titres Markdown pour une lecture fluide dans le CTkTextbox
        display_lines = []
        for line in raw_text.splitlines():
            stripped = line.lstrip("#").strip() if line.startswith("#") else line
            display_lines.append(stripped)
        display_text = "\n".join(display_lines).strip()

        box = ctk.CTkTextbox(
            win,
            font=self._font(12),
            wrap="word",
            **self._textbox_kwargs(),
        )
        box.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        box.insert("1.0", display_text)
        box.configure(state="disabled")

        ctk.CTkButton(win, text="Fermer", width=100, command=win.destroy, **self._prim_btn_kwargs()).pack(
            pady=(0, 14)
        )

    def _start_hotkey_capture(self) -> None:
        if self._recording_hotkey_for is not None:
            return
        self._recording_hotkey_for = self._current_mode_tab
        self.controller.suspend_hotkeys()
        self._hk_record_btn.configure(
            text="Appuie…",
            fg_color=self._palette.warning_bg,
            text_color=self._palette.warning_text,
        )
        self._hk_hint.configure(
            text="Appuie sur ta combinaison ou F1–F12 / Pause (Échap pour annuler).",
            text_color=self._palette.warning_text,
        )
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
            "control_l", "control_r", "shift_l", "shift_r",
            "alt_l", "alt_r", "win_l", "win_r",
            "super_l", "super_r", "meta_l", "meta_r",
            "num_lock", "caps_lock", "scroll_lock",
        ):
            return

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
            key_name = keysym.upper()

        candidate = "+".join(parts + [key_name]) if parts else key_name
        try:
            parse_hotkey(candidate)
        except ValueError as exc:
            self._hk_hint.configure(text=str(exc), text_color=self._palette.danger_text)
            return

        self._finish_hotkey_capture(candidate)

    def _start_feedback_hotkey_capture(self) -> None:
        if self._recording_hotkey_for is not None:
            return
        self._recording_hotkey_for = "feedback"
        self.controller.suspend_hotkeys()
        self._fb_hk_btn.configure(
            text="Appuie…",
            fg_color=self._palette.warning_bg,
            text_color=self._palette.warning_text,
        )
        self.root.bind("<KeyPress>", self._on_hotkey_key_press)

    def _finish_hotkey_capture(self, candidate: Optional[str]) -> None:
        target = self._recording_hotkey_for
        self.root.unbind("<KeyPress>")
        self._recording_hotkey_for = None
        p = self._palette
        self._hk_record_btn.configure(
            text="Capturer",
            fg_color=p.btn_secondary_bg,
            text_color=p.btn_secondary_text,
        )
        self._fb_hk_btn.configure(
            text="Capturer",
            fg_color=p.btn_secondary_bg,
            text_color=p.btn_secondary_text,
        )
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
                self._hk_hint.configure(
                    text=f"Capturé : {candidate} (clique Enregistrer).",
                    text_color=p.success_text,
                )
            self._mark_dirty()
            self._set_status(f"Raccourci capturé : {candidate} (pense à enregistrer).", "warning")
        else:
            self._hk_hint.configure(
                text="Ex. Ctrl+Shift+Space, F8 ou Pause",
                text_color=p.text_muted,
            )

    def _on_revert_draft(self) -> None:
        self._draft_config = copy.deepcopy(self.config)
        prev_theme = self._palette.name
        target_palette = resolve_theme_palette(self._draft_config.theme_mode)
        self._load_all_fields()
        self._set_dirty(False)
        if target_palette.name != prev_theme:
            self._rebuild_for_theme(self._draft_config.theme_mode, self._draft_config.ui_scale)
            self._set_dirty(False)
        self._set_status("Modifications annulées.", "muted")

    def _on_save_and_apply(self) -> None:
        if self._recording_hotkey_for is not None:
            self._finish_hotkey_capture(None)
        self._flush_all_fields()

        hk_checks = [
            ("Correction rapide", self._draft_config.fast_mode.hotkey),
            ("Reformulation soignée", self._draft_config.reformulate_mode.hotkey),
        ]
        if self._draft_config.test_mode and self._draft_config.feedback_hotkey:
            hk_checks.append(("Retour rapide", self._draft_config.feedback_hotkey))

        seen_combos: dict[tuple[int, int], str] = {}
        for label, hk in hk_checks:
            try:
                mods, vk = parse_hotkey(hk)
            except ValueError as exc:
                self._set_status(f"{label} : {exc}", "error")
                return
            combo = (mods & ~getattr(platform_ops.get_platform_ops(), "MOD_NOREPEAT", 0x4000), vk)
            if combo in seen_combos:
                self._set_status(
                    f"Conflit de raccourci : {label} et {seen_combos[combo]} utilisent la même combinaison ({hk}).",
                    "error",
                )
                return
            seen_combos[combo] = label

        if self._draft_config.start_with_windows != self.config.start_with_windows:
            ok_auto = set_autostart(self._draft_config.start_with_windows)
            if not ok_auto:
                self._draft_config.start_with_windows = self.config.start_with_windows
                self._set_status("Impossible de modifier le démarrage automatique.", "warning")

        self.config = copy.deepcopy(self._draft_config)
        self.tray.set_test_mode(self.config.test_mode)
        self.toast.apply_theme(
            self._palette,
            ui_scale=self.config.ui_scale,
            duration_scale=self.config.toast_duration_scale,
        )
        errors = self.controller.apply_config(self.config, persist=True)
        self._refresh_status_banner()
        self._show_hotkey_warning(errors)
        if self._debug_tab is not None:
            self._debug_tab.refresh()
        self._set_dirty(False)

        if errors:
            self._set_status("Enregistré (voir bandeau d'alerte).", "warning")
        else:
            self._set_status("Paramètres enregistrés et appliqués.", "success")
            self.toast.show("Paramètres enregistrés", "success", 1800)

    def _on_import_config(self) -> None:
        path_str = filedialog.askopenfilename(
            title="Importer une configuration Tuxthographe",
            filetypes=[("Fichiers JSON", "*.json"), ("Tous les fichiers", "*.*")],
        )
        if not path_str:
            return
        try:
            raw = json.loads(Path(path_str).read_text(encoding="utf-8"))
            self._flush_all_fields()
            merged, ignored_dpapi = import_portable_config(self._draft_config, raw)
            self._draft_config = merged
            self._load_all_fields()
            self._mark_dirty()
            if ignored_dpapi:
                self._set_status(
                    f"Config importée ({ignored_dpapi} clé(s) DPAPI d'un autre PC ignorée(s)) — clique Enregistrer.",
                    "warning",
                )
            else:
                self._set_status("Configuration importée (clique Enregistrer pour appliquer).", "success")
        except Exception as exc:
            self._set_status(f"Import impossible : {exc}", "error")

    def _on_export_config(self) -> None:
        path_str = filedialog.asksaveasfilename(
            title="Exporter la configuration (sans clés API)",
            defaultextension=".json",
            initialfile="tuxthographe-config.json",
            filetypes=[("Fichiers JSON", "*.json")],
        )
        if not path_str:
            return
        try:
            self._flush_all_fields()
            payload = export_portable_config(self._draft_config)
            Path(path_str).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            self._set_status(f"Configuration exportée sans clés API : {Path(path_str).name}", "success")
        except Exception as exc:
            self._set_status(f"Export impossible : {exc}", "error")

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
        self._reveal_btn.configure(text="Masquer" if self._show_api_key else "Afficher")

    def _on_test_connection(self) -> None:
        self._flush_all_fields()
        pid = self._draft_config.active_provider
        draft_key = self._draft_config.get_effective_api_key(pid)
        self._test_conn_btn.configure(state="disabled", text="Test en cours…")
        self._conn_status.configure(
            text=f"Connexion à {get_provider_label(pid)}…",
            text_color=self._palette.accent_text,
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

        def _on_submitted(_report, paths) -> None:
            if self._debug_tab is not None:
                self._debug_tab.refresh()
            self._set_status(f"Retour enregistré : {paths[0].name}", "success")
            self.toast.show(f"Retour enregistré ({paths[0].name})", "success", 2400)

        self._feedback_dialog = FeedbackDialog(
            master=self.root,
            controller=self.controller,
            active_window_snapshot=snap,
            linked_trace_id=linked_trace_id,
            ico_path=self._ico_path,
            on_open_main=self.show_window,
            on_submitted=_on_submitted,
            palette=self._palette,
        )

    def _run_sandbox(self, mode_name: str) -> None:
        self._flush_all_fields()
        temp_cfg = copy.deepcopy(self._draft_config)
        text = self._sandbox_input.get("1.0", "end-1c")
        selected_label = self._sandbox_profile_menu.get()
        profile_id = next(
            (pr.id for pr in temp_cfg.profiles if pr.label == selected_label),
            "default",
        )
        provider_label = get_provider_label(temp_cfg.get_mode_provider(mode_name), short=True)

        self._sandbox_fast_btn.configure(state="disabled")
        self._sandbox_ref_btn.configure(state="disabled")
        self._sandbox_stats.configure(
            text=f"Appel à {provider_label} en cours…",
            text_color=self._palette.accent_text,
        )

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
        self.toast.show("Copié dans le presse-papier", "info", 1600)

    def _open_config_folder(self) -> None:
        folder = get_config_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        if not safe_open_path(folder):
            self._set_status("Impossible d'ouvrir le dossier de configuration.", "warning")

    def _open_log_file(self) -> None:
        log_path = get_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if not log_path.exists():
            log_path.write_text("", encoding="utf-8")
        if not safe_open_path(log_path):
            self._set_status("Impossible d'ouvrir le fichier journal.", "warning")

    def _on_trigger_update(self) -> None:
        status = get_install_status()
        ok, msg = launch_updater()
        kind = "success" if ok else "warning"
        if ok and status.get("update_available"):
            msg = f"Nouvelle version {status['source_version']} détectée — {msg}"
        self._set_status(msg, kind)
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
            self._refresh_undo_button()
        elif kind == "trace_recorded":
            if self._debug_tab is not None:
                self._debug_tab.refresh()
        elif kind == "open_feedback":
            snap = payload if isinstance(payload, dict) else None
            self.open_feedback_dialog(source="tray", snapshot=snap)
        elif kind == "export_report":
            paths = self._export_reports_action()
            self._set_status(f"Rapport exporté : {paths[0].name}", "success")
        elif kind == "open_window":
            self.show_window()
        elif kind == "toggle_pause":
            self._on_toggle_pause()
        elif kind == "quit_app":
            self.quit_app()
        elif kind == "models_loaded" and isinstance(payload, list):
            self._refresh_models_btn.configure(state="normal", text="Actualiser la liste")
            if payload:
                current = self._model_combo.get().strip()
                merged = list(payload)
                for pm in preset_models_for_provider(self._draft_config.active_provider):
                    if pm not in merged:
                        merged.append(pm)
                self._model_choices = merged
                self._model_combo.configure(values=merged)
                if current:
                    self._model_combo.set(current)
                self._set_status(f"{len(payload)} modèle(s) chargé(s).", "success")
            else:
                self._set_status("Aucun modèle texte trouvé.", "warning")
        elif kind == "models_error":
            self._refresh_models_btn.configure(state="normal", text="Actualiser la liste")
            self._set_status(f"Erreur modèles : {str(payload)[:90]}", "error")
        elif kind == "conn_result" and isinstance(payload, tuple):
            ok, msg = payload
            self._test_conn_btn.configure(state="normal", text="Tester la connexion")
            prefix = "✓ " if ok else "✕ "
            self._conn_status.configure(
                text=prefix + msg,
                text_color=self._palette.success_text if ok else self._palette.danger_text,
            )
        elif kind == "sandbox_ok" and isinstance(payload, tuple):
            original_text, res = payload
            self._sandbox_fast_btn.configure(state="normal")
            self._sandbox_ref_btn.configure(state="normal")
            self._render_sandbox_output(original_text, res.text)
            if getattr(res, "trace_id", ""):
                self._last_sandbox_trace_id = res.trace_id
            else:
                hist = self.controller.get_history_snapshot()
                if hist:
                    self._last_sandbox_trace_id = hist[0].trace_id
            tok = f"{res.input_tokens}→{res.output_tokens} tok"
            if res.thought_tokens:
                tok += f" (+{res.thought_tokens} réf.)"
            note = f" · {res.fallback_note}" if res.fallback_note else ""
            self._sandbox_stats.configure(
                text=f"✓ {res.model} · {res.latency_ms} ms · {tok}{note}",
                text_color=self._palette.success_text,
            )
        elif kind == "update_available" and isinstance(payload, UpdateCheckResult):
            self._available_update = payload
            msg = f"Mise à jour {payload.latest_version} disponible (actuelle : {__version__})."
            self._set_status(msg, "info")
            if self.config.show_toast:
                self.toast.show(msg, "info", 4200)
        elif kind == "sandbox_error":
            self._sandbox_fast_btn.configure(state="normal")
            self._sandbox_ref_btn.configure(state="normal")
            self._sandbox_stats.configure(
                text=f"✕ Erreur : {str(payload)[:100]}",
                text_color=self._palette.danger_text,
            )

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
                self.toast.show("Tuxthographe reste actif en arrière-plan", "info", 1800)
        else:
            self.quit_app()

    def quit_app(self, force: bool = False) -> None:
        if self._destroyed:
            return
        if not force and self._dirty and not self._start_minimized:
            ans = messagebox.askyesnocancel(
                "Modifications non enregistrées",
                "Enregistrer les modifications avant de quitter Tuxthographe ?",
            )
            if ans is None:
                return
            if ans is True:
                self._on_save_and_apply()
        self._destroyed = True
        self._update_cancel_event.set()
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
