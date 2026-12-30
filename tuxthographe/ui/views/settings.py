"""Vue Réglages (Mode Simple + interrupteur Options avancées)."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Any

import customtkinter as ctk

from tuxthographe.config import (
    export_portable_config,
    get_autostart,
    get_config_path,
    import_portable_config,
    set_autostart,
)
from tuxthographe.core.natural_style import get_style_ui_copy
from tuxthographe.core.privacy import (
    SUGGESTED_PRIVACY_BLACKLIST_APPS,
    SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS,
)
from tuxthographe.logging_setup import get_log_path
from tuxthographe.theme import (
    THEME_MODES,
    TOAST_DURATION_CHOICES,
    UI_SCALE_CHOICES,
    ThemePalette,
)
from tuxthographe.ui.helpers import (
    UI_FONT,
    _DURATION_LABEL_TO_VAL,
    _DURATION_VAL_TO_LABEL,
    _SCALE_LABEL_TO_VAL,
    _SCALE_VAL_TO_LABEL,
    _THEME_ID_TO_LABEL,
    _THEME_LABEL_TO_ID,
    _closest_choice_label,
    checkbox_colors,
    option_menu_colors,
    parse_dictionary_text,
    safe_open_path,
    switch_colors,
)


class SettingsView(ctk.CTkScrollableFrame):
    """Réglages accessibles, style naturel, confidentialité, aide IA & mode avancé."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._build()

    def _card(self, title: str, subtitle: str = "") -> ctk.CTkFrame:
        p = self._palette
        card = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", padx=4, pady=(0, 12))
        ctk.CTkLabel(
            card,
            text=title,
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(14, 2 if subtitle else 8))
        if subtitle:
            ctk.CTkLabel(
                card,
                text=subtitle,
                font=(UI_FONT, 12),
                text_color=p.text_secondary,
                wraplength=680,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=18, pady=(0, 10))
        return card

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config

        # 1. Confort & Accessibilité
        c_acc = self._card("Confort & Accessibilité")
        grid = ctk.CTkFrame(c_acc, fg_color="transparent")
        grid.pack(fill="x", padx=18, pady=(0, 10))
        grid.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(grid, text="Thème visuel", font=(UI_FONT, 12), text_color=p.text_secondary).grid(row=0, column=0, sticky="w")
        theme_menu = ctk.CTkOptionMenu(
            grid,
            values=[lbl for _, lbl in THEME_MODES],
            **option_menu_colors(p),
            command=lambda lbl: self.app.set_theme_mode(_THEME_LABEL_TO_ID.get(lbl, "light")),
        )
        theme_menu.set(_THEME_ID_TO_LABEL.get(cfg.theme_mode, THEME_MODES[0][1]))
        theme_menu.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(4, 8))

        ctk.CTkLabel(grid, text="Taille d'affichage", font=(UI_FONT, 12), text_color=p.text_secondary).grid(row=0, column=1, sticky="w")
        scale_menu = ctk.CTkOptionMenu(
            grid,
            values=[lbl for _, lbl in UI_SCALE_CHOICES],
            **option_menu_colors(p),
            command=lambda lbl: self.app.set_ui_scale(_SCALE_LABEL_TO_VAL.get(lbl, 1.0)),
        )
        scale_menu.set(_SCALE_VAL_TO_LABEL.get(cfg.ui_scale, _closest_choice_label(cfg.ui_scale, UI_SCALE_CHOICES)))
        scale_menu.grid(row=1, column=1, sticky="ew", padx=4, pady=(4, 8))

        ctk.CTkLabel(grid, text="Durée des bulles", font=(UI_FONT, 12), text_color=p.text_secondary).grid(row=0, column=2, sticky="w")
        dur_menu = ctk.CTkOptionMenu(
            grid,
            values=[lbl for _, lbl in TOAST_DURATION_CHOICES],
            **option_menu_colors(p),
            command=lambda lbl: self.app.update_config_field(
                "toast_duration_scale", _DURATION_LABEL_TO_VAL.get(lbl, 1.0)
            ),
        )
        dur_menu.set(
            _DURATION_VAL_TO_LABEL.get(
                cfg.toast_duration_scale,
                _closest_choice_label(cfg.toast_duration_scale, TOAST_DURATION_CHOICES),
            )
        )
        dur_menu.grid(row=1, column=2, sticky="ew", padx=(8, 0), pady=(4, 8))

        sound_var = tk.BooleanVar(value=bool(cfg.sound_feedback))
        ctk.CTkCheckBox(
            c_acc,
            text="Sons discrets lors des corrections (accessibilité)",
            variable=sound_var,
            command=lambda: self.app.update_config_field("sound_feedback", sound_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=3)

        markers_var = tk.BooleanVar(value=bool(cfg.accessible_diff_markers))
        ctk.CTkCheckBox(
            c_acc,
            text="Ajouter les marqueurs texte [-/-] et [+/+] dans les changements",
            variable=markers_var,
            command=lambda: self.app.update_config_field("accessible_diff_markers", markers_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=3)

        motion_var = tk.BooleanVar(value=bool(cfg.reduced_motion))
        ctk.CTkCheckBox(
            c_acc,
            text="Réduire les animations",
            variable=motion_var,
            command=lambda: self.app.update_config_field("reduced_motion", motion_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(3, 14))

        # 2. Style naturel anti-tics IA (+ Voie A & Voie B)
        style_copy = get_style_ui_copy()
        c_style = self._card(
            style_copy["natural_style"]["title"],
            style_copy["natural_style"]["summary"],
        )
        nat_var = tk.BooleanVar(value=bool(cfg.natural_style_enabled))
        nat_detail = ctk.CTkLabel(
            c_style,
            text=style_copy["natural_style"]["when_on" if cfg.natural_style_enabled else "when_off"],
            font=(UI_FONT, 11),
            text_color=p.text_muted,
            wraplength=660,
            justify="left",
            anchor="w",
        )

        def _toggle_nat() -> None:
            val = nat_var.get()
            self.app.update_config_field("natural_style_enabled", val)
            nat_detail.configure(text=style_copy["natural_style"]["when_on" if val else "when_off"])

        ctk.CTkCheckBox(
            c_style,
            text="Activer le style naturel (recommandé)",
            variable=nat_var,
            command=_toggle_nat,
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(0, 4))
        nat_detail.pack(fill="x", padx=44, pady=(0, 10))

        patch_var = tk.BooleanVar(value=bool(cfg.surgical_patch_enabled))
        ctk.CTkCheckBox(
            c_style,
            text=style_copy["surgical_patch"]["title"],
            variable=patch_var,
            command=lambda: self.app.update_config_field("surgical_patch_enabled", patch_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(0, 4))
        ctk.CTkLabel(
            c_style,
            text=style_copy["surgical_patch"]["summary"],
            font=(UI_FONT, 11),
            text_color=p.text_muted,
            wraplength=660,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=44, pady=(0, 10))

        fp_var = tk.BooleanVar(value=bool(cfg.style_footprint_enabled))
        ctk.CTkCheckBox(
            c_style,
            text=style_copy["style_footprint"]["title"],
            variable=fp_var,
            command=lambda: self.app.update_config_field("style_footprint_enabled", fp_var.get()),
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(0, 4))
        ctk.CTkLabel(
            c_style,
            text=style_copy["style_footprint"]["summary"],
            font=(UI_FONT, 11),
            text_color=p.text_muted,
            wraplength=660,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=44, pady=(0, 8))

        fp_row = ctk.CTkFrame(c_style, fg_color="transparent")
        fp_row.pack(fill="x", padx=18, pady=(0, 6))
        self._fp_entry = ctk.CTkEntry(
            fp_row,
            placeholder_text="Colle un court exemple de ta façon d'écrire…",
            height=32,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        self._fp_entry.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(
            fp_row,
            text="Ajouter",
            width=84,
            height=32,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._add_footprint_example,
        ).pack(side="left", padx=(8, 0))

        fp_status_row = ctk.CTkFrame(c_style, fg_color="transparent")
        fp_status_row.pack(fill="x", padx=18, pady=(0, 14))
        self._fp_count_lbl = ctk.CTkLabel(
            fp_status_row,
            text="",
            font=(UI_FONT, 11),
            text_color=p.text_muted,
            anchor="w",
        )
        self._fp_count_lbl.pack(side="left")
        self._fp_clear_btn = ctk.CTkButton(
            fp_status_row,
            text="Vider",
            width=64,
            height=24,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._clear_footprint_examples,
        )
        self._refresh_footprint_status()

        # 3. Mots intouchables
        c_dict = self._card(
            "Mots intouchables",
            "Prénoms, pseudos ou sigles que Tuxthographe ne doit jamais modifier (séparés par des virgules).",
        )
        self._dict_entry = ctk.CTkEntry(
            c_dict,
            height=34,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        self._dict_entry.insert(0, ", ".join(cfg.personal_dictionary))
        self._dict_entry.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkButton(
            c_dict,
            text="Enregistrer les mots",
            width=160,
            height=30,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._save_dictionary,
        ).pack(anchor="w", padx=18, pady=(0, 14))

        # 4. Confidentialité : applications toujours hors-ligne (vide par défaut Q1.3)
        c_priv = self._card(
            "Applications toujours hors-ligne",
            "Sur ces applications ou sites, aucun texte n'est jamais envoyé sur internet.",
        )
        self._priv_entry = ctk.CTkEntry(
            c_priv,
            placeholder_text="Ajouter un nom d'app ou mot-clé (ex. keepass, banque, impots.gouv)…",
            height=32,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        self._priv_entry.pack(fill="x", padx=18, pady=(0, 6))
        priv_btns = ctk.CTkFrame(c_priv, fg_color="transparent")
        priv_btns.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkButton(
            priv_btns,
            text="Ajouter",
            width=80,
            height=30,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._add_blacklist_token,
        ).pack(side="left")
        ctk.CTkButton(
            priv_btns,
            text="Suggestions mots de passe & banques",
            height=30,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._apply_blacklist_suggestions,
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            priv_btns,
            text="Vider",
            width=68,
            height=30,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._clear_blacklist,
        ).pack(side="left", padx=(8, 0))
        self._priv_list_lbl = ctk.CTkLabel(
            c_priv,
            text="",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=660,
            justify="left",
            anchor="w",
        )
        self._priv_list_lbl.pack(fill="x", padx=18, pady=(0, 14))
        self._refresh_blacklist_label()

        # 5. Système, Mises à jour & Aide
        c_sys = self._card("Système, Mises à jour & Aide")
        auto_var = tk.BooleanVar(value=bool(get_autostart() or cfg.start_with_windows))

        def _toggle_autostart() -> None:
            val = auto_var.get()
            set_autostart(val)
            self.app.update_config_field("start_with_windows", val)

        ctk.CTkCheckBox(
            c_sys,
            text="Lancer Tuxthographe automatiquement au démarrage",
            variable=auto_var,
            command=_toggle_autostart,
            **checkbox_colors(p),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        sys_btns = ctk.CTkFrame(c_sys, fg_color="transparent")
        sys_btns.pack(fill="x", padx=18, pady=(0, 14))
        ctk.CTkButton(
            sys_btns,
            text="Vérifier les mises à jour",
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.check_updates_manual,
        ).pack(side="left")
        ctk.CTkButton(
            sys_btns,
            text="Aide (mon IA)",
            height=34,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=lambda: self.app.open_ai_help_modal(current_screen="Réglages"),
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            sys_btns,
            text="Signaler un bug",
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_bug_report_modal,
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            sys_btns,
            text="À propos & Crédits",
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_credits_modal,
        ).pack(side="left", padx=(8, 0))
        ctk.CTkButton(
            sys_btns,
            text="Revoir le tutoriel",
            height=34,
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.accent_text,
            command=self.app.open_wizard,
        ).pack(side="right")

        # 6. Interrupteur Mode Avancé
        c_adv = self._card(
            "Options avancées",
            "Affiche les réglages techniques (instructions IA, modèles par mode, profils, bêtas et diagnostic).",
        )
        adv_var = tk.BooleanVar(value=bool(cfg.advanced_mode))
        ctk.CTkSwitch(
            c_adv,
            text="Afficher les options avancées",
            variable=adv_var,
            command=lambda: self.app.set_advanced_mode(adv_var.get()),
            **switch_colors(p),
        ).pack(anchor="w", padx=18, pady=(0, 12))

        if cfg.advanced_mode:
            beta_var = tk.BooleanVar(value=bool(cfg.include_prerelease_updates))
            ctk.CTkCheckBox(
                c_adv,
                text="Inclure les versions bêta (pré-releases) lors des mises à jour",
                variable=beta_var,
                command=lambda: self.app.update_config_field("include_prerelease_updates", beta_var.get()),
                **checkbox_colors(p),
            ).pack(anchor="w", padx=18, pady=(0, 10))

            adv_row = ctk.CTkFrame(c_adv, fg_color="transparent")
            adv_row.pack(fill="x", padx=18, pady=(0, 14))
            ctk.CTkButton(
                adv_row,
                text="Exporter la config (sans clés)",
                height=32,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self._export_portable,
            ).pack(side="left")
            ctk.CTkButton(
                adv_row,
                text="Importer une config",
                height=32,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self._import_portable,
            ).pack(side="left", padx=(8, 0))
            ctk.CTkButton(
                adv_row,
                text="Dossier config",
                height=32,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=lambda: safe_open_path(get_config_path().parent),
            ).pack(side="left", padx=(8, 0))
            ctk.CTkButton(
                adv_row,
                text="Journal (.log)",
                height=32,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=lambda: safe_open_path(get_log_path()),
            ).pack(side="left", padx=(8, 0))

    def _add_footprint_example(self) -> None:
        raw = self._fp_entry.get().strip()
        if not raw:
            return
        ok = self.app.config.add_style_footprint_example(raw, profile_id="default")
        if ok:
            self._fp_entry.delete(0, "end")
            self.app.save_and_apply_immediate()
            self._refresh_footprint_status()
            self.app.notify("Exemple ajouté à ton empreinte de style.", "success")
        else:
            self.app.notify("Limite atteinte ou exemple déjà présent.", "warning")

    def _clear_footprint_examples(self) -> None:
        cfg = self.app.config
        if cfg.style_footprint_scope == "per_profile":
            cfg.style_footprint_by_profile.pop("default", None)
        else:
            cfg.style_footprint_examples.clear()
        self.app.save_and_apply_immediate()
        self._refresh_footprint_status()
        self.app.notify("Exemples d'empreinte de style vidés.", "info")

    def _refresh_footprint_status(self) -> None:
        count = len(self.app.config.get_style_footprint_examples("default"))
        if count == 0:
            self._fp_count_lbl.configure(text="Aucun exemple enregistré (0 / 5).")
            self._fp_clear_btn.pack_forget()
        else:
            self._fp_count_lbl.configure(text=f"{count} exemple(s) enregistré(s) (max 5).")
            self._fp_clear_btn.pack(side="right")

    def _clear_blacklist(self) -> None:
        cfg = self.app.config
        cfg.privacy_blacklist_apps.clear()
        cfg.privacy_blacklist_keywords.clear()
        self.app.save_and_apply_immediate()
        self._refresh_blacklist_label()
        self.app.notify("Liste hors-ligne vidée.", "info")

    def _save_dictionary(self) -> None:
        words = parse_dictionary_text(self._dict_entry.get())
        self.app.update_config_field("personal_dictionary", words)

    def _add_blacklist_token(self) -> None:
        raw = self._priv_entry.get().strip().lower()
        if not raw:
            return
        cfg = self.app.config
        if raw not in cfg.privacy_blacklist_apps:
            cfg.privacy_blacklist_apps.append(raw)
        if raw not in cfg.privacy_blacklist_keywords:
            cfg.privacy_blacklist_keywords.append(raw)
        self._priv_entry.delete(0, "end")
        self.app.save_and_apply_immediate()
        self._refresh_blacklist_label()

    def _apply_blacklist_suggestions(self) -> None:
        cfg = self.app.config
        for app_tok in SUGGESTED_PRIVACY_BLACKLIST_APPS:
            if app_tok not in cfg.privacy_blacklist_apps:
                cfg.privacy_blacklist_apps.append(app_tok)
        for kw_tok in SUGGESTED_PRIVACY_BLACKLIST_KEYWORDS:
            if kw_tok not in cfg.privacy_blacklist_keywords:
                cfg.privacy_blacklist_keywords.append(kw_tok)
        self.app.save_and_apply_immediate()
        self._refresh_blacklist_label()
        self.app.notify("Suggestions ajoutées à la liste hors-ligne.", "success")

    def _refresh_blacklist_label(self) -> None:
        cfg = self.app.config
        items = sorted(set(cfg.privacy_blacklist_apps) | set(cfg.privacy_blacklist_keywords))
        if not items:
            self._priv_list_lbl.configure(text="Aucune application bloquée pour le moment (liste vide).")
        else:
            preview = ", ".join(items[:24])
            extra = f" (+{len(items) - 24} autres)" if len(items) > 24 else ""
            self._priv_list_lbl.configure(text=f"Protégées ({len(items)}) : {preview}{extra}")

    def _export_portable(self) -> None:
        out = filedialog.asksaveasfilename(
            title="Exporter la configuration portable (sans clés)",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="tuxthographe_config_portable.json",
        )
        if not out:
            return
        try:
            data = export_portable_config(self.app.config)
            Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self.app.notify("Configuration exportée (sans clé API).", "success")
        except Exception as exc:
            self.app.notify(f"Export impossible : {str(exc)[:80]}", "warning")

    def _import_portable(self) -> None:
        src = filedialog.askopenfilename(
            title="Importer une configuration JSON",
            filetypes=[("JSON", "*.json")],
        )
        if not src:
            return
        try:
            raw = json.loads(Path(src).read_text(encoding="utf-8"))
            merged, ignored = import_portable_config(self.app.config, raw)
            self.app.config = merged
            self.app.set_ui_scale(merged.ui_scale, rebuild=False)
            self.app.set_theme_mode(merged.theme_mode, rebuild=True)
            msg = f"Configuration importée ({ignored} clé(s) chiffrée(s) locale(s) ignorée(s))." if ignored else "Configuration importée."
            self.app.notify(msg, "success")
        except Exception as exc:
            self.app.notify(f"Import impossible : {str(exc)[:80]}", "warning")
