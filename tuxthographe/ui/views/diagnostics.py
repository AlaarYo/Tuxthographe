"""Vue Diagnostic & Traces (Mode Avancé uniquement)."""

from __future__ import annotations

import tkinter as tk
from typing import Any

import customtkinter as ctk

from tuxthographe.feedback_ui import DebugReportsTab
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import UI_FONT, checkbox_colors


class DiagnosticsView(ctk.CTkScrollableFrame):
    """Encapsule DebugReportsTab et le commutateur de mode test."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._build()

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config
        top = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        top.pack(fill="x", padx=4, pady=(0, 8))
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=10)

        test_var = tk.BooleanVar(value=bool(cfg.test_mode))

        def _toggle_test() -> None:
            self.app.update_config_field("test_mode", test_var.get())
            try:
                self.app.tray.set_test_mode(test_var.get())
            except Exception:
                pass

        ctk.CTkCheckBox(
            row,
            text="Mode test (clic gauche tray → retour test)",
            variable=test_var,
            command=_toggle_test,
            **checkbox_colors(p),
        ).pack(side="left")

        ctk.CTkButton(
            row,
            text="Ouvrir le formulaire retour",
            height=30,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self.app.open_feedback_dialog(source="debug_view"),
        ).pack(side="right")

        host = ctk.CTkFrame(self, fg_color="transparent")
        host.pack(fill="both", expand=True, padx=4)

        def _copy_text(txt: str) -> None:
            if hasattr(self.app, "copy_to_clipboard"):
                self.app.copy_to_clipboard(txt)
            else:
                self.clipboard_clear()
                self.clipboard_append(txt)
            self.app.notify("Copié dans le presse-papier.", "info")

        def _on_status(msg: str, kind_or_color: str = "info") -> None:
            if kind_or_color in ("info", "success", "warning", "error", "working"):
                kind = kind_or_color
            elif kind_or_color == p.success_text:
                kind = "success"
            elif kind_or_color == p.warning_text:
                kind = "warning"
            elif kind_or_color == p.danger_text:
                kind = "error"
            else:
                kind = "info"
            self.app.notify(msg, kind)

        self.debug_tab = DebugReportsTab(
            parent=host,
            controller=self.app.controller,
            on_new_feedback=lambda trace_id="": self.app.open_feedback_dialog(
                source="debug_tab", linked_trace_id=trace_id
            ),
            on_export_reports=lambda: self.app.controller.export_debug_reports(),
            on_copy_text=_copy_text,
            on_status=_on_status,
            palette=p,
        )

    def refresh(self) -> None:
        try:
            self.debug_tab.refresh()
        except Exception:
            pass
