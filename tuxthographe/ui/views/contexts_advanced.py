"""Vue Contextes & Profils (Mode Avancé uniquement)."""

from __future__ import annotations

import tkinter as tk
from typing import Any

import customtkinter as ctk

from tuxthographe.config import ContextProfile, default_profiles
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import UI_FONT, checkbox_colors


class ContextsAdvancedView(ctk.CTkScrollableFrame):
    """Gestion des profils applicatifs, mots-clés et confidentialité navigateur."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._build()

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config

        opts = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        opts.pack(fill="x", padx=4, pady=(0, 12))
        ctk.CTkLabel(
            opts,
            text="Options contextuelles",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(14, 6))

        url_var = tk.BooleanVar(value=bool(cfg.read_browser_url))
        ctk.CTkCheckBox(
            opts,
            text="Lire l'URL active du navigateur pour adapter le ton",
            variable=url_var,
            command=lambda: self.app.update_config_field("read_browser_url", url_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=3)

        title_var = tk.BooleanVar(value=bool(cfg.send_window_title_to_ai))
        ctk.CTkCheckBox(
            opts,
            text="Envoyer le titre de la fenêtre au service d'IA",
            variable=title_var,
            command=lambda: self.app.update_config_field("send_window_title_to_ai", title_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=3)

        sub_var = tk.BooleanVar(value=bool(cfg.auto_submit_ai_prompt))
        ctk.CTkCheckBox(
            opts,
            text="Valider automatiquement (Entrée) dans les chats d'IA",
            variable=sub_var,
            command=lambda: self.app.update_config_field("auto_submit_ai_prompt", sub_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(3, 14))

        self._profiles_box = ctk.CTkFrame(self, fg_color="transparent")
        self._profiles_box.pack(fill="x", padx=4)
        self._render_profiles()

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=4, pady=10)
        ctk.CTkButton(
            btns,
            text="Ajouter un profil",
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._add_profile,
        ).pack(side="left")
        ctk.CTkButton(
            btns,
            text="Réinitialiser les profils par défaut",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._reset_profiles,
        ).pack(side="left", padx=(8, 0))

    def _render_profiles(self) -> None:
        for child in self._profiles_box.winfo_children():
            child.destroy()
        p = self._palette
        for idx, prof in enumerate(self.app.config.profiles):
            card = ctk.CTkFrame(
                self._profiles_box,
                fg_color=p.surface,
                corner_radius=4,
                border_width=p.border_width,
                border_color=p.border,
            )
            card.pack(fill="x", pady=5)

            hdr = ctk.CTkFrame(card, fg_color="transparent")
            hdr.pack(fill="x", padx=14, pady=(10, 4))
            lbl_entry = ctk.CTkEntry(hdr, width=200, fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
            lbl_entry.insert(0, prof.label)
            lbl_entry.pack(side="left")
            ctk.CTkLabel(hdr, text=f"id: {prof.id}", font=(UI_FONT, 11), text_color=p.text_muted).pack(side="left", padx=10)

            kw_entry = ctk.CTkEntry(card, placeholder_text="Mots-clés séparés par des virgules", fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
            kw_entry.insert(0, ", ".join(prof.keywords))
            kw_entry.pack(fill="x", padx=14, pady=4)

            ins_box = ctk.CTkTextbox(card, height=58, font=(UI_FONT, 12), fg_color=p.input_bg, text_color=p.text_primary, border_width=p.border_width, border_color=p.border)
            ins_box.insert("1.0", prof.instruction)
            ins_box.pack(fill="x", padx=14, pady=4)

            def _save_prof(pr: ContextProfile = prof, le=lbl_entry, ke=kw_entry, ib=ins_box) -> None:
                pr.label = le.get().strip() or pr.label
                pr.keywords = [k.strip().lower() for k in ke.get().split(",") if k.strip()]
                pr.instruction = ib.get("1.0", "end-1c").strip()
                self.app.save_and_apply_immediate()

            def _del_prof(i: int = idx) -> None:
                if len(self.app.config.profiles) > 1:
                    self.app.config.profiles.pop(i)
                    self.app.save_and_apply_immediate()
                    self._render_profiles()

            bar = ctk.CTkFrame(card, fg_color="transparent")
            bar.pack(fill="x", padx=14, pady=(2, 10))
            ctk.CTkButton(bar, text="Enregistrer", width=110, height=28, fg_color=p.btn_secondary_bg, text_color=p.btn_secondary_text, command=_save_prof).pack(side="left")
            if prof.id != "default":
                ctk.CTkButton(bar, text="Supprimer", width=90, height=28, fg_color=p.btn_secondary_bg, text_color=p.danger_text, command=_del_prof).pack(side="right")

    def _add_profile(self) -> None:
        existing = {pr.id for pr in self.app.config.profiles}
        n = 1
        while f"custom_{n}" in existing:
            n += 1
        self.app.config.profiles.insert(
            max(0, len(self.app.config.profiles) - 1),
            ContextProfile(id=f"custom_{n}", label=f"Profil {n}", keywords=[], instruction=""),
        )
        self.app.save_and_apply_immediate()
        self._render_profiles()

    def _reset_profiles(self) -> None:
        self.app.config.profiles = default_profiles()
        self.app.save_and_apply_immediate()
        self._render_profiles()
