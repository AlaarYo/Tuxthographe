"""Vue Moteur & Clés (Mode Simple) : routage simple, multi-clés auto-détectées et Hors-ligne."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from typing import Any

import customtkinter as ctk

from tuxthographe.llm_common import get_provider_label
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import UI_FONT, detect_provider_from_key, mask_api_key
from tuxthographe.ui.views.local_ai import LocalAIPanel

_POLICY_SIMPLE_CHOICES = [
    ("auto", "Automatique (équilibré)"),
    ("cloud_first", "En ligne (Cloud prioritaire)"),
    ("private_strict", "Hors-ligne uniquement"),
]
_POLICY_ADV_CHOICES = _POLICY_SIMPLE_CHOICES + [("local_first", "IA locale prioritaire")]


class EnginesKeysView(ctk.CTkScrollableFrame):
    """Gestion des services en ligne, des clés API multiples et des moteurs hors-ligne."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._detected_provider = ""
        self._build()

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config

        # Choix de fonctionnement
        mode_card = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        mode_card.pack(fill="x", padx=4, pady=(0, 12))
        ctk.CTkLabel(
            mode_card,
            text="Mode de fonctionnement",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 4))

        choices = _POLICY_ADV_CHOICES if cfg.advanced_mode else _POLICY_SIMPLE_CHOICES
        self._pol_label_to_id = {lbl: pid for pid, lbl in choices}
        self._pol_id_to_label = dict(choices)
        seg = ctk.CTkSegmentedButton(
            mode_card,
            values=[lbl for _, lbl in choices],
            selected_color=p.accent,
            selected_hover_color=p.accent_hover,
            unselected_color=p.btn_secondary_bg,
            text_color=p.text_on_accent,
            command=self._on_policy_change,
        )
        seg.set(self._pol_id_to_label.get(cfg.routing_policy, choices[0][1]))
        seg.pack(fill="x", padx=18, pady=(6, 16))

        # Gestionnaire multi-clés avec collage intelligent
        keys_card = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        keys_card.pack(fill="x", padx=4, pady=(0, 12))

        hdr = ctk.CTkFrame(keys_card, fg_color="transparent")
        hdr.pack(fill="x", padx=18, pady=(16, 4))
        ctk.CTkLabel(
            hdr,
            text="Mes clés d'accès en ligne",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
        ).pack(side="left")
        ctk.CTkButton(
            hdr,
            text="Transférer mes clés (QR)",
            height=30,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_qr_modal,
        ).pack(side="right")

        ctk.CTkLabel(
            keys_card,
            text="Collez une clé : Tuxthographe reconnaît automatiquement Gemini, Claude, Groq ou OpenAI. Enregistrée dès la validation.",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=680,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 10))

        guides = ctk.CTkFrame(keys_card, fg_color="transparent")
        guides.pack(fill="x", padx=18, pady=(0, 10))
        ctk.CTkButton(
            guides,
            text="Obtenir une clé Google Gemini (gratuit)",
            height=32,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: webbrowser.open("https://aistudio.google.com/apikey"),
        ).pack(side="left")
        ctk.CTkButton(
            guides,
            text="Obtenir une clé Anthropic Claude",
            height=32,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: webbrowser.open("https://console.anthropic.com/settings/keys"),
        ).pack(side="left", padx=(8, 0))

        add_row = ctk.CTkFrame(keys_card, fg_color="transparent")
        add_row.pack(fill="x", padx=18, pady=(0, 4))
        self._key_entry = ctk.CTkEntry(
            add_row,
            placeholder_text="Collez votre clé ici (AIza…, sk-ant-…, gsk_…, sk-…)",
            show="•",
            height=36,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        self._key_entry.pack(side="left", fill="x", expand=True)
        self._key_entry.bind("<KeyRelease>", self._on_key_typing)

        self._prov_menu = ctk.CTkOptionMenu(
            add_row,
            values=["Gemini", "Claude", "OpenAI / Local"],
            width=140,
            height=36,
            fg_color=p.btn_secondary_bg,
            button_color=p.border_strong,
            text_color=p.btn_secondary_text,
        )
        self._prov_menu.set("Gemini")
        self._prov_menu.pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            add_row,
            text="Ajouter & enregistrer",
            height=36,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._add_key,
        ).pack(side="left", padx=(8, 0))

        self._detect_lbl = ctk.CTkLabel(
            keys_card,
            text="",
            font=(UI_FONT, 12),
            text_color=p.accent_text,
            anchor="w",
        )
        self._detect_lbl.pack(fill="x", padx=18, pady=(2, 8))

        self._keys_list_frame = ctk.CTkFrame(keys_card, fg_color="transparent")
        self._keys_list_frame.pack(fill="x", padx=18, pady=(0, 14))
        self._refresh_keys_list()

        # Section avancée cloud (Ollama / LAN, bascule auto, délai)
        if cfg.advanced_mode:
            adv = ctk.CTkFrame(
                self,
                fg_color=p.surface,
                corner_radius=12,
                border_width=p.border_width,
                border_color=p.border,
            )
            adv.pack(fill="x", padx=4, pady=(0, 12))
            ctk.CTkLabel(
                adv,
                text="Options avancées réseau & secours",
                font=(UI_FONT, 14, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=18, pady=(14, 8))

            url_row = ctk.CTkFrame(adv, fg_color="transparent")
            url_row.pack(fill="x", padx=18, pady=(0, 8))
            ctk.CTkLabel(url_row, text="URL serveur OpenAI / Ollama :", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
            url_entry = ctk.CTkEntry(url_row, fg_color=p.input_bg, text_color=p.text_primary, border_color=p.border)
            url_entry.insert(0, cfg.openai_base_url)
            url_entry.pack(side="left", fill="x", expand=True, padx=8)
            ctk.CTkButton(
                url_row,
                text="OK",
                width=60,
                command=lambda: self.app.update_config_field("openai_base_url", url_entry.get().strip()),
            ).pack(side="left")

            fb_var = tk.BooleanVar(value=bool(cfg.auto_provider_fallback))
            ctk.CTkCheckBox(
                adv,
                text="Basculer automatiquement vers un autre fournisseur si toutes les clés sont saturées",
                variable=fb_var,
                command=lambda: self.app.update_config_field("auto_provider_fallback", fb_var.get()),
            ).pack(anchor="w", padx=18, pady=(0, 14))

        # Panneau Hors-ligne intégré (garde exactement 4 vues en Mode Simple)
        self.local_ai_panel = LocalAIPanel(self, self.app, p)
        self.local_ai_panel.pack(fill="x", padx=4, pady=(0, 12))

    def _on_policy_change(self, label: str) -> None:
        pid = self._pol_label_to_id.get(label, "auto")
        self.app.update_config_field("routing_policy", pid)

    def _on_key_typing(self, _event: object = None) -> None:
        raw = self._key_entry.get().strip()
        det = detect_provider_from_key(raw)
        if det is None:
            self._detected_provider = ""
            self._detect_lbl.configure(text="")
            return
        pid, hint = det
        self._detected_provider = pid
        self._detect_lbl.configure(text=f"✓ {hint}", text_color=self._palette.success_text)
        label_map = {"gemini": "Gemini", "claude": "Claude", "openai_compatible": "OpenAI / Local"}
        self._prov_menu.set(label_map.get(pid, "Gemini"))

    def _selected_provider_id(self) -> str:
        if self._detected_provider:
            return self._detected_provider
        lbl = self._prov_menu.get()
        return {"Gemini": "gemini", "Claude": "claude"}.get(lbl, "openai_compatible")

    def _add_key(self) -> None:
        raw = self._key_entry.get().strip()
        if not raw:
            self._detect_lbl.configure(text="Collez une clé avant d'ajouter.", text_color=self._palette.warning_text)
            return
        pid = self._selected_provider_id()
        self.app.config.add_provider_api_key(pid, raw)
        self.app.config.apply_provider_defaults(pid, force_models=False)
        self.app.save_and_apply_immediate()
        self._key_entry.delete(0, "end")
        self._detected_provider = ""
        self._detect_lbl.configure(
            text=f"✓ Clé {get_provider_label(pid, short=True)} enregistrée !",
            text_color=self._palette.success_text,
        )
        self._refresh_keys_list()

    def _refresh_keys_list(self) -> None:
        for child in self._keys_list_frame.winfo_children():
            child.destroy()
        p = self._palette
        any_key = False
        for pid in ("gemini", "claude", "openai_compatible"):
            keys = self.app.config.get_stored_api_keys(pid)
            for idx, key in enumerate(keys):
                any_key = True
                row = ctk.CTkFrame(self._keys_list_frame, fg_color=p.surface_alt, corner_radius=8)
                row.pack(fill="x", pady=3)
                badge = "Principale" if idx == 0 else f"Secours #{idx}"
                ctk.CTkLabel(
                    row,
                    text=f"{get_provider_label(pid, short=True)}  ·  {badge}  ·  {mask_api_key(key)}",
                    font=(UI_FONT, 12),
                    text_color=p.text_primary,
                    anchor="w",
                ).pack(side="left", padx=12, pady=8, fill="x", expand=True)

                def _del(prov: str = pid, i: int = idx) -> None:
                    self.app.config.remove_provider_api_key(prov, i)
                    self.app.save_and_apply_immediate()
                    self._refresh_keys_list()

                ctk.CTkButton(
                    row,
                    text="Retirer",
                    width=76,
                    height=26,
                    fg_color=p.btn_secondary_bg,
                    hover_color=p.btn_secondary_hover,
                    text_color=p.btn_secondary_text,
                    command=_del,
                ).pack(side="right", padx=10, pady=6)

        if not any_key:
            ctk.CTkLabel(
                self._keys_list_frame,
                text="Aucune clé enregistrée pour le moment.",
                font=(UI_FONT, 12),
                text_color=p.text_muted,
                anchor="w",
            ).pack(fill="x", pady=4)
