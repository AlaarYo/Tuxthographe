"""Vue Historique (Mode Simple) : recherche, filtres, diff lisible et ajout à l'empreinte de style."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Any, Optional

import customtkinter as ctk

from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import UI_FONT, render_diff_into_textbox


class HistoryView(ctk.CTkFrame):
    """Historique des corrections avec diff accessible."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._filter_mode = "Tout"
        self._clear_btn: Optional[ctk.CTkButton] = None
        self._build()

    def _build(self) -> None:
        p = self._palette
        top = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        top.pack(fill="x", padx=4, pady=(0, 10))
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=12)

        self._search_entry = ctk.CTkEntry(
            row,
            placeholder_text="Rechercher dans l'historique…",
            height=34,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        self._search_entry.pack(side="left", fill="x", expand=True)
        self._search_entry.bind("<KeyRelease>", lambda _e: self.refresh())

        self._filter_seg = ctk.CTkSegmentedButton(
            row,
            values=["Tout", "Corrections", "Reformulations"],
            selected_color=p.accent,
            selected_hover_color=p.accent_hover,
            unselected_color=p.btn_secondary_bg,
            text_color=p.text_on_accent,
            command=self._on_filter_change,
        )
        self._filter_seg.set("Tout")
        self._filter_seg.pack(side="left", padx=(10, 0))

        # Q5.6 : bouton Effacer rangé uniquement en Mode Avancé (évite un clic accidentel en Mode Simple)
        if self.app.config.advanced_mode:
            self._clear_btn = ctk.CTkButton(
                row,
                text="Effacer",
                width=82,
                height=34,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self._clear_history,
            )
            self._clear_btn.pack(side="left", padx=(10, 0))

        self._list_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._list_scroll.pack(fill="both", expand=True, padx=4)
        self.refresh()

    def _on_filter_change(self, val: str) -> None:
        self._filter_mode = val
        self.refresh()

    def _clear_history(self) -> None:
        if not messagebox.askyesno("Effacer l'historique", "Supprimer toutes les entrées de l'historique ?"):
            return
        self.app.controller.clear_history()
        self.refresh()

    def refresh(self) -> None:
        for child in self._list_scroll.winfo_children():
            child.destroy()
        p = self._palette
        cfg = self.app.config
        query = self._search_entry.get().strip().lower()
        entries = self.app.controller.get_history_snapshot()

        filtered = []
        for e in entries:
            if self._filter_mode == "Corrections" and e.mode_name != "fast":
                continue
            if self._filter_mode == "Reformulations" and e.mode_name != "reformulate":
                continue
            if query and query not in e.original_text.lower() and query not in e.corrected_text.lower():
                continue
            filtered.append(e)

        if not filtered:
            ctk.CTkLabel(
                self._list_scroll,
                text="Aucune correction enregistrée pour le moment.",
                font=(UI_FONT, 13),
                text_color=p.text_muted,
            ).pack(pady=28)
            return

        for entry in filtered[:50]:
            card = ctk.CTkFrame(
                self._list_scroll,
                fg_color=p.surface,
                corner_radius=10,
                border_width=p.border_width,
                border_color=p.border,
            )
            card.pack(fill="x", pady=5)

            hdr = ctk.CTkFrame(card, fg_color="transparent")
            hdr.pack(fill="x", padx=14, pady=(10, 4))
            kind_lbl = "Correction" if entry.mode_name == "fast" else "Reformulation"
            title = f"{kind_lbl} · {entry.timestamp}"
            if cfg.advanced_mode:
                title += f" · {entry.model} · {entry.latency_ms} ms"
            ctk.CTkLabel(
                hdr,
                text=title,
                font=(UI_FONT, 11, "bold"),
                text_color=p.text_secondary,
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

            diff_box = ctk.CTkTextbox(
                card,
                height=64,
                font=(UI_FONT, 12),
                fg_color=p.input_bg,
                text_color=p.text_primary,
                border_width=p.border_width,
                border_color=p.border,
            )
            diff_box.pack(fill="x", padx=14, pady=(0, 8))
            tk_txt = getattr(diff_box, "_textbox", None)
            if tk_txt is not None:
                render_diff_into_textbox(
                    tk_txt,
                    entry.original_text,
                    entry.corrected_text,
                    palette=p,
                    accessible_markers=bool(cfg.accessible_diff_markers),
                )
            else:
                diff_box.insert("1.0", entry.corrected_text)
                diff_box.configure(state="disabled")

            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.pack(fill="x", padx=14, pady=(0, 10))
            ctk.CTkButton(
                btns,
                text="Copier le corrigé",
                height=28,
                width=128,
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=lambda t=entry.corrected_text: self._copy(t),
            ).pack(side="left")
            ctk.CTkButton(
                btns,
                text="Copier l'original",
                height=28,
                width=128,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=lambda t=entry.original_text: self._copy(t),
            ).pack(side="left", padx=(8, 0))

            if cfg.style_footprint_enabled:
                ctk.CTkButton(
                    btns,
                    text="Ajouter à mon empreinte",
                    height=28,
                    fg_color=p.btn_secondary_bg,
                    hover_color=p.btn_secondary_hover,
                    text_color=p.btn_secondary_text,
                    command=lambda en=entry: self._add_footprint(en),
                ).pack(side="right")

    def _copy(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.app.notify("Copié dans le presse-papier.", "info")

    def _add_footprint(self, entry: Any) -> None:
        prof = getattr(entry, "profile_id", "default") or "default"
        ok = self.app.config.add_style_footprint_example(entry, profile_id=prof)
        if ok:
            self.app.save_and_apply_immediate()
            self.app.notify("Exemple ajouté à votre empreinte de style.", "success")
        else:
            self.app.notify("Limite atteinte ou exemple déjà présent.", "warning")
