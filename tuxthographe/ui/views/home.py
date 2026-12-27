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
    UI_FONT,
    badge_colors_for_kind,
    build_keycap_row,
    compute_engine_badge,
    render_diff_into_textbox,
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
        self._banner_container = ctk.CTkFrame(self, fg_color="transparent")
        self._banner_container.pack(fill="x", padx=4, pady=(0, 8))
        self.refresh_banners()

        # En-tête + badge moteur permanent
        hdr = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        hdr.pack(fill="x", padx=4, pady=(0, 12))

        hdr_inner = ctk.CTkFrame(hdr, fg_color="transparent")
        hdr_inner.pack(fill="x", padx=18, pady=14)

        left_hdr = ctk.CTkFrame(hdr_inner, fg_color="transparent")
        left_hdr.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            left_hdr,
            text="Bienvenue dans Tuxthographe",
            font=(UI_FONT, 19, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x")

        self._engine_detail_lbl = ctk.CTkLabel(
            left_hdr,
            text="",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            anchor="w",
        )
        self._engine_detail_lbl.pack(fill="x", pady=(2, 0))

        right_hdr = ctk.CTkFrame(hdr_inner, fg_color="transparent")
        right_hdr.pack(side="right")

        self._badge_frame = ctk.CTkFrame(right_hdr, corner_radius=16)
        self._badge_frame.pack(side="left", padx=(0, 10))
        self._badge_label = ctk.CTkLabel(
            self._badge_frame,
            text="",
            font=(UI_FONT, 12, "bold"),
        )
        self._badge_label.pack(padx=12, pady=5)

        self._pause_btn = ctk.CTkButton(
            right_hdr,
            text="Mettre en pause",
            width=136,
            height=34,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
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
            desc="Corrige les fautes en gardant exactement vos mots.",
            hotkey=cfg.fast_mode.hotkey,
        )
        self._build_shortcut_card(
            cards_row,
            col=1,
            title="Reformuler naturellement",
            desc="Rend votre texte plus fluide et clair, sans style robotique.",
            hotkey=cfg.reformulate_mode.hotkey,
        )

        # Zone d'essai simplifiée
        sb = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        sb.pack(fill="both", expand=True, padx=4, pady=(0, 12))

        sb_top = ctk.CTkFrame(sb, fg_color="transparent")
        sb_top.pack(fill="x", padx=18, pady=(14, 6))
        ctk.CTkLabel(
            sb_top,
            text="Zone d'essai",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
        ).pack(side="left")

        self._profile_menu: Optional[ctk.CTkOptionMenu] = None
        if cfg.advanced_mode:
            profile_labels = [pr.label for pr in cfg.profiles] or ["Général"]
            self._profile_menu = ctk.CTkOptionMenu(
                sb_top,
                values=profile_labels,
                width=180,
                fg_color=p.btn_secondary_bg,
                button_color=p.border_strong,
                text_color=p.btn_secondary_text,
            )
            self._profile_menu.set(profile_labels[0])
            self._profile_menu.pack(side="right")

        self._sandbox_input = ctk.CTkTextbox(
            sb,
            height=96,
            font=(UI_FONT, 13),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._sandbox_input.pack(fill="x", padx=18, pady=(0, 10))
        self._sandbox_input.insert(
            "1.0",
            "Bonjour, je vous ecris pour savoir si on peut decalé notre reunion de demain matin.",
        )

        actions = ctk.CTkFrame(sb, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(0, 10))

        self._fast_btn = ctk.CTkButton(
            actions,
            text="Corriger",
            height=36,
            width=120,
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
            selected_color=p.accent,
            selected_hover_color=p.accent_hover,
            unselected_color=p.btn_secondary_bg,
            text_color=p.text_on_accent,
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
            font=(UI_FONT, 13),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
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
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.app.open_qr_modal,
        ).pack(side="left")

        ctk.CTkButton(
            footer,
            text="Revoir le tutoriel",
            height=36,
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
        card = ctk.CTkFrame(
            parent,
            fg_color=p.surface,
            corner_radius=12,
            border_width=p.border_width,
            border_color=p.border,
        )
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
        ctk.CTkLabel(
            card,
            text=title,
            font=(UI_FONT, 14, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(14, 4))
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
                corner_radius=10,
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
                corner_radius=10,
                border_width=p.border_width,
                border_color=p.accent_text,
            )
            ubar.pack(fill="x", pady=(0, 6))
            ctk.CTkLabel(
                ubar,
                text=f"Nouvelle version {avail_update.latest_version} disponible.",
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
        is_paused = bool(getattr(self.app.controller, "is_paused", False))
        badge = compute_engine_badge(self.app.config, self.app.controller, is_paused=is_paused)
        bg, fg = badge_colors_for_kind(badge.kind, self._palette)
        self._badge_frame.configure(fg_color=bg)
        self._badge_label.configure(text=f"{badge.symbol}  {badge.label}", text_color=fg)
        self._engine_detail_lbl.configure(text=badge.detail)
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
