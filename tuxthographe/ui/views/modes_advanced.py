"""Vue Modes & Prompts (Mode Avancé uniquement)."""

from __future__ import annotations

import tkinter as tk
from typing import Any

import customtkinter as ctk

from tuxthographe.config import (
    ON_WINDOW_LEFT_MODES,
    POWER_LEVELS,
    PROVIDER_CHOICES,
    ZERO_SELECTION_MODES,
)
from tuxthographe.core.natural_style import get_style_ui_copy
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import (
    MONO_FONT,
    UI_FONT,
    _LEFT_ID_TO_LABEL,
    _LEFT_LABEL_TO_ID,
    _POWER_ID_TO_LABEL,
    _POWER_LABEL_TO_ID,
    _PROVIDER_ID_TO_LABEL,
    _PROVIDER_LABEL_TO_ID,
    _ZERO_ID_TO_LABEL,
    _ZERO_LABEL_TO_ID,
    option_menu_colors,
    segmented_button_colors,
)


class ModesAdvancedView(ctk.CTkScrollableFrame):
    """Réglage fin des 2 modes (modèles, réflexion, prompts bruts, Zéro Sélection)."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._current_mode = "fast"
        self._build()

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config

        seg = ctk.CTkSegmentedButton(
            self,
            values=["Correction rapide", "Reformulation"],
            **segmented_button_colors(p),
            command=self._switch_mode,
        )
        seg.set("Correction rapide")
        seg.pack(fill="x", padx=4, pady=(0, 10))

        self._form_card = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._form_card.pack(fill="x", padx=4, pady=(0, 12))
        self._render_mode_form()

        # Comportement fenêtre & Zéro Sélection
        beh = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        beh.pack(fill="x", padx=4, pady=(0, 12))
        ctk.CTkLabel(
            beh,
            text="Sélection automatique & changement de fenêtre",
            font=(UI_FONT, 14, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(14, 8))

        r1 = ctk.CTkFrame(beh, fg_color="transparent")
        r1.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(r1, text="Mode Zéro Sélection :", width=190, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        zmenu = ctk.CTkOptionMenu(
            r1,
            values=[lbl for _, lbl in ZERO_SELECTION_MODES],
            command=lambda lbl: self.app.update_config_field("zero_selection_mode", _ZERO_LABEL_TO_ID.get(lbl, "smart")),
            **option_menu_colors(p),
        )
        zmenu.set(_ZERO_ID_TO_LABEL.get(cfg.zero_selection_mode, ZERO_SELECTION_MODES[0][1]))
        zmenu.pack(side="left", fill="x", expand=True)

        r2 = ctk.CTkFrame(beh, fg_color="transparent")
        r2.pack(fill="x", padx=18, pady=(4, 14))
        ctk.CTkLabel(r2, text="Si fenêtre quittée :", width=190, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        lmenu = ctk.CTkOptionMenu(
            r2,
            values=[lbl for _, lbl in ON_WINDOW_LEFT_MODES],
            command=lambda lbl: self.app.update_config_field("on_window_left", _LEFT_LABEL_TO_ID.get(lbl, "paste_on_return")),
            **option_menu_colors(p),
        )
        lmenu.set(_LEFT_ID_TO_LABEL.get(cfg.on_window_left, ON_WINDOW_LEFT_MODES[0][1]))
        lmenu.pack(side="left", fill="x", expand=True)

    def _switch_mode(self, label: str) -> None:
        self._current_mode = "fast" if label == "Correction rapide" else "reformulate"
        self._render_mode_form()

    def _render_mode_form(self) -> None:
        for child in self._form_card.winfo_children():
            child.destroy()
        p = self._palette
        cfg = self.app.config
        mcfg = cfg.fast_mode if self._current_mode == "fast" else cfg.reformulate_mode

        ctk.CTkLabel(
            self._form_card,
            text=f"Paramètres — {mcfg.label}",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(14, 10))

        row1 = ctk.CTkFrame(self._form_card, fg_color="transparent")
        row1.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(row1, text="Fournisseur :", width=150, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        prov_choices = ["Hériter du principal"] + [lbl for _, lbl in PROVIDER_CHOICES]
        prov_menu = ctk.CTkOptionMenu(row1, values=prov_choices, width=220, **option_menu_colors(p))
        prov_menu.set(_PROVIDER_ID_TO_LABEL.get(mcfg.provider, "Hériter du principal") if mcfg.provider else "Hériter du principal")
        prov_menu.pack(side="left")

        row2 = ctk.CTkFrame(self._form_card, fg_color="transparent")
        row2.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(row2, text="Modèle :", width=150, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        model_entry = ctk.CTkEntry(row2, fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
        model_entry.insert(0, mcfg.model)
        model_entry.pack(side="left", fill="x", expand=True)

        row3 = ctk.CTkFrame(self._form_card, fg_color="transparent")
        row3.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(row3, text="Réflexion :", width=150, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        pow_menu = ctk.CTkOptionMenu(row3, values=[lbl for _, lbl in POWER_LEVELS], width=220, **option_menu_colors(p))
        pow_menu.set(_POWER_ID_TO_LABEL.get(mcfg.power_level, POWER_LEVELS[1][1]))
        pow_menu.pack(side="left")

        row4 = ctk.CTkFrame(self._form_card, fg_color="transparent")
        row4.pack(fill="x", padx=18, pady=4)
        ctk.CTkLabel(row4, text="Température :", width=150, anchor="w", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
        temp_entry = ctk.CTkEntry(row4, width=90, fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
        temp_entry.insert(0, str(mcfg.temperature))
        temp_entry.pack(side="left")
        ctk.CTkLabel(row4, text="Tokens max :", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left", padx=(20, 8))
        tok_entry = ctk.CTkEntry(row4, width=90, fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
        tok_entry.insert(0, str(mcfg.max_output_tokens))
        tok_entry.pack(side="left")

        ctk.CTkLabel(
            self._form_card,
            text="Prompt système :",
            font=(UI_FONT, 12, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(10, 4))

        prompt_box = ctk.CTkTextbox(
            self._form_card,
            height=180,
            font=(MONO_FONT, 11),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        prompt_box.pack(fill="x", padx=18, pady=(0, 10))
        prompt_box.insert("1.0", mcfg.system_prompt)

        # Q2.2 : Bouton explicite « Appliquer le nouveau prompt naturel » si prompt perso
        if self._current_mode == "reformulate" and cfg.has_custom_reformulate_prompt():
            copy_nat = get_style_ui_copy()["natural_style"]
            notice = ctk.CTkFrame(self._form_card, fg_color=p.accent_subtle, corner_radius=4)
            notice.pack(fill="x", padx=18, pady=(0, 10))
            ctk.CTkLabel(
                notice,
                text=copy_nat["custom_prompt_notice"],
                font=(UI_FONT, 11),
                text_color=p.accent_text,
                wraplength=600,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=12, pady=(8, 4))

            def _apply_nat() -> None:
                cfg.apply_natural_reformulate_prompt()
                self.app.save_and_apply_immediate()
                self._render_mode_form()
                self.app.notify("Nouveau prompt naturel appliqué.", "success")

            ctk.CTkButton(
                notice,
                text=copy_nat["apply_prompt_button"],
                height=30,
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=_apply_nat,
            ).pack(anchor="w", padx=12, pady=(0, 8))

        def _save_mode() -> None:
            raw_prov = prov_menu.get()
            mcfg.provider = "" if raw_prov == "Hériter du principal" else _PROVIDER_LABEL_TO_ID.get(raw_prov, "")
            mcfg.model = model_entry.get().strip() or mcfg.model
            mcfg.power_level = _POWER_LABEL_TO_ID.get(pow_menu.get(), mcfg.power_level)
            invalid_fields: list[str] = []
            try:
                mcfg.temperature = max(0.0, min(2.0, float(temp_entry.get().replace(",", "."))))
            except ValueError:
                temp_entry.delete(0, "end")
                temp_entry.insert(0, str(mcfg.temperature))
                invalid_fields.append("température")
            try:
                mcfg.max_output_tokens = max(128, min(32768, int(tok_entry.get())))
            except ValueError:
                tok_entry.delete(0, "end")
                tok_entry.insert(0, str(mcfg.max_output_tokens))
                invalid_fields.append("tokens max")
            mcfg.system_prompt = prompt_box.get("1.0", "end-1c")
            self.app.save_and_apply_immediate()
            if invalid_fields:
                self.app.notify(
                    f"Valeur invalide ignorée ({', '.join(invalid_fields)}) — valeur précédente restaurée.",
                    "warning",
                )

        ctk.CTkButton(
            self._form_card,
            text="Enregistrer ce mode",
            height=34,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=_save_mode,
        ).pack(anchor="w", padx=18, pady=(0, 14))
