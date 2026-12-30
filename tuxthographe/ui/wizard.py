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
from tuxthographe.llm_common import OPENAI_COMPAT_PRESETS, detect_openai_compat_preset, get_provider_label
from tuxthographe.theme import DARK_PALETTE, ThemePalette
from tuxthographe.ui.helpers import (
    UI_FONT,
    _TK_KEYSYM_MAP,
    build_keycap_row,
    checkbox_colors,
    detect_provider_from_key,
    install_focus_rings,
)
from tuxthographe.ui.modals import MeteredDownloadConfirmModal, _center_modal, bring_toplevel_to_front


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
        self._selected_provider = "openai_compatible"
        self._selected_compat_preset = "mistral"
        self._recording_for: Optional[str] = None
        self._dl_handle: Optional[DownloadHandle] = None
        self._high_contrast_active = self.app.config.theme_mode == "high_contrast"

        self.title("Tuxthographe — Configuration rapide")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(680, 560)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 740, 620)
        bring_toplevel_to_front(self, master, modal=False)
        self.protocol("WM_DELETE_WINDOW", self._skip_for_now)
        self.bind("<Escape>", self._on_escape)
        self.bind(
            "<F1>",
            lambda _e: self.app.open_ai_help_modal(current_screen=f"Tutoriel étape {self.current_step}"),
        )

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

        self._skip_btn = ctk.CTkButton(
            self._top_bar,
            text="Passer pour l'instant",
            height=28,
            fg_color="transparent",
            hover_color=p.nav_hover_bg,
            text_color=p.text_muted,
            command=self._skip_for_now,
        )
        self._skip_btn.pack(side="right", padx=14)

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
        install_focus_rings(self, p)

    def _toggle_accessibility_boost(self) -> None:
        self._high_contrast_active = not self._high_contrast_active
        new_theme = "high_contrast" if self._high_contrast_active else "system"
        new_scale = 1.15 if self._high_contrast_active else 1.0
        self.app.set_theme_mode(new_theme, rebuild=True)
        self.app.set_ui_scale(new_scale, rebuild=True)
        self._palette = self.app.palette
        p = self._palette
        self.configure(fg_color=p.window_bg)
        self._top_bar.configure(fg_color=p.sidebar_bg)
        self._bottom.configure(fg_color=p.sidebar_bg)
        self._step_lbl.configure(text_color=p.text_primary)
        self._progress.configure(progress_color=p.accent)
        self._skip_btn.configure(hover_color=p.nav_hover_bg, text_color=p.text_muted)
        self._help_btn.configure(
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
        )
        self._a_plus_btn.configure(
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
        )
        self._prev_btn.configure(
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
        )
        self._next_btn.configure(
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
        )
        self.go_to_step(self.current_step)

    def go_to_step(self, step: int) -> None:
        self.current_step = max(1, min(4, int(step)))
        if self._recording_for is not None and self.current_step != 3:
            self._recording_for = None
            try:
                self.unbind("<KeyPress>")
            except Exception:
                pass
        self._step_lbl.configure(text=f"Étape {self.current_step} / 4")
        self._progress.set(self.current_step / 4.0)
        self._prev_btn.configure(state="normal" if self.current_step > 1 else "disabled")
        self._next_btn.configure(text="Commencer" if self.current_step == 4 else "Suivant →")

        if self.current_step in (2, 3, 4):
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
        install_focus_rings(self._body, self._palette)

    def _prev_step(self) -> None:
        if self.current_step > 1:
            self.go_to_step(self.current_step - 1)

    def _next_step(self) -> None:
        if self.current_step < 4:
            self.go_to_step(self.current_step + 1)
        else:
            self._finish()

    def _skip_for_now(self) -> None:
        if self._recording_for is not None:
            self._recording_for = None
            self.unbind("<KeyPress>")
        self.app.config.wizard_completed = True
        self.app.save_and_apply_immediate()
        if callable(self._on_finished):
            self._on_finished()
        self.destroy()

    def _finish(self) -> None:
        if self._recording_for is not None:
            self._recording_for = None
            self.unbind("<KeyPress>")
        self.app.config.wizard_completed = True
        self.app.save_and_apply_immediate()
        if callable(self._on_finished):
            self._on_finished()
        self.destroy()

    def destroy(self) -> None:
        if hasattr(self.app, "unsubscribe_local_download"):
            self.app.unsubscribe_local_download(self._on_wiz_dl_state)
        self._recording_for = None
        super().destroy()

    def _on_escape(self, _event: object = None) -> None:
        if self._recording_for is not None:
            self._recording_for = None
            self.unbind("<KeyPress>")
            self.go_to_step(3)
        else:
            self._skip_for_now()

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
            text="Corrige et reformule tes textes partout avec deux raccourcis clavier. Comment préfères-tu commencer ?",
            font=(UI_FONT, 13),
            text_color=p.text_secondary,
            wraplength=560,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        hw = probe_hardware(models_dir=self.app.config.get_models_dir())
        hw_box = ctk.CTkFrame(self._body, fg_color=p.surface_alt, corner_radius=4)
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
                corner_radius=4,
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
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)

        ctk.CTkLabel(
            card,
            text="Connecter ton service d'IA en ligne",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Choisis un service gratuit ci-dessous (Mistral, Gemini ou Groq). Ta clé reste chiffrée sur cet ordinateur.",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=640,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 12))

        # Ordre choisi : Mistral, Gemini, Groq (gratuits) puis section payante repliée (Claude / OpenAI)
        prov_grid = ctk.CTkFrame(card, fg_color="transparent")
        prov_grid.pack(fill="x", padx=20, pady=(0, 12))
        prov_grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="prov")

        def _is_selected(pid: str, preset: str) -> bool:
            if pid == "openai_compatible":
                return self._selected_provider == "openai_compatible" and self._selected_compat_preset == preset
            return self._selected_provider == pid

        def _build_provider_card(
            parent: tk.Misc,
            *,
            col: int,
            pid: str,
            preset: str,
            title: str,
            desc: str,
            open_label: str,
            url: str,
            short_name: str,
            use_grid: bool = True,
        ) -> ctk.CTkFrame:
            selected = _is_selected(pid, preset)
            box = ctk.CTkFrame(
                parent,
                fg_color=p.accent_subtle if selected else p.surface_alt,
                corner_radius=4,
                border_width=2 if selected else p.border_width,
                border_color=p.accent if selected else p.border,
            )
            if use_grid:
                box.grid(row=0, column=col, sticky="nsew", padx=(0, 5) if col == 0 else ((5, 0) if col == 2 else 5))
            else:
                box.pack(side="left", fill="both", expand=True, padx=(0, 6) if col == 0 else (6, 0), pady=8)
            ctk.CTkLabel(
                box,
                text=("✓  " if selected else "") + title,
                font=(UI_FONT, 13, "bold"),
                text_color=p.accent_text if selected else p.text_primary,
                anchor="w",
                wraplength=185 if use_grid else 250,
                justify="left",
            ).pack(fill="x", padx=12, pady=(12, 3))
            ctk.CTkLabel(
                box,
                text=desc,
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                wraplength=185 if use_grid else 250,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=12, pady=(0, 10))
            btn_label = f"✓ {short_name} choisi" if selected else f"Choisir {short_name}"
            ctk.CTkButton(
                box,
                text=btn_label,
                height=32,
                fg_color=p.accent if selected else p.btn_secondary_bg,
                hover_color=p.accent_hover if selected else p.btn_secondary_hover,
                text_color=p.text_on_accent if selected else p.btn_secondary_text,
                command=lambda p_id=pid, pr=preset: self._select_wiz_provider(p_id, pr),
            ).pack(fill="x", padx=12, pady=(0, 6))
            ctk.CTkButton(
                box,
                text=open_label,
                height=28,
                fg_color="transparent",
                hover_color=p.surface_hover,
                text_color=p.accent_text,
                command=lambda u=url: webbrowser.open(u),
            ).pack(fill="x", padx=12, pady=(0, 10))
            return box

        mistral_p = OPENAI_COMPAT_PRESETS["mistral"]
        groq_p = OPENAI_COMPAT_PRESETS["groq"]
        openai_p = OPENAI_COMPAT_PRESETS["openai"]

        self._mistral_card = _build_provider_card(
            prov_grid,
            col=0,
            pid="openai_compatible",
            preset="mistral",
            title="1. Mistral AI\n(gratuit · RGPD)",
            desc=mistral_p["privacy_note"],
            open_label="Ouvrir Mistral ↗",
            url=mistral_p["console_url"],
            short_name="Mistral",
        )
        self._gemini_card = _build_provider_card(
            prov_grid,
            col=1,
            pid="gemini",
            preset="",
            title="2. Google Gemini\n(gratuit sans carte)",
            desc="Gratuit sans carte, mais Google peut utiliser tes textes gratuits pour entraîner ses modèles.",
            open_label="Ouvrir AI Studio ↗",
            url="https://aistudio.google.com/apikey",
            short_name="Gemini",
        )
        self._groq_card = _build_provider_card(
            prov_grid,
            col=2,
            pid="openai_compatible",
            preset="groq",
            title="3. Groq\n(gratuit · vie privée)",
            desc=groq_p["privacy_note"],
            open_label="Ouvrir Groq ↗",
            url=groq_p["console_url"],
            short_name="Groq",
        )
        self._claude_card: Optional[ctk.CTkFrame] = None

        ctk.CTkLabel(
            card,
            text="Colle ta clé ci-dessous :",
            font=(UI_FONT, 13, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(0, 6))

        entry_row = ctk.CTkFrame(card, fg_color="transparent")
        entry_row.pack(fill="x", padx=20, pady=(0, 6))
        self._wiz_key_entry = ctk.CTkEntry(
            entry_row,
            placeholder_text="Colle ta clé (Mistral, AIza…, gsk_…, sk-ant-…, sk-…)",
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

        # Section secondaire repliable pour les services payants (Claude / OpenAI)
        toggle_other = ctk.CTkButton(
            card,
            text=(
                "▾ Masquer les services payants"
                if self._show_other_providers
                else "▸ Services payants (Claude / OpenAI — carte bancaire requise)"
            ),
            height=28,
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.accent_text,
            anchor="w",
            command=self._toggle_other_providers,
        )
        toggle_other.pack(anchor="w", padx=16, pady=(0, 8))

        if self._show_other_providers:
            paid_box = ctk.CTkFrame(card, fg_color="transparent")
            paid_box.pack(fill="x", padx=20, pady=(0, 14))
            self._claude_card = _build_provider_card(
                paid_box,
                col=0,
                pid="claude",
                preset="",
                title="Anthropic Claude (payant)",
                desc="Carte bancaire requise (5 $ minimum). Très bonne plume française.",
                open_label="Ouvrir Anthropic Console ↗",
                url="https://console.anthropic.com/settings/keys",
                short_name="Claude",
                use_grid=False,
            )
            _build_provider_card(
                paid_box,
                col=1,
                pid="openai_compatible",
                preset="openai",
                title="OpenAI (payant)",
                desc=openai_p["privacy_note"],
                open_label="Ouvrir OpenAI ↗",
                url=openai_p["console_url"],
                short_name="OpenAI",
                use_grid=False,
            )

    def _toggle_other_providers(self) -> None:
        self._show_other_providers = not self._show_other_providers
        self.go_to_step(2)

    def _select_wiz_provider(self, pid: str, preset: str = "") -> None:
        self._selected_provider = pid
        if pid == "openai_compatible":
            self._selected_compat_preset = preset or "mistral"
        else:
            self._selected_compat_preset = ""
        self.go_to_step(2)

    def _on_wiz_key_typing(self, _event: object = None) -> None:
        raw = self._wiz_key_entry.get().strip()
        det = detect_provider_from_key(raw)
        if det is not None:
            pid, hint = det
            self._selected_provider = pid
            if pid == "openai_compatible":
                p_id = detect_openai_compat_preset(raw)
                if p_id:
                    self._selected_compat_preset = p_id
            self._wiz_key_status.configure(text=f"✓ {hint}", text_color=self._palette.accent_text)

    def _save_and_test_wiz_key(self) -> None:
        raw = self._wiz_key_entry.get().strip()
        if not raw:
            self._wiz_key_status.configure(text="Colle une clé d'abord.", text_color=self._palette.warning_text)
            return
        det = detect_provider_from_key(raw)
        pid = det[0] if det else self._selected_provider
        self._selected_provider = pid
        self.app.config.add_provider_api_key(pid, raw)
        preset_id = ""
        if pid == "openai_compatible":
            preset_id = detect_openai_compat_preset(raw) or self._selected_compat_preset
        if pid == "openai_compatible" and preset_id:
            self.app.config.apply_openai_compat_preset(preset_id, force_models=True)
            short_lbl = OPENAI_COMPAT_PRESETS[preset_id]["short_label"]
        else:
            self.app.config.apply_provider_defaults(pid, force_models=False, api_key=raw)
            short_lbl = get_provider_label(pid, short=True)
        self.app.save_and_apply_immediate()
        self._wiz_key_status.configure(
            text=f"✓ Clé {short_lbl} validée et enregistrée !",
            text_color=self._palette.success_text,
        )
        # Sur un vrai poste (hors mocks de tests), lance aussi un test réseau non bloquant
        if getattr(self.app.controller, "_is_real_ops", False) is True and hasattr(
            self.app.controller, "test_connection_async"
        ):
            self._wiz_key_status.configure(
                text=f"✓ Clé {short_lbl} enregistrée — vérification en cours…",
                text_color=self._palette.accent_text,
            )

            def _on_test_done(ok: bool, msg: str) -> None:
                def _apply() -> None:
                    try:
                        if not self.winfo_exists() or not self._wiz_key_status.winfo_exists():
                            return
                        if ok:
                            self._wiz_key_status.configure(
                                text=f"✓ Clé {short_lbl} validée et enregistrée !",
                                text_color=self._palette.success_text,
                            )
                        else:
                            self._wiz_key_status.configure(
                                text=f"✓ Clé enregistrée — vérification : {msg[:90]}",
                                text_color=self._palette.warning_text,
                            )
                    except Exception:
                        pass

                if hasattr(self.app, "post_ui"):
                    self.app.post_ui(_apply)
                elif hasattr(self.app, "ui_queue"):
                    self.app.ui_queue.put(("run_ui", _apply))

            self.app.controller.test_connection_async(_on_test_done, api_key=raw, provider=pid)

    def _render_step2_offline(self) -> None:
        p = self._palette
        cfg = self.app.config
        hw = probe_hardware(models_dir=cfg.get_models_dir())

        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=4,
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

        s_row = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=4)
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
        if hasattr(self.app, "subscribe_local_download"):
            self.app.subscribe_local_download(self._on_wiz_dl_state)
            self._on_wiz_dl_state(self.app.get_local_download_state())

        manifest = load_models_manifest()
        all_visible = [m for m in get_manifest_models(manifest=manifest) if not m.get("advanced_only", False)]
        local_ai = getattr(self.app.controller, "local_ai", None)
        installed_ids = {m["id"] for m in (local_ai.get_installed_models() if local_ai is not None else [])}

        if not cfg.advanced_mode and hw.recommended_tier == "classique":
            visible = [m for m in all_visible if m.get("tier") == "classique" or m.get("engine_kind") == "classic_no_ai"]
            ctk.CTkLabel(
                card,
                text=(
                    "Ton ordinateur dispose de peu de mémoire vive : la correction classique (sans IA) "
                    "est recommandée pour rester rapide. D'autres modèles restent accessibles dans les options avancées."
                ),
                font=(UI_FONT, 11),
                text_color=p.text_muted,
                wraplength=640,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=20, pady=(0, 8))
        elif not cfg.advanced_mode:
            ram_gb = (hw.ram_total_mb / 1024.0) if hw.ram_total_mb > 0 else 16.0
            visible = [
                m
                for m in all_visible
                if m.get("engine_kind") == "classic_no_ai"
                or m.get("tier") == hw.recommended_tier
                or float(m.get("min_ram_gb", 0) or 0) <= ram_gb + 0.5
            ]
        else:
            visible = all_visible

        for entry in visible:
            mid = str(entry.get("id", ""))
            tier = str(entry.get("tier", ""))
            is_classic = entry.get("engine_kind") == "classic_no_ai"
            is_reco = tier == hw.recommended_tier
            installed = mid in installed_ids
            label = str(entry.get("name") or entry.get("label") or mid)
            size_lbl = format_bytes_fr(int(entry.get("size_bytes", 0) or 0))
            box = ctk.CTkFrame(
                card,
                fg_color=p.surface_alt,
                corner_radius=4,
                border_width=p.border_width if is_reco else 0,
                border_color=p.accent_text if is_reco else p.border,
            )
            box.pack(fill="x", padx=20, pady=4)
            txt = ctk.CTkFrame(box, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True, padx=12, pady=10)
            title_lbl = f"{label} (sans IA)" if (is_classic and "sans ia" not in label.lower()) else label
            if is_reco:
                title_lbl = f"{title_lbl}  ★ Recommandé pour ce PC"
            ctk.CTkLabel(
                txt,
                text=title_lbl,
                font=(UI_FONT, 13, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x")
            ctk.CTkLabel(
                txt,
                text=f"{size_lbl} · " + ("Orthographe/grammaire uniquement." if is_classic else "IA locale sur ton PC."),
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                anchor="w",
            ).pack(fill="x")
            if installed:
                ctk.CTkLabel(
                    box,
                    text="✓ Installé",
                    font=(UI_FONT, 12, "bold"),
                    text_color=p.success_text,
                ).pack(side="right", padx=14)
            else:
                ctk.CTkButton(
                    box,
                    text="Installer",
                    width=110,
                    height=32,
                    fg_color=p.accent if (is_reco or is_classic) else p.btn_secondary_bg,
                    hover_color=p.accent_hover if (is_reco or is_classic) else p.btn_secondary_hover,
                    text_color=p.text_on_accent if (is_reco or is_classic) else p.btn_secondary_text,
                    command=lambda m=mid, l=label, s=size_lbl: self._start_wiz_install(m, l, s),
                ).pack(side="right", padx=12)

        ctk.CTkLabel(card, text="", height=8).pack()

    def _choose_storage_dir(self) -> None:
        chosen = filedialog.askdirectory(title="Dossier de stockage hors-ligne")
        if chosen:
            self.app.update_config_field("local_models_dir", str(Path(chosen)))
            self.go_to_step(2)

    def _on_wiz_dl_state(self, state: dict[str, Any]) -> None:
        try:
            if not self.winfo_exists() or self.current_step != 2 or self.chosen_branch != "offline":
                return
            if not hasattr(self, "_wiz_dl_lbl") or not self._wiz_dl_lbl.winfo_exists():
                return
            if state.get("active"):
                self._wiz_dl_lbl.pack(fill="x", padx=20, pady=(4, 2))
                self._wiz_dl_bar.pack(fill="x", padx=20, pady=(0, 10))
                self._wiz_dl_bar.set(max(0.0, min(1.0, float(state.get("percent", 0.0)) / 100.0)))
                self._wiz_dl_lbl.configure(
                    text=str(state.get("status_text") or "Téléchargement…"),
                    text_color=self._palette.accent_text,
                )
            elif state.get("status") == "completed":
                self.go_to_step(2)
        except Exception:
            pass

    def _start_wiz_install(self, model_id: str, label: str, size_label: str, *, allow_metered: bool = False) -> None:
        if hasattr(self.app, "start_local_model_download"):
            self.app.start_local_model_download(
                model_id,
                label,
                size_label,
                allow_metered=allow_metered,
                dialog_parent=self,
            )

    # ─── Étape 3 : Raccourcis clavier visuels FR & démarrage auto ────────────

    def _render_step3(self) -> None:
        p = self._palette
        cfg = self.app.config
        card = ctk.CTkFrame(
            self._body,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            card,
            text="Tes deux raccourcis clavier",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Sélectionne un texte n'importe où (mail, navigateur, chat…) puis presse l'un de ces raccourcis.",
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
            row = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=4)
            row.pack(fill="x", padx=20, pady=6)
            ctk.CTkLabel(row, text=title, font=(UI_FONT, 13, "bold"), text_color=p.text_primary, width=190, anchor="w").pack(side="left", padx=14, pady=12)
            build_keycap_row(row, hotkey, p, font_size=12).pack(side="left", padx=6)
            lbl = "Appuie sur tes touches…" if self._recording_for == mode_name else "Modifier"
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
            snips = platform_ops.get_wayland_hotkey_snippets(
                cfg.fast_mode.hotkey,
                cfg.reformulate_mode.hotkey,
                cfg.feedback_hotkey,
            )
            if snips:
                wbox = ctk.CTkFrame(card, fg_color=p.accent_subtle, corner_radius=4)
                wbox.pack(fill="x", padx=20, pady=(10, 4))
                ctk.CTkLabel(
                    wbox,
                    text="Sous Linux Wayland, tu peux copier la commande de raccourci système si nécessaire :",
                    font=(UI_FONT, 11, "bold"),
                    text_color=p.accent_text,
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(8, 4))
                sample = next(iter(snips.values()))

                def _copy_wayland(s: str = sample) -> None:
                    if hasattr(self.app, "copy_to_clipboard"):
                        self.app.copy_to_clipboard(s)
                    else:
                        self.clipboard_clear()
                        self.clipboard_append(s)

                ctk.CTkButton(
                    wbox,
                    text="Copier la commande Wayland",
                    height=28,
                    fg_color=p.btn_secondary_bg,
                    hover_color=p.btn_secondary_hover,
                    text_color=p.btn_secondary_text,
                    command=_copy_wayland,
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
            **checkbox_colors(p),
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
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.pack(fill="x", pady=6)
        ctk.CTkLabel(
            card,
            text="Fais un essai en direct !",
            font=(UI_FONT, 18, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=20, pady=(18, 4))
        ctk.CTkLabel(
            card,
            text="Teste sur la phrase ci-dessous (avec un bouton ou directement avec ton raccourci clavier).",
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
        self._trial_box.insert("1.0", "Chacque faute d ortographe en francais et un marqeur social inportant entre les diferente classe social. Corigé ses faute floute ces différances.")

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

        tip = ctk.CTkFrame(card, fg_color=p.surface_alt, corner_radius=4)
        tip.pack(fill="x", padx=20, pady=(0, 12))
        ctk.CTkLabel(
            tip,
            text=(
                "Astuce : quand tu fermes la fenêtre (✕), Tuxthographe continue discrètement "
                "près de l'horloge en bas à droite. Clique sur son icône pour le rouvrir."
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
                res_text = res.text

                def _ok() -> None:
                    try:
                        if not self.winfo_exists() or not self._trial_box.winfo_exists() or not self._trial_status.winfo_exists():
                            return
                        self._trial_box.delete("1.0", "end")
                        self._trial_box.insert("1.0", res_text)
                        self._trial_status.configure(text="✓ Parfait ! Ça fonctionne.", text_color=self._palette.success_text)
                    except Exception:
                        pass

                if hasattr(self.app, "post_ui"):
                    self.app.post_ui(_ok)
                elif hasattr(self.app, "ui_queue"):
                    self.app.ui_queue.put(("run_ui", _ok))
            except Exception as exc:
                err_msg = str(exc)

                def _err(msg: str = err_msg) -> None:
                    try:
                        if not self.winfo_exists() or not self._trial_status.winfo_exists():
                            return
                        self._trial_status.configure(
                            text=f"! {msg[:110]}", text_color=self._palette.warning_text
                        )
                    except Exception:
                        pass

                if hasattr(self.app, "post_ui"):
                    self.app.post_ui(_err)
                elif hasattr(self.app, "ui_queue"):
                    self.app.ui_queue.put(("run_ui", _err))

        threading.Thread(target=_worker, daemon=True).start()
