"""Fenêtre principale modulaire TuxthographeApp v0.5 (Mode Simple 4 vues / Avancé 7 vues)."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from typing import Any, Optional

import customtkinter as ctk

from tuxthographe import __version__
from tuxthographe.config import AppConfig, get_config_path, save_config
from tuxthographe.controller import TuxthographeController
from tuxthographe.feedback_ui import FeedbackDialog, _apply_window_icon
from tuxthographe.icon_art import create_tux_icon, save_tux_ico
from tuxthographe.theme import ThemePalette, resolve_theme_palette
from tuxthographe.toast import StatusToast
from tuxthographe.tray_icon import TrayManager
from tuxthographe.ui.helpers import UI_FONT, badge_colors_for_kind, compute_engine_badge
from tuxthographe.ui.modals import (
    AIHelpModal,
    CrashReportModal,
    ErrorCatalogModal,
    QRTransferModal,
    UpdateAvailableModal,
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
from tuxthographe.updater import GitHubUpdateChecker, UpdateCheckResult, launch_updater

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
        self._after_ids: list[str] = []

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
            is_paused=lambda: bool(getattr(self.controller, "is_paused", False)),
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

        if self._start_minimized and self._enable_tray:
            self.root.withdraw()

        self._schedule_after(60, self._poll_queue)

        # Premier lancement : Tutoriel 4 étapes
        if not self.config.wizard_completed and not self._start_minimized:
            self._schedule_after(180, self.open_wizard)

        # Vérification silencieuse des mises à jour au démarrage (hors mocks)
        if self.config.auto_check_updates and getattr(getattr(self.controller, "_ops", None), "IS_PLATFORM_MODULE", False) is True:
            self._schedule_after(5000, self._start_silent_update_check)

    @property
    def palette(self) -> ThemePalette:
        return self._palette

    def _schedule_after(self, delay_ms: int, callback) -> None:
        if self._destroyed:
            return
        try:
            aid = self.root.after(delay_ms, callback)
            self._after_ids.append(aid)
        except Exception:
            pass

    def _ensure_ico(self) -> Optional[Path]:
        try:
            assets_ico = Path(__file__).resolve().parents[2] / "assets" / "tux_professor.ico"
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

        self._sidebar = ctk.CTkFrame(
            self._shell,
            width=226,
            corner_radius=0,
            fg_color=p.sidebar_bg,
        )
        self._sidebar.pack(side="left", fill="y")
        self._sidebar.pack_propagate(False)

        brand = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(18, 12))
        ctk.CTkLabel(brand, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
        b_txt = ctk.CTkFrame(brand, fg_color="transparent")
        b_txt.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(b_txt, text="Tuxthographe", font=(UI_FONT, 15, "bold"), text_color=p.text_primary, anchor="w").pack(fill="x")
        ctk.CTkLabel(b_txt, text=f"v{__version__}", font=(UI_FONT, 11), text_color=p.text_muted, anchor="w").pack(fill="x")

        # Badge moteur permanent dans la barre latérale
        self._sidebar_badge = ctk.CTkFrame(self._sidebar, corner_radius=12)
        self._sidebar_badge.pack(fill="x", padx=14, pady=(0, 12))
        self._sidebar_badge_lbl = ctk.CTkLabel(
            self._sidebar_badge,
            text="",
            font=(UI_FONT, 11, "bold"),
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
                height=38,
                anchor="w",
                corner_radius=8,
                font=(UI_FONT, 13),
                fg_color="transparent",
                hover_color=p.nav_hover_bg,
                text_color=p.nav_inactive_text,
                command=lambda pid=page_id: self.show_page(pid),
            )
            self._nav_buttons[page_id] = btn

        self._refresh_nav_visibility()

        # Bas de barre latérale : statut auto-save + Aide IA
        sb_foot = ctk.CTkFrame(self._sidebar, fg_color="transparent")
        sb_foot.pack(side="bottom", fill="x", padx=12, pady=12)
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
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self.open_ai_help_modal(current_screen=self._active_page),
        ).pack(fill="x")

        self._content_host = ctk.CTkFrame(self._shell, fg_color="transparent")
        self._content_host.pack(side="left", fill="both", expand=True, padx=14, pady=14)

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
        for pid, btn in self._nav_buttons.items():
            if pid == self._active_page:
                btn.configure(fg_color=p.nav_active_bg, text_color=p.nav_active_text, font=(UI_FONT, 13, "bold"))
            else:
                btn.configure(fg_color="transparent", text_color=p.nav_inactive_text, font=(UI_FONT, 13))

    def _bind_shortcuts(self) -> None:
        for idx, (pid, _, _) in enumerate(SIMPLE_NAV_ITEMS + ADVANCED_NAV_ITEMS, start=1):
            self.root.bind(
                f"<Control-Key-{idx}>",
                lambda _e, target=pid: self.show_page(target) if target in self.get_visible_nav_ids() else None,
            )
        self.root.bind("<F1>", lambda _e: self.open_ai_help_modal(current_screen=self._active_page))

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

    # ─── État & Auto-save immédiat ───────────────────────────────────────────

    def save_and_apply_immediate(self) -> None:
        try:
            self.controller.apply_config(self.config, persist=True)
        except Exception:
            try:
                save_config(self.config)
            except Exception:
                pass
        self._flash_saved()
        self.refresh_all_status()

    def update_config_field(self, field_name: str, value: object) -> None:
        setattr(self.config, field_name, value)
        self.save_and_apply_immediate()

    def _flash_saved(self) -> None:
        try:
            self._save_indicator.configure(text="Enregistré ✓")
            self._schedule_after(2200, lambda: self._clear_saved_indicator())
        except Exception:
            pass

    def _clear_saved_indicator(self) -> None:
        if not self._destroyed:
            try:
                self._save_indicator.configure(text="")
            except Exception:
                pass

    def refresh_all_status(self) -> None:
        is_paused = bool(getattr(self.controller, "is_paused", False))
        badge = compute_engine_badge(self.config, self.controller, is_paused=is_paused)
        bg, fg = badge_colors_for_kind(badge.kind, self._palette)
        try:
            self._sidebar_badge.configure(fg_color=bg)
            self._sidebar_badge_lbl.configure(text=f"{badge.symbol}  {badge.label}", text_color=fg)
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
        new_paused = not bool(getattr(self.controller, "is_paused", False))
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
                    include_prereleases=bool(self.config.include_prerelease_updates),
                )
                res = checker.check_for_update(
                    current_version=__version__,
                    ignored_version=self.config.ignored_update_version,
                    min_interval_hours=self.config.update_check_interval_hours,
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
                    include_prereleases=bool(self.config.include_prerelease_updates),
                )
                res = checker.check_for_update(
                    current_version=__version__,
                    ignored_version="",
                    force=True,
                )
                if res.update_available:
                    self.ui_queue.put(("update_available", res))
                else:
                    self.ui_queue.put(("toast", ("Vous utilisez déjà la dernière version.", "success")))
            except Exception:
                self.ui_queue.put(("toast", ("Impossible de vérifier les mises à jour pour le moment.", "warning")))

        threading.Thread(target=_worker, daemon=True).start()

    def open_wizard(self) -> None:
        if self._wizard is not None:
            try:
                if self._wizard.winfo_exists():
                    self._wizard.lift()
                    self._wizard.focus_force()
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

    def open_qr_modal(self) -> QRTransferModal:
        return QRTransferModal(self.root, self.config, palette=self._palette, ico_path=self.ico_path)

    def open_ai_help_modal(self, current_screen: str = "Accueil", last_error_code: str = "") -> AIHelpModal:
        return AIHelpModal(
            self.root,
            self.config,
            current_screen=current_screen,
            last_error_code=last_error_code or self.controller.get_last_error_code(),
            palette=self._palette,
            ico_path=self.ico_path,
        )

    def open_error_modal(self, error_code: str, detail: str = "") -> ErrorCatalogModal:
        return ErrorCatalogModal(
            self.root,
            error_code,
            detail=detail,
            palette=self._palette,
            ico_path=self.ico_path,
            on_install_offline=lambda: self.show_page("engines"),
            on_open_ai_help=lambda code: self.open_ai_help_modal(current_screen=self._active_page, last_error_code=code),
            on_open_engines=lambda: self.show_page("engines"),
        )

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
        )

    def open_bug_report_modal(self) -> CrashReportModal:
        return CrashReportModal(
            self.root,
            self.config,
            payload=None,
            is_crash=False,
            palette=self._palette,
            ico_path=self.ico_path,
            on_notify=self.notify,
        )

    def open_update_modal(self) -> Optional[UpdateAvailableModal]:
        if self._available_update is None:
            return None
        return UpdateAvailableModal(
            self.root,
            self._available_update,
            self.config,
            palette=self._palette,
            ico_path=self.ico_path,
            on_update=lambda _u: launch_updater(),
            on_ignored=lambda _v: self._clear_available_update(),
        )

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
        if self._destroyed:
            return
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                self._handle_ui_event(kind, payload)
        except queue.Empty:
            pass
        self._schedule_after(60, self._poll_queue)

    def _handle_ui_event(self, kind: str, payload: object) -> None:
        if kind == "toast" and isinstance(payload, tuple):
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

    # ─── Cycle de vie ────────────────────────────────────────────────────────

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_to_tray(self) -> None:
        if self._enable_tray:
            self.root.withdraw()
            if not self.config.tray_hint_shown:
                self.config.tray_hint_shown = True
                self.save_and_apply_immediate()
                self.notify(
                    "Tuxthographe reste actif près de l'horloge. Cliquez sur son icône pour le rouvrir.",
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
        for aid in self._after_ids:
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
