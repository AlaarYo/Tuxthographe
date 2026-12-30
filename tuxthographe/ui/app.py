"""Fenêtre principale modulaire TuxthographeApp v0.5 (Mode Simple 4 vues / Avancé 7 vues)."""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from typing import Any, Optional

import customtkinter as ctk

from tuxthographe import __version__
from tuxthographe.config import AppConfig, get_config_path, resolve_resource_path, save_config
from tuxthographe.controller import TuxthographeController
from tuxthographe.core.hardware_probe import probe_hardware
from tuxthographe.core.model_downloader import (
    DownloadHandle,
    DownloadPausedError,
    DownloadProgress,
    MeteredConnectionBlockedError,
)
from tuxthographe.feedback_ui import FeedbackDialog, _apply_window_icon
from tuxthographe.icon_art import create_tux_icon, save_tux_ico
from tuxthographe.theme import ThemePalette, resolve_theme_palette
from tuxthographe.toast import StatusToast
from tuxthographe.tray_icon import TrayManager
from tuxthographe.ui.helpers import (
    MONO_FONT,
    UI_FONT,
    badge_colors_for_kind,
    compute_engine_badge,
    install_focus_rings,
    safe_open_path,
)
from tuxthographe.ui.modals import (
    AIHelpModal,
    CrashReportModal,
    CreditsModal,
    ErrorCatalogModal,
    MeteredDownloadConfirmModal,
    QRTransferModal,
    UpdateAvailableModal,
    bring_toplevel_to_front,
)
from tuxthographe.ui.views import (
    ContextsAdvancedView,
    DiagnosticsView,
    EnginesKeysView,
    HistoryView,
    HomeView,
    ModesAdvancedView,
    SettingsView,
)
from tuxthographe.ui.wizard import SetupWizard
from tuxthographe.updater import (
    GitHubUpdateChecker,
    UpdateCheckResult,
    download_and_launch_github_update,
    launch_updater,
)

SIMPLE_NAV_ITEMS: list[tuple[str, str, str]] = [
    ("home", "Accueil", "Ctrl+1"),
    ("engines", "Moteur & Clés", "Ctrl+2"),
    ("history", "Historique", "Ctrl+3"),
    ("settings", "Réglages", "Ctrl+4"),
]

ADVANCED_NAV_ITEMS: list[tuple[str, str, str]] = [
    ("modes", "Modes & Prompts", "Ctrl+5"),
    ("context", "Contextes", "Ctrl+6"),
    ("debug", "Diagnostic", "Ctrl+7"),
]


class TuxthographeApp:
    """Orchestrateur de l'interface Desktop modulaire v0.5."""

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
        self.controller = controller
        self.ui_queue = ui_queue
        self._start_minimized = bool(start_minimized)
        self._enable_tray = bool(enable_tray)
        self._crash_guard = crash_guard
        self._destroyed = False
        self._update_cancel_event = threading.Event()
        self._available_update: Optional[UpdateCheckResult] = None
        self._pending_crash: Optional[dict[str, Any]] = None
        self._active_page = "home"
        self._current_view: Optional[tk.Widget] = None
        self._wizard: Optional[SetupWizard] = None
        self._feedback_dialog: Optional[FeedbackDialog] = None
        self._qr_modal: Optional[QRTransferModal] = None
        self._ai_help_modal: Optional[AIHelpModal] = None
        self._bug_modal: Optional[CrashReportModal] = None
        self._update_modal: Optional[UpdateAvailableModal] = None
        self._error_modal: Optional[ErrorCatalogModal] = None
        self._credits_modal: Optional[CreditsModal] = None
        self._active_local_dl_handle: Optional[DownloadHandle] = None
        self._active_local_dl_id: str = ""
        self._local_dl_state: dict[str, Any] = {
            "active": False,
            "paused": False,
            "model_id": "",
            "label": "",
            "size_label": "",
            "allow_metered": False,
            "percent": 0.0,
            "speed_mb_s": 0.0,
            "status": "",
            "status_text": "",
        }
        self._local_dl_listeners: list[Any] = []
        self._save_flash_after_id: Optional[str] = None
        self._after_ids: set[str] = set()
        self._poll_after_id: Optional[str] = None

        self._palette: ThemePalette = resolve_theme_palette(config.theme_mode)
        ctk.set_appearance_mode("light" if self._palette.is_light else "dark")
        ctk.set_default_color_theme("blue")
        try:
            ctk.set_widget_scaling(float(config.ui_scale))
        except Exception:
            pass

        self.root = ctk.CTk()
        self.root.title(f"Tuxthographe {__version__}")
        self.root.geometry("980x690")
        self.root.minsize(820, 580)
        self.root.configure(fg_color=self._palette.window_bg)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        self.ico_path: Optional[Path] = self._ensure_ico()
        _apply_window_icon(self.root, self.ico_path)

        if self._crash_guard is not None and hasattr(self._crash_guard, "attach_tk"):
            try:
                self._crash_guard.attach_tk(self.root)
            except Exception:
                pass
        if self._crash_guard is not None and hasattr(self._crash_guard, "load_pending_crash"):
            try:
                self._pending_crash = self._crash_guard.load_pending_crash()
            except Exception:
                self._pending_crash = None

        self._logo_img = ctk.CTkImage(
            light_image=create_tux_icon("ready", size=64, show_status_dot=False),
            dark_image=create_tux_icon("ready", size=64, show_status_dot=False),
            size=(34, 34),
        )

        self.toast = StatusToast(
            self.root,
            palette=self._palette,
            ui_scale=config.ui_scale,
            duration_scale=config.toast_duration_scale,
        )

        self.tray = TrayManager(
            ui_queue=self.ui_queue,
            is_paused=self._is_controller_paused,
            test_mode=bool(config.test_mode),
            on_before_feedback=lambda: self.controller.capture_feedback_context(source="tray"),
        )
        if self._enable_tray:
            self.tray.start()

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._build_shell()
        self._bind_shortcuts()
        self.show_page("home")
        self.refresh_all_status()

        # Hotkeys globaux
        errs = self.controller.start_hotkeys()
        if errs:
            self.notify("Certains raccourcis sont déjà utilisés par une autre application.", "warning")

        if self._start_minimized and self._enable_tray and self.tray.started:
            self.root.withdraw()

        self._schedule_poll()

        # Premier lancement : Tutoriel 4 étapes
        if not self.config.wizard_completed and not self._start_minimized:
            self._schedule_after(180, self.open_wizard)

        # Vérification silencieuse des mises à jour au démarrage (hors mocks)
        if self.config.auto_check_updates and getattr(getattr(self.controller, "_ops", None), "IS_PLATFORM_MODULE", False) is True:
            self._schedule_after(5000, self._start_silent_update_check)

    @property
    def palette(self) -> ThemePalette:
        return self._palette

    def _is_controller_paused(self) -> bool:
        return bool(getattr(self.controller, "is_paused", getattr(self.controller, "paused", False)))

    def _schedule_poll(self) -> None:
        if self._destroyed:
            return
        try:
            self._poll_after_id = self.root.after(60, self._poll_queue)
        except Exception:
            self._poll_after_id = None

    def _schedule_after(self, delay_ms: int, callback) -> None:
        if self._destroyed:
            return
        holder: list[str] = []

        def _wrapped() -> None:
            if holder:
                self._after_ids.discard(holder[0])
            if not self._destroyed:
                callback()

        try:
            aid = self.root.after(delay_ms, _wrapped)
            holder.append(aid)
            self._after_ids.add(aid)
        except Exception:
            pass

    def _ensure_ico(self) -> Optional[Path]:
        try:
            assets_ico = resolve_resource_path("assets/tux_professor.ico")
            if assets_ico.exists():
                return assets_ico
            out = get_config_path().parent / "tux_professor.ico"
            save_tux_ico(out)
            return out
        except Exception:
            return None

    # ─── Shell & Navigation ──────────────────────────────────────────────────

    def _build_shell(self) -> None:
        p = self._palette
        self._shell = ctk.CTkFrame(self.root, fg_color="transparent")
        self._shell.pack(fill="both", expand=True)

        # Filet carmin discret (clin d'oeil stylo-plume du logo Tux Professeur)
        self._crimson_ribbon = ctk.CTkFrame(
            self._shell,
            height=2,
            corner_radius=0,
            fg_color=p.focus_ring if p.name == "high_contrast" else "#A62639",
        )
        self._crimson_ribbon.pack(side="top", fill="x")

        # Barre d'état machine compartimentée en bas (style 2000s)
        self._status_bar = ctk.CTkFrame(
            self._shell,
            height=28,
            corner_radius=0,
            fg_color=p.sidebar_bg,
            border_width=1,
            border_color=p.border,
        )
        self._status_bar.pack(side="bottom", fill="x")
        self._status_bar.pack_propagate(False)
        self._status_state_lbl = ctk.CTkLabel(
            self._status_bar,
            text="● PRÊT",
            font=(MONO_FONT, 11, "bold"),
            text_color=p.success_text,
            anchor="w",
        )
        self._status_state_lbl.pack(side="left", padx=(12, 10))
        ctk.CTkLabel(
            self._status_bar,
            text="|",
            font=(MONO_FONT, 11),
            text_color=p.border,
        ).pack(side="left")
        self._status_engine_lbl = ctk.CTkLabel(
            self._status_bar,
            text="",
            font=(MONO_FONT, 11),
            text_color=p.text_secondary,
            anchor="w",
        )
        self._status_engine_lbl.pack(side="left", padx=10)
        self._status_save_lbl = ctk.CTkLabel(
            self._status_bar,
            text="",
            font=(MONO_FONT, 11),
            text_color=p.success_text,
            anchor="e",
        )
        self._status_save_lbl.pack(side="right", padx=12)

        self._sidebar = ctk.CTkFrame(
            self._shell,
            width=226,
            corner_radius=0,
            fg_color=p.sidebar_bg,
            border_width=1,
            border_color=p.border,
        )
        self._sidebar.pack(side="left", fill="y")
        self._sidebar.pack_propagate(False)

        brand = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(18, 12))
        ctk.CTkLabel(brand, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
        b_txt = ctk.CTkFrame(brand, fg_color="transparent")
        b_txt.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(b_txt, text="Tuxthographe", font=(UI_FONT, 15, "bold"), text_color=p.text_primary, anchor="w").pack(fill="x")
        ctk.CTkLabel(b_txt, text=f"Édition Bureau · v{__version__}", font=(MONO_FONT, 10), text_color=p.text_muted, anchor="w").pack(fill="x")

        # Badge moteur permanent dans la barre latérale
        self._sidebar_badge = ctk.CTkFrame(
            self._sidebar,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
        )
        self._sidebar_badge.pack(fill="x", padx=14, pady=(0, 12))
        self._sidebar_badge_lbl = ctk.CTkLabel(
            self._sidebar_badge,
            text="",
            font=(MONO_FONT, 11, "bold"),
            anchor="w",
        )
        self._sidebar_badge_lbl.pack(fill="x", padx=10, pady=6)

        self._nav_container = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        self._nav_container.pack(fill="x", padx=10)
        self._nav_buttons.clear()

        for page_id, label, _sc in SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS:
            btn = ctk.CTkButton(
                self._nav_container,
                text=label,
                height=36,
                anchor="w",
                corner_radius=4,
                font=(UI_FONT, 13),
                fg_color="transparent",
                hover_color=p.nav_hover_bg,
                text_color=p.nav_inactive_text,
                command=lambda pid=page_id: self.show_page(pid),
            )
            self._nav_buttons[page_id] = btn

        self._refresh_nav_visibility()

        # Bas de barre latérale : statut téléchargement + auto-save + Aide IA
        sb_foot = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        sb_foot.pack(side="bottom", fill="x", padx=12, pady=12)
        self._dl_sidebar_lbl = ctk.CTkLabel(
            sb_foot,
            text="",
            font=(UI_FONT, 11, "bold"),
            text_color=p.accent_text,
            anchor="w",
        )
        self._dl_sidebar_lbl.pack(fill="x", pady=(0, 4))
        self._save_indicator = ctk.CTkLabel(
            sb_foot,
            text="",
            font=(UI_FONT, 11),
            text_color=p.success_text,
            anchor="w",
        )
        self._save_indicator.pack(fill="x", pady=(0, 6))
        ctk.CTkButton(
            sb_foot,
            text="Aide (mon IA)",
            height=34,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self.open_ai_help_modal(current_screen=self._active_page),
        ).pack(fill="x")

        self._content_host = ctk.CTkFrame(self._shell, fg_color="transparent")
        self._content_host.pack(side="left", fill="both", expand=True, padx=14, pady=14)
        install_focus_rings(self._sidebar, p)

    def get_visible_nav_ids(self) -> list[str]:
        ids = [pid for pid, _, _ in SIMPLE_NAV_ITEMS]
        if self.config.advanced_mode:
            ids.extend(pid for pid, _, _ in ADVANCED_NAV_ITEMS)
        return ids

    def _refresh_nav_visibility(self) -> None:
        for pid, _, _ in SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS:
            btn = self._nav_buttons.get(pid)
            if btn is not None:
                btn.pack_forget()
        for pid in self.get_visible_nav_ids():
            btn = self._nav_buttons.get(pid)
            if btn is not None:
                btn.pack(fill="x", pady=2)
        self._style_nav_buttons()

    def _style_nav_buttons(self) -> None:
        p = self._palette
        labels = {pid: lbl for pid, lbl, _ in SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS}
        for pid, btn in self._nav_buttons.items():
            base_lbl = labels.get(pid, pid)
            if pid == self._active_page:
                btn.configure(
                    text=f"▸ {base_lbl}",
                    fg_color=p.nav_active_bg,
                    text_color=p.nav_active_text,
                    font=(UI_FONT, 13, "bold"),
                )
            else:
                btn.configure(
                    text=f"  {base_lbl}",
                    fg_color="transparent",
                    text_color=p.nav_inactive_text,
                    font=(UI_FONT, 13),
                )

    def _bind_shortcuts(self) -> None:
        for idx, (pid, _, _) in enumerate(SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS, start=1):
            self.root.bind(
                f"<Control-Key-{idx}>",
                lambda _e, target=pid: self.show_page(target) if target in self.get_visible_nav_ids() else None,
            )
        self.root.bind("<F1>", lambda _e: self.open_ai_help_modal(current_screen=self._active_page))
        self.root.bind("<Escape>", self._on_root_escape)

    def _on_root_escape(self, _event: object = None) -> None:
        if isinstance(self._current_view, HistoryView):
            try:
                if self._current_view._search_entry.get().strip():
                    self._current_view._search_entry.delete(0, "end")
                    self._current_view.refresh()
                    return
            except Exception:
                pass
        if self._active_page != "home":
            self.show_page("home")

    def show_page(self, page_id: str) -> None:
        if page_id not in self.get_visible_nav_ids():
            page_id = "home"
        self._active_page = page_id
        self._style_nav_buttons()
        self.rebuild_current_view()

    def rebuild_current_view(self) -> None:
        if self._current_view is not None:
            try:
                self._current_view.destroy()
            except Exception:
                pass
            self._current_view = None

        p = self._palette
        pid = self._active_page
        if pid == "home":
            view: tk.Widget = HomeView(self._content_host, self, p)
        elif pid == "engines":
            view = EnginesKeysView(self._content_host, self, p)
        elif pid == "history":
            view = HistoryView(self._content_host, self, p)
        elif pid == "settings":
            view = SettingsView(self._content_host, self, p)
        elif pid == "modes":
            view = ModesAdvancedView(self._content_host, self, p)
        elif pid == "context":
            view = ContextsAdvancedView(self._content_host, self, p)
        elif pid == "debug":
            view = DiagnosticsView(self._content_host, self, p)
        else:
            view = HomeView(self._content_host, self, p)

        view.pack(fill="both", expand=True)
        self._current_view = view
        install_focus_rings(view, p)

    # ─── État & Auto-save immédiat ───────────────────────────────────────────

    def post_ui(self, fn: object) -> None:
        """Enfile un callback exécuté sur le thread principal Tk via ui_queue (100 % thread-safe)."""
        if callable(fn) and not self._destroyed:
            self.ui_queue.put(("run_ui", fn))

    def copy_to_clipboard(self, text: str) -> bool:
        """Copie du texte via la fenêtre racine persistante (survit à la fermeture des modales X11)."""
        try:
            if not self.root.winfo_exists():
                return False
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update_idletasks()
            return True
        except Exception:
            return False

    def save_and_apply_immediate(self) -> None:
        saved_ok = True
        try:
            self.controller.apply_config(self.config, persist=True)
        except Exception as exc:
            try:
                save_config(self.config)
            except Exception as save_exc:
                saved_ok = False
                self.notify(f"Erreur d'enregistrement : {str(save_exc or exc)[:90]}", "warning")
        if saved_ok:
            self._flash_saved()
        self.refresh_all_status()

    def update_config_field(self, field_name: str, value: object) -> None:
        setattr(self.config, field_name, value)
        if field_name == "toast_duration_scale":
            self.toast.apply_theme(self._palette, self.config.ui_scale, self.config.toast_duration_scale)
        self.save_and_apply_immediate()

    def _flash_saved(self) -> None:
        if self._save_flash_after_id is not None:
            try:
                self.root.after_cancel(self._save_flash_after_id)
            except Exception:
                pass
            self._after_ids.discard(self._save_flash_after_id)
            self._save_flash_after_id = None
        try:
            self._save_indicator.configure(text="Enregistré ✓")
            self._status_save_lbl.configure(text="✓ Enregistré")
            aid = self.root.after(2200, self._clear_saved_indicator)
            self._save_flash_after_id = aid
            self._after_ids.add(aid)
        except Exception:
            pass

    def _clear_saved_indicator(self) -> None:
        if self._save_flash_after_id is not None:
            self._after_ids.discard(self._save_flash_after_id)
            self._save_flash_after_id = None
        if not self._destroyed:
            try:
                self._save_indicator.configure(text="")
            except Exception:
                pass
            try:
                self._status_save_lbl.configure(text="")
            except Exception:
                pass

    def refresh_all_status(self) -> None:
        is_paused = self._is_controller_paused()
        badge = compute_engine_badge(self.config, self.controller, is_paused=is_paused)
        bg, fg = badge_colors_for_kind(badge.kind, self._palette)
        try:
            self._sidebar_badge.configure(fg_color=bg)
            self._sidebar_badge_lbl.configure(text=f"{badge.symbol}  {badge.label}", text_color=fg)
        except Exception:
            pass
        try:
            self._status_state_lbl.configure(
                text="⏸ EN PAUSE" if is_paused else "● PRÊT",
                text_color=self._palette.warning_text if is_paused else self._palette.success_text,
            )
            self._status_engine_lbl.configure(text=badge.detail or f"Moteur : {badge.label}")
        except Exception:
            pass
        try:
            self.tray.set_engine_label(badge.tooltip)
        except Exception:
            pass
        if isinstance(self._current_view, HomeView):
            try:
                self._current_view.refresh_status()
                self._current_view.refresh_banners()
            except Exception:
                pass

    def toggle_pause(self) -> None:
        new_paused = not self._is_controller_paused()
        self.controller.set_paused(new_paused)
        self.refresh_all_status()

    def set_advanced_mode(self, enabled: bool) -> None:
        self.config.advanced_mode = bool(enabled)
        self.save_and_apply_immediate()
        self._refresh_nav_visibility()
        if not self.config.advanced_mode and self._active_page not in self.get_visible_nav_ids():
            self._active_page = "settings"
            self._style_nav_buttons()
        self.rebuild_current_view()

    def set_theme_mode(self, theme_mode: str, *, rebuild: bool = True) -> None:
        self.config.theme_mode = theme_mode
        self._palette = resolve_theme_palette(theme_mode)
        ctk.set_appearance_mode("light" if self._palette.is_light else "dark")
        self.root.configure(fg_color=self._palette.window_bg)
        self.toast.apply_theme(self._palette, self.config.ui_scale, self.config.toast_duration_scale)
        self.save_and_apply_immediate()
        if rebuild:
            self._current_view = None
            self._shell.destroy()
            self._build_shell()
            self.show_page(self._active_page)
            self.refresh_all_status()

    def set_ui_scale(self, scale: float, *, rebuild: bool = True) -> None:
        self.config.ui_scale = max(0.85, min(1.5, float(scale)))
        try:
            ctk.set_widget_scaling(float(self.config.ui_scale))
        except Exception:
            pass
        self.toast.apply_theme(self._palette, self.config.ui_scale, self.config.toast_duration_scale)
        self.save_and_apply_immediate()
        if rebuild:
            self.rebuild_current_view()

    # ─── Gestion centralisée des téléchargements IA locale ───────────────────

    def get_local_download_state(self) -> dict[str, Any]:
        return dict(self._local_dl_state)

    def subscribe_local_download(self, listener: Any) -> None:
        if callable(listener) and listener not in self._local_dl_listeners:
            self._local_dl_listeners.append(listener)

    def unsubscribe_local_download(self, listener: Any) -> None:
        if listener in self._local_dl_listeners:
            self._local_dl_listeners.remove(listener)

    def _emit_local_download_state(self) -> None:
        snap = self.get_local_download_state()
        try:
            if hasattr(self, "_dl_sidebar_lbl") and self._dl_sidebar_lbl.winfo_exists():
                if snap["active"]:
                    self._dl_sidebar_lbl.configure(
                        text=f"⏸ En pause · {snap['percent']:.0f} %"
                        if snap["paused"]
                        else f"⬇ {snap['label'][:14]} · {snap['percent']:.0f} %"
                    )
                else:
                    self._dl_sidebar_lbl.configure(text="")
        except Exception:
            pass
        for cb in list(self._local_dl_listeners):
            try:
                cb(snap)
            except Exception:
                pass

    def start_local_model_download(
        self,
        model_id: str,
        label: str,
        size_label: str,
        *,
        allow_metered: bool = False,
        dialog_parent: Optional[tk.Misc] = None,
    ) -> bool:
        import logging

        dl_log = logging.getLogger("tuxthographe.local_download")
        local_ai = getattr(self.controller, "local_ai", None)
        if local_ai is None:
            self.notify("Gestionnaire hors-ligne indisponible.", "warning")
            return False
        if self._active_local_dl_handle is not None and not self._local_dl_state.get("paused"):
            self.notify("Un téléchargement est déjà en cours.", "info")
            return False

        handle = DownloadHandle()
        eff_metered = bool(allow_metered or getattr(self.config, "allow_metered_downloads", False))
        self._active_local_dl_handle = handle
        self._active_local_dl_id = model_id
        self._local_dl_state.update(
            {
                "active": True,
                "paused": False,
                "model_id": model_id,
                "label": label,
                "size_label": size_label,
                "allow_metered": eff_metered,
                "percent": float(self._local_dl_state.get("percent", 0.0) if self._local_dl_state.get("model_id") == model_id else 0.0),
                "speed_mb_s": 0.0,
                "status": "downloading",
                "status_text": f"Préparation de {label}…",
            }
        )
        self._emit_local_download_state()

        def _on_prog(prog: DownloadProgress) -> None:
            pct = max(0.0, min(100.0, float(prog.percent if prog.total_bytes else 0.0)))
            phase = "Moteur (1/2)" if str(prog.item_id).startswith("runtime:") else label
            if prog.status == "verifying":
                txt = f"Vérification de {phase}…"
            else:
                txt = f"{phase} · {pct:.0f} % · {prog.speed_mb_s:.1f} Mo/s"

            def _apply() -> None:
                if self._active_local_dl_handle is not handle:
                    return
                self._local_dl_state.update(
                    {
                        "percent": pct,
                        "speed_mb_s": float(prog.speed_mb_s),
                        "status": prog.status,
                        "status_text": txt,
                    }
                )
                self._emit_local_download_state()

            self.post_ui(_apply)

        def _worker() -> None:
            try:
                local_ai.install_tier(
                    model_id,
                    allow_metered=eff_metered,
                    handle=handle,
                    on_progress=_on_prog,
                )

                def _done() -> None:
                    if self._active_local_dl_handle is handle:
                        self._active_local_dl_handle = None
                        self._active_local_dl_id = ""
                    self._local_dl_state.update(
                        {
                            "active": False,
                            "paused": False,
                            "percent": 100.0,
                            "status": "completed",
                            "status_text": f"✓ {label} installé !",
                        }
                    )
                    self._emit_local_download_state()
                    self.notify(f"{label} est installé et prêt à l'emploi !", "success")
                    self.refresh_all_status()
                    if isinstance(self._current_view, EnginesKeysView):
                        try:
                            self._current_view.local_ai_panel.refresh_models_view()
                        except Exception:
                            pass

                self.post_ui(_done)
            except DownloadPausedError:
                dl_log.info("Téléchargement %s mis en pause.", model_id)

                def _paused() -> None:
                    if self._active_local_dl_handle is handle:
                        self._active_local_dl_handle = None
                    self._local_dl_state.update(
                        {
                            "active": True,
                            "paused": True,
                            "status": "paused",
                            "status_text": f"{label} en pause ({self._local_dl_state.get('percent', 0.0):.0f} %)",
                        }
                    )
                    self._emit_local_download_state()

                self.post_ui(_paused)
            except MeteredConnectionBlockedError:
                dl_log.info("Téléchargement %s bloqué (connexion limitée).", model_id)

                def _ask_metered() -> None:
                    if self._active_local_dl_handle is handle:
                        self._active_local_dl_handle = None
                        self._active_local_dl_id = ""
                    self._local_dl_state.update({"active": False, "paused": False, "status": "metered_blocked", "status_text": ""})
                    self._emit_local_download_state()
                    parent = dialog_parent if (dialog_parent is not None and dialog_parent.winfo_exists()) else self.root
                    MeteredDownloadConfirmModal(
                        parent,
                        item_label=label,
                        size_label=size_label or "données",
                        palette=self._palette,
                        ico_path=self.ico_path,
                        on_confirm=lambda: self.start_local_model_download(
                            model_id,
                            label,
                            size_label,
                            allow_metered=True,
                            dialog_parent=parent,
                        ),
                    )

                self.post_ui(_ask_metered)
            except Exception as exc:
                err_msg = str(exc)
                dl_log.warning("Erreur téléchargement %s: %s", model_id, err_msg)

                def _err(msg: str = err_msg) -> None:
                    if self._active_local_dl_handle is handle:
                        self._active_local_dl_handle = None
                        self._active_local_dl_id = ""
                    self._local_dl_state.update(
                        {
                            "active": False,
                            "paused": False,
                            "status": "error",
                            "status_text": f"Interrompu : {msg[:90]}",
                        }
                    )
                    self._emit_local_download_state()
                    self.notify(f"Installation interrompue : {msg[:100]}", "warning")

                self.post_ui(_err)

        threading.Thread(target=_worker, daemon=True, name=f"TuxDL-{model_id}").start()
        return True

    def pause_or_resume_local_download(self) -> None:
        st = self._local_dl_state
        if not st.get("active"):
            return
        if st.get("paused"):
            self.start_local_model_download(
                str(st.get("model_id", "")),
                str(st.get("label", "")),
                str(st.get("size_label", "")),
                allow_metered=bool(st.get("allow_metered", False)),
            )
        elif self._active_local_dl_handle is not None:
            self._active_local_dl_handle.pause()

    def cancel_local_download(self) -> None:
        if self._active_local_dl_handle is not None:
            self._active_local_dl_handle.cancel()
        else:
            # Si en pause (thread arrêté), nettoyer le fichier .part éventuel
            mid = str(self._local_dl_state.get("model_id", ""))
            if mid:
                try:
                    from tuxthographe.core.local_runtime import get_manifest_model_by_id

                    entry = get_manifest_model_by_id(mid)
                    if entry and entry.get("filename"):
                        part = self.config.get_models_dir() / "gguf" / (str(entry["filename"]) + ".part")
                        part.unlink(missing_ok=True)
                except Exception:
                    pass
        self._active_local_dl_handle = None
        self._active_local_dl_id = ""
        self._local_dl_state.update(
            {
                "active": False,
                "paused": False,
                "model_id": "",
                "status": "cancelled",
                "status_text": "",
                "percent": 0.0,
            }
        )
        self._emit_local_download_state()

    def notify(self, message: str, kind: str = "info") -> None:
        if self.config.show_toast:
            try:
                self.toast.show(message, kind, 2600)
            except Exception:
                pass

    # ─── Crash, Mises à jour & Modales ───────────────────────────────────────

    def get_pending_crash(self) -> Optional[dict[str, Any]]:
        return self._pending_crash

    def dismiss_pending_crash(self) -> None:
        self._pending_crash = None
        if self._crash_guard is not None and hasattr(self._crash_guard, "clear_pending_crash"):
            try:
                self._crash_guard.clear_pending_crash()
            except Exception:
                pass
        if isinstance(self._current_view, HomeView):
            self._current_view.refresh_banners()

    def get_available_update(self) -> Optional[UpdateCheckResult]:
        return self._available_update

    def _start_silent_update_check(self) -> None:
        if self._destroyed:
            return

        def _worker() -> None:
            try:
                checker = GitHubUpdateChecker(
                    interval_hours=self.config.update_check_interval_hours,
                    network_probe=getattr(self.controller, "network_probe", None),
                )
                res = checker.check_for_update(
                    current_version=__version__,
                    ignored_version=self.config.ignored_update_version,
                    allow_prerelease=bool(self.config.include_prerelease_updates),
                )
                if res.update_available and not self._destroyed:
                    self.ui_queue.put(("update_available", res))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def check_updates_manual(self) -> None:
        self.notify("Vérification des mises à jour…", "working")

        def _worker() -> None:
            try:
                checker = GitHubUpdateChecker(
                    interval_hours=self.config.update_check_interval_hours,
                    network_probe=getattr(self.controller, "network_probe", None),
                )
                res = checker.check_for_update(
                    current_version=__version__,
                    ignored_version="",
                    allow_prerelease=bool(self.config.include_prerelease_updates),
                    force=True,
                )
                if res.update_available:
                    self.ui_queue.put(("update_available", res))
                elif res.status == "silent_error":
                    self.ui_queue.put(
                        ("toast", ("Impossible de vérifier les mises à jour (hors-ligne ou serveur inaccessible).", "warning"))
                    )
                else:
                    self.ui_queue.put(("toast", ("Tu utilises déjà la dernière version.", "success")))
            except Exception:
                self.ui_queue.put(("toast", ("Impossible de vérifier les mises à jour pour le moment.", "warning")))

        threading.Thread(target=_worker, daemon=True).start()

    def open_wizard(self) -> None:
        if self._wizard is not None:
            try:
                if self._wizard.winfo_exists():
                    bring_toplevel_to_front(self._wizard, self.root, modal=False)
                    return
            except Exception:
                pass
        self._wizard = SetupWizard(
            self.root,
            self,
            palette=self._palette,
            ico_path=self.ico_path,
            on_finished=self.refresh_all_status,
        )

    def _collect_modal_snapshots(self) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        hw_snap: dict[str, Any] = {}
        net_snap: dict[str, Any] = {}
        local_snap: dict[str, Any] = {}
        if not bool(getattr(self.controller, "_is_real_ops", False)):
            return (hw_snap, net_snap, local_snap)
        try:
            hw_snap = probe_hardware(models_dir=self.config.get_models_dir()).to_dict()
        except Exception:
            hw_snap = {}
        net_probe = getattr(self.controller, "network_probe", None)
        if net_probe is not None and hasattr(net_probe, "get_status"):
            try:
                net_snap = net_probe.get_status().to_dict()
            except Exception:
                net_snap = {}
        local_ai = getattr(self.controller, "local_ai", None)
        if local_ai is not None and hasattr(local_ai, "get_status_snapshot"):
            try:
                local_snap = local_ai.get_status_snapshot()
            except Exception:
                local_snap = {}
        return (hw_snap, net_snap, local_snap)

    def _lift_if_open(self, attr_name: str) -> Optional[Any]:
        existing = getattr(self, attr_name, None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    bring_toplevel_to_front(existing, self.root, modal=False)
                    return existing
            except Exception:
                pass
            setattr(self, attr_name, None)
        return None

    def open_credits_modal(self) -> CreditsModal:
        existing = self._lift_if_open("_credits_modal")
        if existing is not None:
            return existing
        modal = CreditsModal(self.root, palette=self._palette, ico_path=self.ico_path)
        self._credits_modal = modal
        return modal

    def open_qr_modal(self) -> QRTransferModal:
        existing = self._lift_if_open("_qr_modal")
        if existing is not None:
            return existing
        modal = QRTransferModal(self.root, self.config, palette=self._palette, ico_path=self.ico_path)
        self._qr_modal = modal
        return modal

    def open_ai_help_modal(self, current_screen: str = "Accueil", last_error_code: str = "") -> AIHelpModal:
        existing = self._lift_if_open("_ai_help_modal")
        if existing is not None:
            return existing
        hw_snap, net_snap, local_snap = self._collect_modal_snapshots()
        modal = AIHelpModal(
            self.root,
            self.config,
            current_screen=current_screen,
            last_error_code=last_error_code or self.controller.get_last_error_code(),
            hardware_snapshot=hw_snap or None,
            network_snapshot=net_snap or None,
            local_ai_snapshot=local_snap or None,
            palette=self._palette,
            ico_path=self.ico_path,
        )
        self._ai_help_modal = modal
        return modal

    def open_error_modal(self, error_code: str, detail: str = "") -> ErrorCatalogModal:
        existing = self._lift_if_open("_error_modal")
        if existing is not None:
            return existing
        modal = ErrorCatalogModal(
            self.root,
            error_code,
            detail=detail,
            palette=self._palette,
            ico_path=self.ico_path,
            on_install_offline=lambda: self.show_page("engines"),
            on_open_ai_help=lambda code: self.open_ai_help_modal(current_screen=self._active_page, last_error_code=code),
            on_open_engines=lambda: self.show_page("engines"),
        )
        self._error_modal = modal
        return modal

    def open_crash_report_modal(self) -> CrashReportModal:
        return CrashReportModal(
            self.root,
            self.config,
            payload=self._pending_crash,
            is_crash=True,
            palette=self._palette,
            ico_path=self.ico_path,
            on_resolved=self.dismiss_pending_crash,
            on_notify=self.notify,
            post_ui=self.post_ui,
        )

    def open_bug_report_modal(self) -> CrashReportModal:
        existing = self._lift_if_open("_bug_modal")
        if existing is not None:
            return existing
        hw_snap, net_snap, local_snap = self._collect_modal_snapshots()
        env_snap: Optional[dict[str, Any]] = None
        if hw_snap or net_snap or local_snap:
            env_snap = {
                "hardware": hw_snap,
                "network": net_snap,
                "local_ai": local_snap,
            }
        modal = CrashReportModal(
            self.root,
            self.config,
            payload=None,
            is_crash=False,
            palette=self._palette,
            ico_path=self.ico_path,
            on_notify=self.notify,
            env_snapshot=env_snap,
            post_ui=self.post_ui,
        )
        self._bug_modal = modal
        return modal

    def open_update_modal(self) -> Optional[UpdateAvailableModal]:
        if self._available_update is None:
            return None
        existing = self._lift_if_open("_update_modal")
        if existing is not None:
            return existing

        def _start_exe_download(u: UpdateCheckResult, allow_metered: bool) -> None:
            self.notify("Téléchargement et vérification de la mise à jour…", "info")

            def _worker() -> None:
                try:
                    dl_handle = DownloadHandle()
                    self._update_dl_handle = dl_handle
                    ok, msg, _path = download_and_launch_github_update(
                        u,
                        allow_metered=allow_metered,
                        network_probe=getattr(self.controller, "network_probe", None),
                        handle=dl_handle,
                        launch=True,
                    )
                    self.ui_queue.put(("toast", (msg, "success" if ok else "warning")))
                except Exception as exc:
                    self.ui_queue.put(("toast", (f"Échec du téléchargement : {str(exc)[:100]}", "warning")))

            threading.Thread(target=_worker, daemon=True).start()

        def _run_update(u: UpdateCheckResult) -> None:
            is_frozen = bool(getattr(sys, "frozen", False))
            has_win_exe = bool(
                sys.platform == "win32"
                and u.asset is not None
                and u.asset.name.lower().endswith(".exe")
            )
            install_ps1 = Path(__file__).resolve().parents[2] / "installers" / "windows" / "install_windows.ps1"
            if has_win_exe and (is_frozen or not install_ps1.exists()):
                net_probe = getattr(self.controller, "network_probe", None)
                is_metered = False
                if net_probe is not None and hasattr(net_probe, "get_status"):
                    try:
                        is_metered = bool(net_probe.get_status().metered)
                    except Exception:
                        is_metered = False
                if is_metered:
                    size_mb = max(1, round((u.asset.size_bytes if u.asset else 0) / (1024 * 1024)))
                    MeteredDownloadConfirmModal(
                        self.root,
                        u.asset.name if u.asset else f"Tuxthographe {u.latest_version}",
                        f"~{size_mb} Mo",
                        palette=self._palette,
                        ico_path=self.ico_path,
                        on_confirm=lambda: _start_exe_download(u, allow_metered=True),
                    )
                    return
                _start_exe_download(u, allow_metered=False)
                return
            if is_frozen and u.release_url:
                try:
                    webbrowser.open(u.release_url)
                    self.notify("Page de téléchargement ouverte dans ton navigateur.", "info")
                except Exception:
                    self.notify("Ouvre la page GitHub Releases pour télécharger la mise à jour.", "warning")
                return
            ok, msg = launch_updater()
            self.notify(msg, "info" if ok else "warning")

        modal = UpdateAvailableModal(
            self.root,
            self._available_update,
            self.config,
            palette=self._palette,
            ico_path=self.ico_path,
            on_update=_run_update,
            on_ignored=lambda _v: self._clear_available_update(),
        )
        self._update_modal = modal
        return modal

    def _clear_available_update(self) -> None:
        self._available_update = None
        self.refresh_all_status()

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
        self._feedback_dialog = FeedbackDialog(
            master=self.root,
            controller=self.controller,
            active_window_snapshot=snap,
            linked_trace_id=linked_trace_id,
            ico_path=self.ico_path,
            on_open_main=self.show_window,
            palette=self._palette,
        )

    # ─── Boucle inter-threads ────────────────────────────────────────────────

    def _poll_queue(self) -> None:
        self._poll_after_id = None
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                self._handle_ui_event(kind, payload)
        except queue.Empty:
            pass
        self._schedule_poll()

    def _handle_ui_event(self, kind: str, payload: object) -> None:
        if kind == "run_ui" and callable(payload):
            try:
                payload()
            except Exception:
                pass
        elif kind == "toast" and isinstance(payload, tuple):
            msg, level = payload
            self.notify(str(msg), str(level))
        elif kind == "tray_state":
            self.tray.set_state(str(payload))
            self.refresh_all_status()
        elif kind == "history_updated":
            if isinstance(self._current_view, HistoryView):
                self._current_view.refresh()
            elif isinstance(self._current_view, HomeView):
                self._current_view.refresh_status()
        elif kind == "trace_recorded":
            if isinstance(self._current_view, DiagnosticsView):
                self._current_view.refresh()
        elif kind == "open_feedback":
            snap = payload if isinstance(payload, dict) else None
            self.open_feedback_dialog(source="tray", snapshot=snap)
        elif kind == "open_window":
            self.show_window()
        elif kind == "toggle_pause":
            self.toggle_pause()
        elif kind == "quit_app":
            self.quit_app()
        elif kind == "sandbox_ok" and isinstance(payload, tuple):
            orig, res = payload
            if isinstance(self._current_view, HomeView):
                self._current_view.on_sandbox_ok(str(orig), res)
        elif kind == "sandbox_error":
            if isinstance(self._current_view, HomeView):
                self._current_view.on_sandbox_error(payload)
        elif kind == "update_available" and isinstance(payload, UpdateCheckResult):
            self._available_update = payload
            self.refresh_all_status()
            self.notify(f"Mise à jour {payload.latest_version} disponible.", "info")
        elif kind == "export_report":
            try:
                md_path, _json_path = self.controller.export_debug_reports()
                self.notify(f"Rapport exporté : {md_path.name}", "success")
                safe_open_path(md_path.parent)
            except Exception as exc:
                self.notify(f"Impossible d'exporter le rapport : {str(exc)[:90]}", "warning")
        elif kind == "hotkey_status" and isinstance(payload, list) and payload:
            self.notify("Certains raccourcis sont déjà utilisés par une autre application.", "warning")

    # ─── Cycle de vie ────────────────────────────────────────────────────────

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_to_tray(self) -> None:
        if self._enable_tray and self.tray.started:
            self.root.withdraw()
            if not self.config.tray_hint_shown:
                self.config.tray_hint_shown = True
                self.save_and_apply_immediate()
                self.notify(
                    "Tuxthographe reste actif près de l'horloge. Clique sur son icône pour le rouvrir.",
                    "info",
                )
            elif self.config.show_toast:
                self.notify("Tuxthographe reste actif en arrière-plan.", "info")
        else:
            self.quit_app()

    def quit_app(self, force: bool = False) -> None:
        del force  # Auto-save immédiat : aucune perte possible
        if self._destroyed:
            return
        self._destroyed = True
        self._update_cancel_event.set()
        for h_attr in ("_update_dl_handle", "_active_local_dl_handle"):
            hdl = getattr(self, h_attr, None)
            if hdl is not None:
                try:
                    hdl.cancel()
                except Exception:
                    pass
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except Exception:
                pass
            self._poll_after_id = None
        for aid in list(self._after_ids):
            try:
                self.root.after_cancel(aid)
            except Exception:
                pass
        self._after_ids.clear()
        try:
            self.controller.stop_hotkeys()
        except Exception:
            pass
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.toast.destroy()
        except Exception:
            pass
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()
