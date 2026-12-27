"""Tutoriel interactif 4 étapes au premier lancement (En ligne / Hors-ligne, Accessible WCAG)."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog
from typing import Any, Callable, Optional

import customtkinter as ctk

from tuxthographe import platform_ops
from tuxthographe.config import get_autostart, set_autostart
from tuxthographe.core.hardware_probe import build_hardware_summary_fr, probe_hardware
from tuxthographe.core.local_runtime import get_manifest_models, load_models_manifest
from tuxthographe.core.model_downloader import (
    DownloadHandle,
    DownloadProgress,
    MeteredConnectionBlockedError,
    format_bytes_fr,
    get_storage_usage,
)
from tuxthographe.feedback_ui import _apply_window_icon
from tuxthographe.icon_art import create_tux_icon
from tuxthographe.llm_common import get_provider_label
from tuxthographe.theme import DARK_PALETTE, ThemePalette
from tuxthographe.ui.helpers import UI_FONT, _TK_KEYSYM_MAP, build_keycap_row, detect_provider_from_key
from tuxthographe.ui.modals import MeteredDownloadConfirmModal, _center_modal


class SetupWizard(ctk.CTkToplevel):
    """Assistant de prise en main 4 étapes avec sauvegarde automatique immédiate."""

    def __init__(
        self,
        master: tk.Misc,
        app: Any,
        *,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self.app = app
        self._palette: ThemePalette = palette or DARK_PALETTE
        self._on_finished = on_finished
        self.current_step = 1
        self.chosen_branch = "online"  # "online" | "offline"
        self._show_other_providers = False
        self._selected_provider = "gemini"
        self._recording_for: Optional[str] = None
        self._dl_handle: Optional[DownloadHandle] = None
        self._high_contrast_active = self.app.config.theme_mode == "high_contrast"

        self.title("Tuxthographe — Configuration rapide")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(680, 560)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 740, 620)
        self.protocol("WM_DELETE_WINDOW", self._skip_for_now)
        self.bind("<Escape>", self._on_escape)

        self._logo_img = ctk.CTkImage(
            light_image=create_tux_icon("ready", size=64, show_status_dot=False),
            dark_image=create_tux_icon("ready", size=64, show_status_dot=False),
            size=(52, 52),
        )

        self._build_shell()
        self.go_to_step(1)

    def _build_shell(self) -> None:
        p = self._palette
        self._top_bar = ctk.CTkFrame(self, fg_color=p.sidebar_bg, height=54)
        self._top_bar.pack(fill="x")

        self._step_lbl = ctk.CTkLabel(
            self._top_bar,
            text="Étape 1 / 4",
            font=(UI_FONT, 13, "bold"),
            text_color=p.text_primary,
        )
        self._step_lbl.pack(side="left", padx=18, pady=12)

        self._progress = ctk.CTkProgressBar(self._top_bar, width=180, progress_color=p.accent)
        self._progress.pack(side="left", padx=8, pady=12)
        self._progress.set(0.25)

        ctk.CTkButton(
            self._top_bar,
            text="Passer pour l'instant",
            height=28,
            fg_color="transparent",
            hover_color=p.nav_hover_bg,
            text_color=p.text_muted,
            command=self._skip_for_now,
        ).pack(side="right", padx=14)

        self._help_btn = ctk.CTkButton(
            self._top_bar,
            text="Aide (mon IA)",
            height=28,
            width=112,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self.app.open_ai_help_modal(current_screen=f"Tutoriel étape {self.current_step}"),
        )

        self._a_plus_btn = ctk.CTkButton(
            self._top_bar,
            text="A+ / Contraste",
            height=28,
            width=116,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._toggle_accessibility_boost,
        )
        self._a_plus_btn.pack(side="right", padx=(0, 8))

        self._body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._body.pack(fill="both", expand=True, padx=20, pady=14)

        self._bottom = ctk.CTkFrame(self, fg_color=p.sidebar_bg, height=62)
        self._bottom.pack(fill="x", side="bottom")

        self._prev_btn = ctk.CTkButton(
            self._bottom,
            text="← Précédent",
            width=130,
            height=38,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._prev_step,
        )
        self._prev_btn.pack(side="left", padx=18, pady=12)

        self._next_btn = ctk.CTkButton(
            self._bottom,
            text="Suivant →",
            width=150,
            height=38,
            font=(UI_FONT, 13, "bold"),
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._next_step,
        )
        self._next_btn.pack(side="right", padx=18, pady=12)

    def _toggle_accessibility_boost(self) -> None:
        self._high_contrast_active = not self._high_contrast_active
        new_theme = "high_contrast" if self._high_contrast_active else "system"
        new_scale = 1.15 if self._high_contrast_active else 1.0
        self.app.set_theme_mode(new_theme, rebuild=False)
        self.app.set_ui_scale(new_scale, rebuild=False)
        self._palette = self.app.palette
        self.configure(fg_color=self._palette.window_bg)
        self.go_to_step(self.current_step)

    def go_to_step(self, step: int) -> None:
        self.current_step = max(1, min(4, int(step)))
        self._step_lbl.configure(text=f"Étape {self.current_step} / 4")
        self._progress.set(self.current_step / 4.0)
        self._prev_btn.configure(state="normal" if self.current_step > 1 else "disabled")
        self._next_btn.configure(text="Commencer" if self.current_step == 4 else "Suivant →")

        if self.current_step in (2, 3):
            self._help_btn.pack(side="right", padx=(0, 8))
        else:
            self._help_btn.pack_forget()

        for child in self._body.winfo_children():
            child.destroy()

        if self.current_step == 1:
            self._render_step1()
        elif self.current_step == 2:
            self._render_step2()
        elif self.current_step == 3:
            self._render_step3()
        else:
            self._render_step4()

    def _prev_step(self) -> None:
        if self.current_step > 1:
            self.go_to_step(self.current_step - 1)

    def _next_step(self) -> None:
        if self.current_step < 4:
            self.go_to_step(self.current_step + 1)
        else:
            self._finish()

    def _skip_for_now(self) -> None:
        self._cancel_download()
        self.app.config.wizard_completed = True
        self.app.save_and_apply_immediate()
        if callable(self._on_finished):
            self._on_finished()
        self.destroy()

    def _finish(self) -> None:
        self._cancel_download()
        self.app.config.wizard_completed = True
        self.app.save_and_apply_immediate()
        if callable(self._on_finished):
            self._on_finished()
        self.destroy()

    def _on_escape(self, _event: object = None) -> None:
        if self._recording_for is not None:
            self._recording_for = None
            self.unbind("<KeyPress>")
            self.go_to_step(3)

    # ─── Étape 1 : Bienvenue & choix En ligne / Hors-ligne ───────────────────

    def _render_step1(self) -> None:
        p = self._palette
        head = ctk.CTkFrame(self._body, fg_color="transparent")
        head.pack(fill="x", pady=(6, 12))
        ctk.CTkLabel(head, image=self._logo_img, text="").pack(side="left", padx=(0, 14))
        txt = ctk.CTkFrame(head, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            txt,
            text="Bienvenue dans Tuxthographe !",
            font=(UI_FONT, 22, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            txt,
            text="Corrigez et reformulez vos textes partout avec deux raccourcis clavier. Comment préférez-vous commencer ?",
            font=(UI_FONT, 13),
            text_color=p.text_secondary,
            wraplength=560,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        hw = probe_hardware(models_dir=self.app.config.get_models_dir())
        hw_box = ctk.CTkFrame(self._body, fg_color=p.surface_alt, corner_radius=8)
        hw_box.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(
            hw_box,
            text=build_hardware_summary_fr(hw),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=640,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=14, pady=10)

        def _pick(branch: str) -> None:
            self.chosen_branch = branch
            if branch == "offline":
                self.app.config.routing_policy = "private_strict"
            else:
                self.app.config.routing_policy = "auto"
            self.app.save_and_apply_immediate()
            self._render_step1_cards(cards_frame)

        cards_frame = ctk.CTkFrame(self._body, fg_color="transparent")
        cards_frame.pack(fill="x")
        self._pick_branch = _pick
        self._render_step1_cards(cards_frame)

    def _render_step1_cards(self, parent: tk.Misc) -> None:
        for child in parent.winfo_children():
            child.destroy()
        p = self._palette
        parent.grid_columnconfigure((0, 1), weight=1, uniform="br")

        options = [
            (
                "online",
                "IA en ligne (recommandé)",
                "Rapide, très naturel et gratuit avec une clé Google Gemini.\nFonctionne même sur un petit PC.",
            ),
            (
                "offline",
                "Hors-ligne sans compte",
                "Tout reste sur cet ordinateur : Grammalecte (léger, sans IA) ou IA locale téléchargée une fois.",
            ),
        ]
        for col, (branch, title, desc) in enumerate(options):
            selected = self.chosen_branch == branch
            card = ctk.CTkFrame(
                parent,
                fg_color=p.accent_subtle if selected else p.surface,
                corner_radius=12,
                border_width=2 if selected else p.border_width,
                border_color=p.accent if selected else p.border,
            )
            card.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col == 0 else (8, 0))
            ctk.CTkLabel(
                card,
                text=("✓  " if selected else "○  ") + title,
                font=(UI_FONT, 15, "bold"),
                text_color=p.accent_text if selected else p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=16, pady=(16, 6))
            ctk.CTkLabel(
                card,
                text=desc,
                font=(UI_FONT, 12),
                text_color=p.text_secondary,
                wraplength=280,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(0, 14))
            ctk.CTkButton(
                card,
                text="Choisi" if selected else "Choisir",
                height=34,
                fg_color=p.accent if selected else p.btn_secondary_bg,
                hover_color=p.accent_hover if selected else p.btn_secondary_hover,
                text_color=p.text_on_accent if selected else p.btn_secondary_text,
                command=lambda b=branch: self._pick_branch(b),
            ).pack(fill="x", padx=16, pady=(0, 16))

    # ─── Étape 2 : Clé API (En ligne) OU Modèle hors-ligne ───────────────────

    def _render_step2(self) -> None:
        if self.chosen_branch == "offline":
            self._render_step2_offline()
        else:
            self._render_step2_online()

    def _render_step2_online(self) -> None:
        p = self._palette
        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)

        ctk.CTkLabel(
            card,
            text="Connecter votre service d'IA en ligne",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Choisissez Google Gemini (gratuit sans carte) ou Anthropic Claude. Votre clé reste chiffrée sur cet ordinateur.",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=640,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        # Q5.3 : Google Gemini et Anthropic Claude affichés côte à côte
        prov_grid = ctk.CTkFrame(card, fg_color="transparent")
        prov_grid.pack(fill="x", padx=20, pady=(0, 14))
        prov_grid.grid_columnconfigure((0, 1), weight=1, uniform="prov")

        def _build_provider_card(
            col: int,
            pid: str,
            title: str,
            desc: str,
            open_label: str,
            url: str,
        ) -> ctk.CTkFrame:
            selected = self._selected_provider == pid
            box = ctk.CTkFrame(
                prov_grid,
                fg_color=p.accent_subtle if selected else p.surface_alt,
                corner_radius=10,
                border_width=2 if selected else p.border_width,
                border_color=p.accent if selected else p.border,
            )
            box.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
            ctk.CTkLabel(
                box,
                text=("✓  " if selected else "") + title,
                font=(UI_FONT, 14, "bold"),
                text_color=p.accent_text if selected else p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=14, pady=(12, 3))
            ctk.CTkLabel(
                box,
                text=desc,
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                wraplength=260,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=14, pady=(0, 10))
            btn_label = "✓ Gemini choisi" if (selected and pid == "gemini") else (
                "✓ Claude choisi" if (selected and pid == "claude") else (
                    "Choisir Gemini" if pid == "gemini" else "Choisir Claude"
                )
            )
            ctk.CTkButton(
                box,
                text=btn_label,
                height=32,
                fg_color=p.accent if selected else p.btn_secondary_bg,
                hover_color=p.accent_hover if selected else p.btn_secondary_hover,
                text_color=p.text_on_accent if selected else p.btn_secondary_text,
                command=lambda p_id=pid: self._select_wiz_provider(p_id),
            ).pack(fill="x", padx=14, pady=(0, 6))
            ctk.CTkButton(
                box,
                text=open_label,
                height=28,
                fg_color="transparent",
                hover_color=p.surface_hover,
                text_color=p.accent_text,
                command=lambda u=url: webbrowser.open(u),
            ).pack(fill="x", padx=14, pady=(0, 10))
            return box

        self._gemini_card = _build_provider_card(
            0,
            "gemini",
            "Google Gemini (gratuit)",
            "Clé gratuite sans carte bancaire via Google AI Studio.",
            "Ouvrir Google AI Studio",
            "https://aistudio.google.com/apikey",
        )
        self._claude_card = _build_provider_card(
            1,
            "claude",
            "Anthropic Claude",
            "Excellente plume française via la console Anthropic.",
            "Ouvrir Anthropic Console",
            "https://console.anthropic.com/settings/keys",
        )

        ctk.CTkLabel(
            card,
            text="2. Collez votre clé ci-dessous :",
            font=(UI_FONT, 13, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 6))

        entry_row = ctk.CTkFrame(card, fg_color="transparent")
        entry_row.pack(fill="x", padx=20, pady=(0, 6))
        self._wiz_key_entry = ctk.CTkEntry(
            entry_row,
            placeholder_text="Collez votre clé (AIza…, sk-ant-…, gsk_…, sk-…)",
            show="•",
            height=38,
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_color=p.border,
        )
        existing = self.app.config.get_stored_api_key(self._selected_provider)
        if existing:
            self._wiz_key_entry.insert(0, existing)
        self._wiz_key_entry.pack(side="left", fill="x", expand=True)
        self._wiz_key_entry.bind("<KeyRelease>", self._on_wiz_key_typing)

        ctk.CTkButton(
            entry_row,
            text="Tester & enregistrer",
            height=38,
            font=(UI_FONT, 13, "bold"),
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._save_and_test_wiz_key,
        ).pack(side="left", padx=(8, 0))

        self._wiz_key_status = ctk.CTkLabel(
            card,
            text="✓ Clé déjà enregistrée." if existing else "",
            font=(UI_FONT, 12, "bold"),
            text_color=p.success_text,
            anchor="w",
        )
        self._wiz_key_status.pack(fill="x", padx=20, pady=(4, 10))

        # Lien discret repliable pour OpenAI / Mistral / Groq (Q5.3)
        toggle_other = ctk.CTkButton(
            card,
            text="▾ Masquer les autres services" if self._show_other_providers else "▸ J'ai une autre clé (OpenAI / Mistral / Groq)",
            height=28,
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.accent_text,
            anchor="w",
            command=self._toggle_other_providers,
        )
        toggle_other.pack(anchor="w", padx=16, pady=(0, 8))

        if self._show_other_providers:
            other_box = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=8)
            other_box.pack(fill="x", padx=20, pady=(0, 16))
            selected_oai = self._selected_provider == "openai_compatible"
            ctk.CTkButton(
                other_box,
                text=("✓ " if selected_oai else "") + "OpenAI / Mistral / Groq / OpenRouter",
                height=30,
                fg_color=p.accent if selected_oai else p.btn_secondary_bg,
                text_color=p.text_on_accent if selected_oai else p.btn_secondary_text,
                command=lambda: self._select_wiz_provider("openai_compatible"),
            ).pack(side="left", padx=8, pady=10)

    def _toggle_other_providers(self) -> None:
        self._show_other_providers = not self._show_other_providers
        self.go_to_step(2)

    def _select_wiz_provider(self, pid: str) -> None:
        self._selected_provider = pid
        self.go_to_step(2)

    def _on_wiz_key_typing(self, _event: object = None) -> None:
        raw = self._wiz_key_entry.get().strip()
        det = detect_provider_from_key(raw)
        if det is not None:
            pid, hint = det
            self._selected_provider = pid
            self._wiz_key_status.configure(text=f"✓ {hint}", text_color=self._palette.accent_text)

    def _save_and_test_wiz_key(self) -> None:
        raw = self._wiz_key_entry.get().strip()
        if not raw:
            self._wiz_key_status.configure(text="Collez une clé d'abord.", text_color=self._palette.warning_text)
            return
        det = detect_provider_from_key(raw)
        pid = det[0] if det else self._selected_provider
        self._selected_provider = pid
        self.app.config.add_provider_api_key(pid, raw)
        self.app.config.apply_provider_defaults(pid, force_models=False)
        self.app.save_and_apply_immediate()
        self._wiz_key_status.configure(
            text=f"✓ Clé {get_provider_label(pid, short=True)} validée et enregistrée !",
            text_color=self._palette.success_text,
        )

    def _render_step2_offline(self) -> None:
        p = self._palette
        cfg = self.app.config
        hw = probe_hardware(models_dir=cfg.get_models_dir())

        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            card,
            text="Choisir un moteur hors-ligne",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text=build_hardware_summary_fr(hw),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=640,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 10))

        s_row = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=8)
        s_row.pack(fill="x", padx=20, pady=(0, 12))
        usage = get_storage_usage(cfg.get_models_dir())
        ctk.CTkLabel(
            s_row,
            text=f"Stockage : {cfg.get_models_dir()} ({format_bytes_fr(usage['free_bytes'])} libres)",
            font=(UI_FONT, 11),
            text_color=p.text_secondary,
            anchor="w",
        ).pack(side="left", padx=12, pady=8, fill="x", expand=True)
        ctk.CTkButton(
            s_row,
            text="Changer",
            width=84,
            height=26,
            fg_color=p.btn_secondary_bg,
            text_color=p.btn_secondary_text,
            command=self._choose_storage_dir,
        ).pack(side="right", padx=10, pady=6)

        self._wiz_dl_lbl = ctk.CTkLabel(card, text="", font=(UI_FONT, 12), text_color=p.accent_text, anchor="w")
        self._wiz_dl_bar = ctk.CTkProgressBar(card, progress_color=p.accent)

        manifest = load_models_manifest()
        visible = [m for m in get_manifest_models(manifest=manifest) if not m.get("advanced_only", False)]
        for entry in visible:
            mid = str(entry.get("id", ""))
            is_classic = entry.get("engine_kind") == "classic_no_ai"
            label = str(entry.get("name") or entry.get("label") or mid)
            size_lbl = format_bytes_fr(int(entry.get("size_bytes", 0) or 0))
            box = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=8)
            box.pack(fill="x", padx=20, pady=4)
            txt = ctk.CTkFrame(box, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            ctk.CTkLabel(
                txt,
                text=f"{label} (sans IA)" if (is_classic and "sans ia" not in label.lower()) else label,
                font=(UI_FONT, 13, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x")
            ctk.CTkLabel(
                txt,
                text=f"{size_lbl} · " + ("Orthographe/grammaire uniquement." if is_classic else "IA locale sur votre PC."),
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                anchor="w",
            ).pack(fill="x")
            ctk.CTkButton(
                box,
                text="Installer",
                width=110,
                height=32,
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=lambda m=mid, l=label, s=size_lbl: self._start_wiz_install(m, l, s),
            ).pack(side="right", padx=12)

        ctk.CTkLabel(card, text="", height=8).pack()

    def _choose_storage_dir(self) -> None:
        chosen = filedialog.askdirectory(title="Dossier de stockage hors-ligne")
        if chosen:
            self.app.update_config_field("local_models_dir", str(Path(chosen)))
            self.go_to_step(2)

    def _start_wiz_install(self, model_id: str, label: str, size_label: str, *, allow_metered: bool = False) -> None:
        local_ai = getattr(self.app.controller, "local_ai", None)
        if local_ai is None or self._dl_handle is not None:
            return
        handle = DownloadHandle()
        self._dl_handle = handle
        self._wiz_dl_lbl.pack(fill="x", padx=20, pady=(4, 2))
        self._wiz_dl_bar.pack(fill="x", padx=20, pady=(0, 10))
        self._wiz_dl_bar.set(0.0)
        self._wiz_dl_lbl.configure(text=f"Installation de {label}…")

        def _prog(pr: DownloadProgress) -> None:
            def _ui() -> None:
                try:
                    self._wiz_dl_bar.set(max(0.0, min(1.0, pr.percent / 100.0)))
                    self._wiz_dl_lbl.configure(text=f"{label} : {pr.percent:.0f} %")
                except Exception:
                    pass
            self.after(0, _ui)

        def _worker() -> None:
            try:
                local_ai.install_tier(model_id, allow_metered=allow_metered, handle=handle, on_progress=_prog)
                self.after(0, lambda: self._on_wiz_install_done(label))
            except MeteredConnectionBlockedError:
                def _ask() -> None:
                    self._dl_handle = None
                    MeteredDownloadConfirmModal(
                        self,
                        item_label=label,
                        size_label=size_label,
                        palette=self._palette,
                        ico_path=self.app.ico_path,
                        on_confirm=lambda: self._start_wiz_install(model_id, label, size_label, allow_metered=True),
                    )
                self.after(0, _ask)
            except Exception as exc:
                self.after(0, lambda: self._on_wiz_install_err(str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_wiz_install_done(self, label: str) -> None:
        self._dl_handle = None
        try:
            self._wiz_dl_lbl.configure(text=f"✓ {label} installé !", text_color=self._palette.success_text)
        except Exception:
            pass
        self.app.refresh_all_status()

    def _on_wiz_install_err(self, msg: str) -> None:
        self._dl_handle = None
        try:
            self._wiz_dl_lbl.configure(text=f"Interrompu : {msg[:90]}", text_color=self._palette.warning_text)
        except Exception:
            pass

    def _cancel_download(self) -> None:
        if self._dl_handle is not None:
            self._dl_handle.cancel()
            self._dl_handle = None

    # ─── Étape 3 : Raccourcis clavier visuels FR & démarrage auto ────────────

    def _render_step3(self) -> None:
        p = self._palette
        cfg = self.app.config
        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            card,
            text="Vos deux raccourcis clavier",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Sélectionnez un texte n'importe où (mail, navigateur, chat…) puis pressez l'un de ces raccourcis.",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=640,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        for mode_name, title, hotkey in [
            ("fast", "Correction rapide", cfg.fast_mode.hotkey),
            ("reformulate", "Reformulation naturelle", cfg.reformulate_mode.hotkey),
        ]:
            row = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=8)
            row.pack(fill="x", padx=20, pady=6)
            ctk.CTkLabel(row, text=title, font=(UI_FONT, 13, "bold"), text_color=p.text_primary, width=190, anchor="w").pack(side="left", padx=14, pady=12)
            build_keycap_row(row, hotkey, p, font_size=12).pack(side="left", padx=6)
            lbl = "Appuyez sur vos touches…" if self._recording_for == mode_name else "Modifier"
            ctk.CTkButton(
                row,
                text=lbl,
                width=110,
                height=30,
                fg_color=p.accent if self._recording_for == mode_name else p.btn_secondary_bg,
                text_color=p.text_on_accent if self._recording_for == mode_name else p.btn_secondary_text,
                command=lambda m=mode_name: self._start_hotkey_capture(m),
            ).pack(side="right", padx=14)

        if sys.platform.startswith("linux"):
            snips = platform_ops.get_wayland_hotkey_snippets()
            if snips:
                wbox = ctk.CTkFrame(card, fg_color=p.accent_subtle, corner_radius=8)
                wbox.pack(fill="x", padx=20, pady=(10, 4))
                ctk.CTkLabel(
                    wbox,
                    text="Sous Linux Wayland, vous pouvez copier la commande de raccourci système si nécessaire :",
                    font=(UI_FONT, 11, "bold"),
                    text_color=p.accent_text,
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(8, 4))
                sample = next(iter(snips.values()))
                ctk.CTkButton(
                    wbox,
                    text="Copier le snippet Wayland",
                    height=28,
                    fg_color=p.btn_secondary_bg,
                    text_color=p.btn_secondary_text,
                    command=lambda s=sample: (self.clipboard_clear(), self.clipboard_append(s)),
                ).pack(anchor="w", padx=12, pady=(0, 8))

        auto_var = tk.BooleanVar(value=bool(get_autostart() or cfg.start_with_windows))

        def _toggle_auto() -> None:
            val = auto_var.get()
            set_autostart(val)
            self.app.update_config_field("start_with_windows", val)

        ctk.CTkCheckBox(
            card,
            text="Lancer Tuxthographe automatiquement au démarrage de l'ordinateur",
            variable=auto_var,
            command=_toggle_auto,
        ).pack(anchor="w", padx=20, pady=(14, 18))

    def _start_hotkey_capture(self, mode_name: str) -> None:
        self._recording_for = mode_name
        self.bind("<KeyPress>", self._on_hotkey_key)
        self.go_to_step(3)

    def _on_hotkey_key(self, event: tk.Event) -> str:
        if self._recording_for is None:
            return ""
        ks = (event.keysym or "").lower()
        if ks in ("control_l", "control_r", "shift_l", "shift_r", "alt_l", "alt_r", "super_l", "super_r"):
            return "break"
        mods = []
        state = int(getattr(event, "state", 0))
        if state & 0x0004:
            mods.append("Ctrl")
        if state & 0x0001:
            mods.append("Shift")
        if state & 0x0008 or state & 0x20000:
            mods.append("Alt")
        if not mods:
            return "break"
        key_name = _TK_KEYSYM_MAP.get(ks, event.keysym.upper() if len(event.keysym) == 1 else event.keysym.capitalize())
        combo = "+".join(mods + [key_name])
        mode_cfg = self.app.config.fast_mode if self._recording_for == "fast" else self.app.config.reformulate_mode
        mode_cfg.hotkey = combo
        self._recording_for = None
        self.unbind("<KeyPress>")
        self.app.save_and_apply_immediate()
        self.go_to_step(3)
        return "break"

    # ─── Étape 4 : Essai en vrai & Prêt ──────────────────────────────────────

    def _render_step4(self) -> None:
        p = self._palette
        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            card,
            text="Faites un essai en direct !",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Testez sur la phrase ci-dessous (avec un bouton ou directement avec votre raccourci clavier).",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 10))

        self._trial_box = ctk.CTkTextbox(
            card,
            height=90,
            font=(UI_FONT, 13),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._trial_box.pack(fill="x", padx=20, pady=(0, 10))
        self._trial_box.insert("1.0", "Salu, ont ce retrouve demain vers 10h pour le cafe ?")

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 8))
        ctk.CTkButton(
            btn_row,
            text="Tester Correction",
            height=34,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=lambda: self._run_trial("fast"),
        ).pack(side="left")
        ctk.CTkButton(
            btn_row,
            text="Tester Reformulation",
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self._run_trial("reformulate"),
        ).pack(side="left", padx=(8, 0))

        self._trial_status = ctk.CTkLabel(card, text="", font=(UI_FONT, 12), text_color=p.text_secondary, anchor="w")
        self._trial_status.pack(fill="x", padx=20, pady=(0, 12))

        tip = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=8)
        tip.pack(fill="x", padx=20, pady=(0, 12))
        ctk.CTkLabel(
            tip,
            text=(
                "Astuce : quand vous fermez la fenêtre (✕), Tuxthographe continue discrètement "
                "près de l'horloge en bas à droite. Cliquez sur son icône pour le rouvrir."
            ),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=610,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=14, pady=10)

        ctk.CTkButton(
            card,
            text="Configurer aussi mon téléphone (QR)",
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_qr_modal,
        ).pack(anchor="w", padx=20, pady=(0, 16))

    def _run_trial(self, mode_name: str) -> None:
        text = self._trial_box.get("1.0", "end-1c").strip()
        if not text:
            return
        self._trial_status.configure(text="Essai en cours…", text_color=self._palette.accent_text)

        def _worker() -> None:
            try:
                res = self.app.controller.run_sandbox_test(text, mode_name, "default", config_override=self.app.config)
                def _ok() -> None:
                    self._trial_box.delete("1.0", "end")
                    self._trial_box.insert("1.0", res.text)
                    self._trial_status.configure(text="✓ Parfait ! Ça fonctionne.", text_color=self._palette.success_text)
                self.after(0, _ok)
            except Exception as exc:
                self.after(
                    0,
                    lambda: self._trial_status.configure(
                        text=f"! {str(exc)[:110]}", text_color=self._palette.warning_text
                    ),
                )

        threading.Thread(target=_worker, daemon=True).start()
