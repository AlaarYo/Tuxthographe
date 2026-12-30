"""Vue Accueil (Mode Simple) : statut moteur permanent, 2 raccourcis visuels FR et Zone d'essai."""

from __future__ import annotations

import threading
import tkinter as tk
from typing import Any, Callable, Optional

import customtkinter as ctk

from tuxthographe.config import AppConfig
from tuxthographe.core.natural_style import analyze_style_metrics, get_style_ui_copy
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import (
    MONO_FONT,
    UI_FONT,
    build_keycap_row,
    option_menu_colors,
    render_diff_into_textbox,
    segmented_button_colors,
)


class HomeView(ctk.CTkScrollableFrame):
    """Écran d'accueil sobre, clair et directement utilisable."""

    def __init__(
        self,
        master: tk.Misc,
        app: Any,
        palette: ThemePalette,
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._palette = palette
        self._last_original = ""
        self._last_corrected = ""
        self._output_mode = "diff"  # "diff" | "clean"
        self._build()

    def _build(self) -> None:
        p = self._palette
        cfg: AppConfig = self.app.config

        # Bannières discrètes non bloquantes (crash récent Q4.7 / mise à jour disponible)
        self._banner_container = ctk.CTkFrame(self, fg_color="transparent", height=0)
        self._banner_container.pack(fill="x", padx=4, pady=(0, 8))
        self.refresh_banners()

        # En-tête sobre posé directement sur le châssis (zéro doublon de badge moteur)
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=4, pady=(0, 10))

        hdr_inner = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_inner.pack(fill="x", padx=2, pady=4)

        left_hdr = ctk.CTkFrame(hdr_inner, fg_color="transparent")
        left_hdr.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            left_hdr,
            text="Poste de correction",
            font=(UI_FONT, 20, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            left_hdr,
            text="Sélectionne un texte dans n'importe quelle application et déclenche un raccourci.",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        right_hdr = ctk.CTkFrame(hdr_inner, fg_color="transparent")
        right_hdr.pack(side="right")

        self._pause_btn = ctk.CTkButton(
            right_hdr,
            text="Mettre en pause",
            width=140,
            height=34,
            corner_radius=4,
            border_width=1,
            border_color=p.warning_text if p.is_light else p.border_strong,
            fg_color=p.warning_bg if p.is_light else p.btn_secondary_bg,
            hover_color=p.surface_hover if p.is_light else p.btn_secondary_hover,
            text_color=p.warning_text if p.is_light else p.btn_secondary_text,
            command=self.app.toggle_pause,
        )
        self._pause_btn.pack(side="left")

        # 2 cartes raccourcis avec touches visuelles FR
        cards_row = ctk.CTkFrame(self, fg_color="transparent")
        cards_row.pack(fill="x", padx=4, pady=(0, 12))
        cards_row.grid_columnconfigure(0, weight=1, uniform="hk")
        cards_row.grid_columnconfigure(1, weight=1, uniform="hk")

        self._build_shortcut_card(
            cards_row,
            col=0,
            title="Corriger rapidement",
            desc="Corrige les fautes en gardant exactement tes mots.",
            hotkey=cfg.fast_mode.hotkey,
        )
        self._build_shortcut_card(
            cards_row,
            col=1,
            title="Reformuler naturellement",
            desc="Rend ton texte plus fluide et clair, sans style robotique.",
            hotkey=cfg.reformulate_mode.hotkey,
        )

        # Banc d'essai en direct (style mécanique 2000s)
        sb = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        sb.pack(fill="both", expand=True, padx=4, pady=(0, 10))

        sb_top = ctk.CTkFrame(sb, fg_color="transparent")
        sb_top.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            sb_top,
            text="BANC D'ESSAI EN DIRECT",
            font=(MONO_FONT, 11, "bold"),
            text_color=p.accent_text,
        ).pack(side="left")

        self._profile_menu: Optional[ctk.CTkOptionMenu] = None
        if cfg.advanced_mode:
            profile_labels = [pr.label for pr in cfg.profiles] or ["Général"]
            self._profile_menu = ctk.CTkOptionMenu(
                sb_top,
                values=profile_labels,
                width=180,
                **option_menu_colors(p),
            )
            self._profile_menu.set(profile_labels[0])
            self._profile_menu.pack(side="right")

        self._sandbox_input = ctk.CTkTextbox(
            sb,
            height=96,
            corner_radius=3,
            font=(UI_FONT, 13),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border_strong,
        )
        self._sandbox_input.pack(fill="x", padx=18, pady=(0, 10))
        self._sandbox_input.insert(
            "1.0",
            "Chacque faute d ortographe en francais et un marqeur social inportant entre les diferente classe social. Corigé ses faute floute ces différances.",
        )

        actions = ctk.CTkFrame(sb, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(0, 10))

        self._fast_btn = ctk.CTkButton(
            actions,
            text="Corriger",
            height=36,
            width=120,
            corner_radius=4,
            font=(UI_FONT, 13, "bold"),
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=lambda: self._run_sandbox("fast"),
        )
        self._fast_btn.pack(side="left")

        self._ref_btn = ctk.CTkButton(
            actions,
            text="Reformuler",
            height=36,
            width=120,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
            font=(UI_FONT, 13),
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda: self._run_sandbox("reformulate"),
        )
        self._ref_btn.pack(side="left", padx=(8, 0))

        self._undo_btn = ctk.CTkButton(
            actions,
            text="Annuler le dernier",
            height=36,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._undo_last,
        )
        self._undo_btn.pack(side="right")

        self._copy_btn = ctk.CTkButton(
            actions,
            text="Copier",
            height=36,
            width=90,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._copy_result,
        )
        self._copy_btn.pack(side="right", padx=(0, 8))

        view_row = ctk.CTkFrame(sb, fg_color="transparent")
        view_row.pack(fill="x", padx=18, pady=(0, 6))
        self._view_seg = ctk.CTkSegmentedButton(
            view_row,
            values=["Voir les changements", "Texte final"],
            command=self._on_view_mode_change,
            **segmented_button_colors(p),
        )
        self._view_seg.set("Voir les changements")
        self._view_seg.pack(side="left")

        self._stats_lbl = ctk.CTkLabel(
            view_row,
            text="",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
        )
        self._stats_lbl.pack(side="right")

        self._output_box = ctk.CTkTextbox(
            sb,
            height=110,
            corner_radius=3,
            font=(UI_FONT, 13),
            fg_color="#FCFBF7" if p.is_light else p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border_strong,
        )
        self._output_box.pack(fill="both", expand=True, padx=18, pady=(0, 14))
        self._output_box.configure(state="disabled")

        # Pied de page : raccourcis rapides
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=4, pady=(0, 10))
        ctk.CTkButton(
            footer,
            text="Transférer vers mon téléphone (QR)",
            height=36,
            corner_radius=4,
            border_width=1,
            border_color=p.border,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_qr_modal,
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Revoir le tutoriel",
            height=36,
            corner_radius=4,
            fg_color="transparent",
            hover_color=p.surface_hover,
            text_color=p.accent_text,
            command=self.app.open_wizard,
        ).pack(side="right")

        self.refresh_status()

    def _build_shortcut_card(
        self,
        parent: tk.Misc,
        *,
        col: int,
        title: str,
        desc: str,
        hotkey: str,
    ) -> None:
        p = self._palette
        dot_color = p.accent if col == 0 else (
            p.warning_text if p.name == "high_contrast" else ("#A62639" if p.is_light else "#FDA4AF")
        )
        card = ctk.CTkFrame(
            parent,
            fg_color=p.surface_alt,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
        title_row = ctk.CTkFrame(card, fg_color="transparent")
        title_row.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            title_row,
            text="●",
            font=(UI_FONT, 11, "bold"),
            text_color=dot_color,
        ).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(
            title_row,
            text=title,
            font=(UI_FONT, 14, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            card,
            text=desc,
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=300,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 10))
        build_keycap_row(card, hotkey, p, font_size=12).pack(anchor="w", padx=16, pady=(0, 14))

    def refresh_banners(self) -> None:
        for child in self._banner_container.winfo_children():
            child.destroy()
        p = self._palette

        pending_crash = self.app.get_pending_crash()
        if pending_crash is not None:
            bar = ctk.CTkFrame(
                self._banner_container,
                fg_color=p.warning_bg,
                corner_radius=4,
                border_width=p.border_width,
                border_color=p.warning_text,
            )
            bar.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(
                bar,
                text="!  Tuxthographe s'est fermé de façon inattendue la dernière fois.",
                font=(UI_FONT, 12, "bold"),
                text_color=p.warning_text,
                anchor="w",
            ).pack(side="left", padx=14, pady=10, fill="x", expand=True)
            ctk.CTkButton(
                bar,
                text="Ignorer",
                width=74,
                height=28,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self.app.dismiss_pending_crash,
            ).pack(side="right", padx=(4, 10), pady=8)
            ctk.CTkButton(
                bar,
                text="Voir / Envoyer",
                width=116,
                height=28,
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=self.app.open_crash_report_modal,
            ).pack(side="right", padx=4, pady=8)

        avail_update = self.app.get_available_update()
        if avail_update is not None:
            ubar = ctk.CTkFrame(
                self._banner_container,
                fg_color=p.accent_subtle,
                corner_radius=4,
                border_width=p.border_width,
                border_color=p.accent_text,
            )
            ubar.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(
                ubar,
                text=f"↑  Nouvelle version {avail_update.latest_version} disponible.",
                font=(UI_FONT, 12, "bold"),
                text_color=p.accent_text,
                anchor="w",
            ).pack(side="left", padx=14, pady=9, fill="x", expand=True)
            ctk.CTkButton(
                ubar,
                text="Voir la mise à jour",
                height=28,
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=self.app.open_update_modal,
            ).pack(side="right", padx=10, pady=7)

    def refresh_status(self) -> None:
        is_paused = bool(getattr(self.app.controller, "is_paused", getattr(self.app.controller, "paused", False)))
        self._pause_btn.configure(text="Reprendre" if is_paused else "Mettre en pause")

        undo_avail = self.app.controller.get_last_undo() is not None
        self._undo_btn.configure(state="normal" if undo_avail else "disabled")

    def _on_view_mode_change(self, label: str) -> None:
        self._output_mode = "diff" if label == "Voir les changements" else "clean"
        self._render_output()

    def _render_output(self) -> None:
        tk_text = getattr(self._output_box, "_textbox", None)
        if not self._last_corrected:
            return
        if self._output_mode == "diff" and tk_text is not None:
            render_diff_into_textbox(
                tk_text,
                self._last_original,
                self._last_corrected,
                palette=self._palette,
                accessible_markers=bool(self.app.config.accessible_diff_markers),
            )
        else:
            self._output_box.configure(state="normal")
            self._output_box.delete("1.0", "end")
            self._output_box.insert("1.0", self._last_corrected)
            self._output_box.configure(state="disabled")

    def _run_sandbox(self, mode_name: str) -> None:
        text = self._sandbox_input.get("1.0", "end-1c").strip()
        if not text:
            return
        profile_id = "default"
        if self._profile_menu is not None:
            sel_label = self._profile_menu.get()
            profile_id = next(
                (pr.id for pr in self.app.config.profiles if pr.label == sel_label),
                "default",
            )
        self._fast_btn.configure(state="disabled")
        self._ref_btn.configure(state="disabled")
        self._stats_lbl.configure(text="Correction en cours…", text_color=self._palette.accent_text)

        def _worker() -> None:
            try:
                res = self.app.controller.run_sandbox_test(
                    text, mode_name, profile_id, config_override=self.app.config
                )
                self.app.ui_queue.put(("sandbox_ok", (text, res)))
            except Exception as exc:
                self.app.ui_queue.put(("sandbox_error", exc))

        threading.Thread(target=_worker, daemon=True).start()

    def on_sandbox_ok(self, original_text: str, res: Any) -> None:
        self._fast_btn.configure(state="normal")
        self._ref_btn.configure(state="normal")
        self._last_original = original_text
        self._last_corrected = str(getattr(res, "text", "") or "")
        self._render_output()

        parts: list[str] = ["✓ Terminé"]
        if self.app.config.advanced_mode:
            metrics = analyze_style_metrics(original_text, self._last_corrected)
            copy_lbl = get_style_ui_copy()["style_metrics"]
            parts.append(f"{copy_lbl['preserved_label']} : {metrics.preservation_score}/100")
            parts.append(f"{metrics.modified_pct:.1f} % modifié")
            latency = getattr(res, "latency_ms", 0)
            if latency:
                parts.append(f"{latency} ms")
        note = getattr(res, "fallback_note", "")
        if note:
            parts.append(str(note))
        self._stats_lbl.configure(text=" · ".join(parts), text_color=self._palette.success_text)
        self.refresh_status()

    def on_sandbox_error(self, exc_or_msg: object) -> None:
        self._fast_btn.configure(state="normal")
        self._ref_btn.configure(state="normal")
        msg = str(exc_or_msg)
        self._stats_lbl.configure(text=f"✕ {msg[:80]}", text_color=self._palette.danger_text)
        if hasattr(exc_or_msg, "code") and str(getattr(exc_or_msg, "code")).startswith("TUX-"):
            self.app.open_error_modal(str(getattr(exc_or_msg, "code")), detail=msg)

    def _copy_result(self) -> None:
        if not self._last_corrected:
            return
        self.clipboard_clear()
        self.clipboard_append(self._last_corrected)
        self.app.notify("Texte corrigé copié.", "info")

    def _undo_last(self) -> None:
        restored = self.app.controller.copy_last_original_to_clipboard()
        if restored:
            self._sandbox_input.delete("1.0", "end")
            self._sandbox_input.insert("1.0", restored)
            self.app.notify("Ancien texte remis dans le presse-papier.", "info")
        self.refresh_status()
