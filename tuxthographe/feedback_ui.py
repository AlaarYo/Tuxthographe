"""Fenêtre rapide de retour / diagnostic et vue Diagnostic & Rapports (sobre et accessible)."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Callable, Optional

import customtkinter as ctk

from tuxthographe import platform_ops
from tuxthographe.controller import TuxthographeController
from tuxthographe.icon_art import create_tux_icon
from tuxthographe.llm_common import get_provider_label
from tuxthographe.telemetry import (
    FEEDBACK_CATEGORIES,
    FEEDBACK_SEVERITIES,
    FeedbackReport,
    OperationTrace,
)
from tuxthographe.theme import LIGHT_PALETTE, ThemePalette

UI_FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO_FONT = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

_CAT_LABEL_TO_ID = {label: cid for cid, label in FEEDBACK_CATEGORIES}
_CAT_ID_TO_LABEL = dict(FEEDBACK_CATEGORIES)


def _open_path_in_os(path: Path) -> bool:
    """Ouvre un fichier ou dossier dans l'OS sans lever d'exception."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))
        else:
            subprocess.Popen(
                ["xdg-open", str(path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return True
    except Exception:
        return False


def _apply_window_icon(win: tk.Misc, ico_path: Optional[Path] = None) -> None:
    """Applique l'icône Tux Professeur à une fenêtre Tk/CTk (avec délai anti-écrasement CTk)."""
    is_root = isinstance(win, tk.Tk)
    try:
        pil_img = create_tux_icon(state="ready", size=64, show_status_dot=False)
        from PIL import ImageTk

        photo = ImageTk.PhotoImage(pil_img)
        win.iconphoto(is_root, photo)  # type: ignore[attr-defined]
        setattr(win, "_tux_icon_photo_ref", photo)
    except Exception:
        pass
    if sys.platform == "win32" and ico_path and ico_path.exists():
        after_id_holder: list[Optional[str]] = [None]

        def _set_ico() -> None:
            after_id_holder[0] = None
            try:
                if not win.winfo_exists():
                    return
                if is_root:
                    win.iconbitmap(default=str(ico_path))  # type: ignore[attr-defined]
                else:
                    win.iconbitmap(str(ico_path))  # type: ignore[attr-defined]
            except Exception:
                pass

        def _cancel_ico(_event: object = None) -> None:
            aid = after_id_holder[0]
            if aid is not None:
                after_id_holder[0] = None
                try:
                    win.after_cancel(aid)
                except Exception:
                    pass

        _set_ico()
        try:
            after_id_holder[0] = win.after(250, _set_ico)
            win.bind("<Destroy>", _cancel_ico, add="+")
        except Exception:
            pass


class FeedbackDialog(ctk.CTkToplevel):
    """Fenêtre de signalement rapide d'anomalie ou de retour d'ergonomie."""

    def __init__(
        self,
        master: tk.Misc,
        controller: TuxthographeController,
        active_window_snapshot: Optional[dict] = None,
        linked_trace_id: str = "",
        ico_path: Optional[Path] = None,
        on_open_main: Optional[Callable[[], None]] = None,
        on_submitted: Optional[Callable[[FeedbackReport, tuple[Path, Path]], None]] = None,
        palette: Optional[ThemePalette] = None,
    ) -> None:
        super().__init__(master)
        self.controller = controller
        self._palette: ThemePalette = palette or LIGHT_PALETTE
        self._snapshot = dict(active_window_snapshot or {})
        self._on_open_main = on_open_main
        self._on_submitted = on_submitted
        self._last_report_paths: Optional[tuple[Path, Path]] = None
        self._choice_to_trace_id: dict[str, str] = {}

        self.title("Tuxthographe — Retour rapide")
        self.geometry("700x700")
        self.minsize(580, 560)
        self.configure(fg_color=self._palette.window_bg)
        self.attributes("-topmost", True)
        self.after(200, self._safe_drop_topmost)
        _apply_window_icon(self, ico_path)

        self._logo_img = ctk.CTkImage(
            light_image=create_tux_icon(state="ready", size=64, show_status_dot=False),
            dark_image=create_tux_icon(state="ready", size=64, show_status_dot=False),
            size=(28, 28),
        )

        self._build_ui(linked_trace_id)
        self.bind("<Control-Return>", lambda _e: (self._submit(), "break")[1])
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(80, self._focus_comment)

    def _safe_drop_topmost(self) -> None:
        try:
            self.attributes("-topmost", False)
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _focus_comment(self) -> None:
        try:
            self._comment_box.focus_set()
        except Exception:
            pass

    def _build_ui(self, initial_trace_id: str) -> None:
        p = self._palette
        header = ctk.CTkFrame(self, fg_color=p.sidebar_bg, corner_radius=0, height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=18)
        ctk.CTkLabel(left, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            left,
            text="Retour rapide",
            font=ctk.CTkFont(family=UI_FONT, size=17, weight="bold"),
            text_color=p.text_primary,
        ).pack(side="left")

        os_tag = "Windows" if sys.platform == "win32" else "Linux"
        prov_tag = get_provider_label(self.controller.config.active_provider, short=True)
        ctk.CTkLabel(
            header,
            text=f"{os_tag} · {prov_tag}",
            font=ctk.CTkFont(family=UI_FONT, size=12),
            text_color=p.text_muted,
        ).pack(side="right", padx=18)

        body = ctk.CTkScrollableFrame(self, fg_color=p.window_bg)
        body.pack(fill="both", expand=True, padx=14, pady=(10, 6))

        # Catégorie & Gravité
        meta_card = ctk.CTkFrame(
            body,
            fg_color=p.surface,
            border_width=p.border_width,
            border_color=p.border,
            corner_radius=4,
        )
        meta_card.pack(fill="x", pady=(0, 10))

        row1 = ctk.CTkFrame(meta_card, fg_color="transparent")
        row1.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            row1,
            text="Catégorie",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.text_primary,
        ).pack(side="left", padx=(0, 8))
        self._cat_menu = ctk.CTkOptionMenu(
            row1,
            values=[lbl for _, lbl in FEEDBACK_CATEGORIES],
            width=260,
            fg_color=p.btn_secondary_bg,
            button_color=p.btn_secondary_bg,
            button_hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            dropdown_fg_color=p.surface,
            dropdown_text_color=p.text_primary,
        )
        self._cat_menu.set(_CAT_ID_TO_LABEL["app_bug"])
        self._cat_menu.pack(side="left")

        ctk.CTkLabel(
            row1,
            text="Gravité",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.text_primary,
        ).pack(side="left", padx=(16, 8))
        from tuxthographe.ui.helpers import segmented_button_colors

        self._sev_seg = ctk.CTkSegmentedButton(
            row1,
            values=FEEDBACK_SEVERITIES,
            height=30,
            **segmented_button_colors(p),
        )
        self._sev_seg.set("Gênant")
        self._sev_seg.pack(side="left")

        # Trace / Contexte lié
        row2 = ctk.CTkFrame(meta_card, fg_color="transparent")
        row2.pack(fill="x", padx=14, pady=(4, 12))
        ctk.CTkLabel(
            row2,
            text="Contexte lié",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.text_primary,
        ).pack(side="left", padx=(0, 8))

        choices: list[str] = []
        self._choice_to_trace_id.clear()
        recent_traces = self.controller.telemetry.get_recent_traces(15)
        initial_choice = ""

        for tr in recent_traces:
            lbl = f"{tr.short_summary} (#{tr.trace_id[:5]})"
            choices.append(lbl)
            self._choice_to_trace_id[lbl] = tr.trace_id
            if initial_trace_id and tr.trace_id == initial_trace_id:
                initial_choice = lbl

        snap_exe = str(self._snapshot.get("exe_name") or self._snapshot.get("wm_class") or "").strip()
        snap_title = str(self._snapshot.get("window_title") or "").strip()
        snap_label = (
            f"Fenêtre active : {snap_exe or '?'} — {snap_title[:42]}"
            if (snap_exe or snap_title)
            else "Fenêtre active capturée"
        )
        choices.append(snap_label)
        self._choice_to_trace_id[snap_label] = ""

        general_label = "Retour général / interface Tuxthographe"
        choices.append(general_label)
        self._choice_to_trace_id[general_label] = ""

        if not initial_choice:
            initial_choice = choices[0] if (recent_traces and not initial_trace_id) else snap_label

        self._context_menu = ctk.CTkOptionMenu(
            row2,
            values=choices,
            width=440,
            command=self._on_context_changed,
            fg_color=p.btn_secondary_bg,
            button_color=p.btn_secondary_bg,
            button_hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            dropdown_fg_color=p.surface,
            dropdown_text_color=p.text_primary,
        )
        self._context_menu.set(initial_choice)
        self._context_menu.pack(side="left", fill="x", expand=True)

        # Aperçu des infos automatiques
        preview_card = ctk.CTkFrame(
            body,
            fg_color=p.input_bg,
            border_width=p.border_width,
            border_color=p.border,
            corner_radius=4,
        )
        preview_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(
            preview_card,
            text="Informations jointes automatiquement",
            font=ctk.CTkFont(family=UI_FONT, size=11, weight="bold"),
            text_color=p.text_muted,
        ).pack(anchor="w", padx=12, pady=(8, 2))
        self._preview_text = ctk.CTkTextbox(
            preview_card,
            height=96,
            font=ctk.CTkFont(family=MONO_FONT, size=11),
            fg_color="transparent",
            text_color=p.text_secondary,
        )
        self._preview_text.pack(fill="x", padx=10, pady=(0, 8))
        self._update_preview()

        # Commentaire
        ctk.CTkLabel(
            body,
            text="Description du problème ou du retour (Ctrl+Entrée pour enregistrer)",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.text_primary,
        ).pack(anchor="w", padx=2, pady=(2, 4))
        self._comment_box = ctk.CTkTextbox(
            body,
            height=115,
            font=ctk.CTkFont(family=UI_FONT, size=13),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._comment_box.pack(fill="x", pady=(0, 10))

        # Texte attendu
        ctk.CTkLabel(
            body,
            text="Résultat souhaité (optionnel)",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.text_secondary,
        ).pack(anchor="w", padx=2, pady=(0, 4))
        self._expected_box = ctk.CTkTextbox(
            body,
            height=68,
            font=ctk.CTkFont(family=UI_FONT, size=12),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._expected_box.pack(fill="x", pady=(0, 10))

        # Options de confidentialité
        self._include_texts_cb = ctk.CTkCheckBox(
            body,
            text="Inclure le texte original et le résultat corrigé",
            text_color=p.text_primary,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            border_color=p.border_strong,
        )
        self._include_texts_cb.select()
        self._include_texts_cb.pack(anchor="w", padx=4, pady=3)

        self._include_tech_cb = ctk.CTkCheckBox(
            body,
            text="Inclure les informations techniques (application, fenêtre, URL, profil, focus, timings)",
            text_color=p.text_primary,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            border_color=p.border_strong,
        )
        self._include_tech_cb.select()
        self._include_tech_cb.pack(anchor="w", padx=4, pady=(3, 6))

        self._status_lbl = ctk.CTkLabel(
            body,
            text="",
            font=ctk.CTkFont(family=UI_FONT, size=12),
            text_color=p.success_text,
            anchor="w",
        )
        self._status_lbl.pack(fill="x", padx=4, pady=(2, 2))

        # Pied de fenêtre
        footer = ctk.CTkFrame(self, fg_color=p.sidebar_bg, corner_radius=0, height=56)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self._save_btn = ctk.CTkButton(
            footer,
            text="Enregistrer le retour",
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            font=ctk.CTkFont(family=UI_FONT, size=13, weight="bold"),
            height=36,
            command=self._submit,
        )
        self._save_btn.pack(side="left", padx=(14, 8), pady=10)

        self._open_report_btn = ctk.CTkButton(
            footer,
            text="Ouvrir le rapport",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            height=36,
            command=self._open_latest_report,
        )
        self._open_report_btn.pack(side="left", padx=(0, 8), pady=10)

        if self._on_open_main is not None:
            ctk.CTkButton(
                footer,
                text="Paramètres",
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                width=110,
                height=36,
                command=self._open_main_and_close,
            ).pack(side="left", pady=10)

        ctk.CTkButton(
            footer,
            text="Fermer",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            width=86,
            height=36,
            command=self.destroy,
        ).pack(side="right", padx=14, pady=10)

    def _on_context_changed(self, _value: str) -> None:
        self._update_preview()

    def _update_preview(self) -> None:
        choice = self._context_menu.get()
        tid = self._choice_to_trace_id.get(choice, "")
        lines: list[str] = []
        if tid:
            tr = self.controller.telemetry.get_trace_by_id(tid)
            if tr is not None:
                app = tr.exe_name or tr.wm_class or tr.event_type
                lines.append(f"App    : {app}  |  Titre : {tr.window_title or '(vide)'}")
                if tr.url:
                    lines.append(f"URL    : {tr.url}")
                lines.append(
                    f"Profil : {tr.resolved_profile_label or '-'} ({tr.resolved_profile_id or '-'})"
                    + (f"  [mot-clé: {tr.matched_keyword}]" if tr.matched_keyword else "")
                )
                lines.append(
                    f"LLM    : {tr.provider}/{tr.actual_model or tr.requested_model}  |  "
                    f"Issue : {tr.outcome}  |  {tr.timings_ms.get('llm_ms', 0)} ms"
                )
                if tr.error_friendly or tr.toast_message:
                    lines.append(f"Info   : {tr.error_friendly or tr.toast_message}")
                if tr.original_text:
                    snippet = tr.original_text.replace("\n", " ")[:110]
                    lines.append(f"Orig.  : {snippet}")
        elif self._snapshot:
            app = self._snapshot.get("exe_name") or self._snapshot.get("wm_class") or "?"
            lines.append(f"App    : {app}  |  Titre : {self._snapshot.get('window_title') or '(vide)'}")
            if self._snapshot.get("url"):
                lines.append(f"URL    : {self._snapshot.get('url')}")
            lines.append(
                f"Profil : {self._snapshot.get('profile_label') or '-'} ({self._snapshot.get('profile_id') or '-'})"
            )
            if self._snapshot.get("used_last_external_window"):
                lines.append("Source : Dernière fenêtre active mémorisée avant le clic")
        else:
            lines.append("Aucun contexte applicatif spécifique — le rapport inclura la configuration et l'environnement.")

        self._preview_text.configure(state="normal")
        self._preview_text.delete("1.0", "end")
        self._preview_text.insert("1.0", "\n".join(lines))
        self._preview_text.configure(state="disabled")

    def _submit(self) -> None:
        comment = self._comment_box.get("1.0", "end-1c").strip()
        expected = self._expected_box.get("1.0", "end-1c").strip()
        if not comment and not expected:
            self._status_lbl.configure(
                text="! Décris brièvement le problème ou saisis un résultat souhaité.",
                text_color=self._palette.warning_text,
            )
            return

        cat_id = _CAT_LABEL_TO_ID.get(self._cat_menu.get(), "app_bug")
        severity = self._sev_seg.get() or "Gênant"
        trace_id = self._choice_to_trace_id.get(self._context_menu.get(), "")
        include_texts = bool(self._include_texts_cb.get())
        include_tech = bool(self._include_tech_cb.get())

        report = self.controller.telemetry.record_feedback(
            category=cat_id,
            comment=comment,
            severity=severity,
            expected_text=expected,
            linked_trace_id=trace_id,
            active_window_snapshot=self._snapshot,
            include_texts=include_texts,
            include_tech_details=include_tech,
        )
        try:
            paths = self.controller.export_debug_reports()
        except Exception as exc:
            self._status_lbl.configure(
                text=f"! Retour enregistré mais export impossible : {str(exc)[:90]}",
                text_color=self._palette.warning_text,
            )
            return
        self._last_report_paths = paths
        self._status_lbl.configure(
            text=f"✓ Retour #{report.report_id[:6]} enregistré ({paths[0].name})",
            text_color=self._palette.success_text,
        )
        self._comment_box.delete("1.0", "end")
        self._expected_box.delete("1.0", "end")
        if callable(self._on_submitted):
            self._on_submitted(report, paths)

    def _open_latest_report(self) -> None:
        if self._last_report_paths is None:
            try:
                self._last_report_paths = self.controller.export_debug_reports()
            except Exception as exc:
                self._status_lbl.configure(
                    text=f"! Export impossible : {str(exc)[:90]}",
                    text_color=self._palette.warning_text,
                )
                return
        if not _open_path_in_os(self._last_report_paths[0]):
            self._status_lbl.configure(
                text="! Impossible d'ouvrir le fichier rapport.",
                text_color=self._palette.warning_text,
            )

    def _open_main_and_close(self) -> None:
        cb = self._on_open_main
        self.destroy()
        if callable(cb):
            cb()


class DebugReportsTab:
    """Construit et rafraîchit la vue Diagnostic et retours (sobre et accessible)."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        controller: TuxthographeController,
        on_new_feedback: Callable[[str], None],
        on_export_reports: Callable[[], tuple[Path, Path]],
        on_copy_text: Callable[[str], None],
        on_status: Callable[[str, str], None],
        palette: Optional[ThemePalette] = None,
    ) -> None:
        self.parent = parent
        self.controller = controller
        self._on_new_feedback = on_new_feedback
        self._on_export_reports = on_export_reports
        self._on_copy_text = on_copy_text
        self._on_status = on_status
        self._palette: ThemePalette = palette or LIGHT_PALETTE
        self._last_md_path: Optional[Path] = None
        self._wl_snippets: dict[str, str] = {}

        self._build()
        self.refresh()

    def apply_theme(self, palette: ThemePalette) -> None:
        """Reconstruit les composants thématisés avec la nouvelle palette."""
        self._palette = palette
        for child in self.parent.winfo_children():
            child.destroy()
        self._build()
        self.refresh()

    def _build(self) -> None:
        p = self._palette

        # Carte diagnostic système
        self._diag_card = ctk.CTkFrame(
            self.parent,
            fg_color=p.surface,
            border_width=p.border_width,
            border_color=p.border,
            corner_radius=4,
        )
        self._diag_card.pack(fill="x", padx=4, pady=(4, 10))

        diag_top = ctk.CTkFrame(self._diag_card, fg_color="transparent")
        diag_top.pack(fill="x", padx=16, pady=(12, 2))
        ctk.CTkLabel(
            diag_top,
            text="Environnement et diagnostic",
            font=ctk.CTkFont(family=UI_FONT, size=14, weight="bold"),
            text_color=p.text_primary,
        ).pack(side="left")
        self._counts_lbl = ctk.CTkLabel(
            diag_top,
            text="",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=p.accent_text,
        )
        self._counts_lbl.pack(side="right")

        self._env_lbl = ctk.CTkLabel(
            self._diag_card,
            text="",
            font=ctk.CTkFont(family=MONO_FONT, size=11),
            text_color=p.text_secondary,
            justify="left",
            anchor="w",
        )
        self._env_lbl.pack(fill="x", padx=16, pady=(4, 12))

        # Barre d'actions
        bar = ctk.CTkFrame(self.parent, fg_color="transparent")
        bar.pack(fill="x", padx=4, pady=(0, 10))

        ctk.CTkButton(
            bar,
            text="Nouveau retour",
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            height=34,
            command=lambda: self._on_new_feedback(""),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="Exporter (.md + .json)",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            height=34,
            command=self._handle_export,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="Dossier rapports",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            height=34,
            command=self._open_reports_folder,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="Copier le chemin",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            height=34,
            command=self._copy_report_path,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="Effacer les données",
            fg_color=p.danger_btn_bg,
            hover_color=p.danger_btn_hover,
            text_color=p.danger_btn_text,
            height=34,
            command=self._clear_data,
        ).pack(side="right")

        # Snippets Wayland (affichés uniquement sous Linux Wayland)
        self._wl_box: Optional[ctk.CTkTextbox] = None
        plat = platform_ops.get_platform_diagnostics()
        if plat.get("os") == "linux" and plat.get("session_type") == "wayland":
            wl_card = ctk.CTkFrame(
                self.parent,
                fg_color=p.surface,
                border_width=p.border_width,
                border_color=p.border_strong,
                corner_radius=4,
            )
            wl_card.pack(fill="x", padx=4, pady=(0, 10))
            wl_top = ctk.CTkFrame(wl_card, fg_color="transparent")
            wl_top.pack(fill="x", padx=14, pady=(10, 6))
            ctk.CTkLabel(
                wl_top,
                text="Raccourcis globaux Wayland",
                font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
                text_color=p.text_primary,
            ).pack(side="left")

            self._wl_snippets = platform_ops.get_wayland_hotkey_snippets(
                self.controller.config.fast_mode.hotkey,
                self.controller.config.reformulate_mode.hotkey,
                self.controller.config.feedback_hotkey,
            )
            comp = str(plat.get("compositor", "")).lower()
            default_key = next(
                (k for k in self._wl_snippets if comp and comp in k.lower()),
                next(iter(self._wl_snippets)),
            )

            ctk.CTkButton(
                wl_top,
                text="Copier la configuration",
                height=28,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self._copy_wayland_snippet,
            ).pack(side="right", padx=(8, 0))

            self._wl_menu = ctk.CTkOptionMenu(
                wl_top,
                values=list(self._wl_snippets.keys()),
                command=self._on_wayland_compositor_changed,
                width=260,
                height=28,
                fg_color=p.btn_secondary_bg,
                button_color=p.btn_secondary_bg,
                button_hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                dropdown_fg_color=p.surface,
                dropdown_text_color=p.text_primary,
            )
            self._wl_menu.set(default_key)
            self._wl_menu.pack(side="right")

            self._wl_box = ctk.CTkTextbox(
                wl_card,
                height=78,
                font=ctk.CTkFont(family=MONO_FONT, size=11),
                fg_color=p.input_bg,
                text_color=p.text_primary,
                border_width=p.border_width,
                border_color=p.border,
            )
            self._wl_box.pack(fill="x", padx=14, pady=(0, 12))
            self._on_wayland_compositor_changed(default_key)

        # Deux colonnes : Retours enregistrés & Traces récentes
        split = ctk.CTkFrame(self.parent, fg_color="transparent")
        split.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        split.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(
            split,
            text="Retours enregistrés",
            font=ctk.CTkFont(family=UI_FONT, size=13, weight="bold"),
            text_color=p.text_primary,
        ).grid(row=0, column=0, sticky="w", padx=4, pady=(0, 6))
        ctk.CTkLabel(
            split,
            text="Dernières traces techniques",
            font=ctk.CTkFont(family=UI_FONT, size=13, weight="bold"),
            text_color=p.text_primary,
        ).grid(row=0, column=1, sticky="w", padx=4, pady=(0, 6))

        self._fb_container = ctk.CTkFrame(split, fg_color="transparent")
        self._fb_container.grid(row=1, column=0, sticky="nsew", padx=(0, 6))

        self._trace_container = ctk.CTkFrame(split, fg_color="transparent")
        self._trace_container.grid(row=1, column=1, sticky="nsew", padx=(6, 0))

    def _on_wayland_compositor_changed(self, key: str) -> None:
        if self._wl_box is None:
            return
        snippet = self._wl_snippets.get(key, "")
        self._wl_box.configure(state="normal")
        self._wl_box.delete("1.0", "end")
        self._wl_box.insert("1.0", snippet)
        self._wl_box.configure(state="disabled")

    def _copy_wayland_snippet(self) -> None:
        if self._wl_box is None:
            return
        text = self._wl_box.get("1.0", "end-1c")
        if text.strip():
            self._on_copy_text(text)
            self._on_status("Configuration Wayland copiée.", self._palette.success_text)

    def _handle_export(self) -> None:
        md_path, json_path = self._on_export_reports()
        self._last_md_path = md_path
        self._on_status(f"Rapport exporté : {md_path.name} + {json_path.name}", self._palette.success_text)

    def _open_reports_folder(self) -> None:
        folder = self.controller.telemetry.storage_dir
        folder.mkdir(parents=True, exist_ok=True)
        if not _open_path_in_os(folder):
            self._on_status("Impossible d'ouvrir le dossier des rapports.", self._palette.warning_text)

    def _copy_report_path(self) -> None:
        if self._last_md_path is None:
            md_path, _ = self._on_export_reports()
            self._last_md_path = md_path
        self._on_copy_text(str(self._last_md_path))
        self._on_status(f"Chemin copié : {self._last_md_path}", self._palette.accent_text)

    def _clear_data(self) -> None:
        stats = self.controller.telemetry.get_summary_stats()
        if stats["feedbacks"] == 0 and stats["traces"] == 0:
            self._on_status("Aucune donnée de diagnostic à effacer.", self._palette.text_muted)
            return
        confirmed = messagebox.askyesno(
            "Effacer les données de diagnostic",
            f"Supprimer définitivement {stats['feedbacks']} retour(s) et {stats['traces']} trace(s) technique(s) ?",
        )
        if not confirmed:
            return
        self.controller.telemetry.clear_test_data()
        self.refresh()
        self._on_status("Données de diagnostic effacées.", self._palette.success_text)

    def refresh(self) -> None:
        p = self._palette
        env = self.controller.telemetry.collect_environment_snapshot(
            config=self.controller.config,
            ops_module=self.controller._ops,
            hotkey_errors=self.controller.hotkey_errors,
            local_ai_manager=getattr(self.controller, "local_ai", None),
        )
        plat = env.get("platform") or {}
        cfg = env.get("config") or {}
        stats = self.controller.telemetry.get_summary_stats()

        self._counts_lbl.configure(
            text=f"{stats['feedbacks']} retour(s) · {stats['traces']} trace(s) · {stats['anomalies']} anomalie(s)"
        )
        os_str = plat.get("pretty_name") or plat.get("platform") or plat.get("os")
        env_text = (
            f"OS : {os_str}  |  Session : {plat.get('session_type')} ({plat.get('compositor')})\n"
            f"Entrées/sorties : {plat.get('clipboard_backend')} / {plat.get('key_backend')}  |  "
            f"Fournisseur : {cfg.get('active_provider')}\n"
            f"Dossier : {self.controller.telemetry.storage_dir}"
        )
        self._env_lbl.configure(text=env_text)

        for child in self._fb_container.winfo_children():
            child.destroy()
        feedbacks = self.controller.telemetry.get_feedbacks()
        if not feedbacks:
            ctk.CTkLabel(
                self._fb_container,
                text="Aucun retour enregistré.\nClique sur Nouveau retour pour documenter une anomalie.",
                font=ctk.CTkFont(family=UI_FONT, size=12),
                text_color=p.text_muted,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=4, pady=12)
        else:
            for fb in feedbacks[:30]:
                self._render_feedback_card(fb)

        for child in self._trace_container.winfo_children():
            child.destroy()
        traces = self.controller.telemetry.get_recent_traces(30)
        if not traces:
            ctk.CTkLabel(
                self._trace_container,
                text="Aucune trace technique enregistrée.",
                font=ctk.CTkFont(family=UI_FONT, size=12),
                text_color=p.text_muted,
                anchor="w",
            ).pack(fill="x", padx=4, pady=12)
        else:
            for tr in traces:
                self._render_trace_card(tr)

    def _render_feedback_card(self, fb: FeedbackReport) -> None:
        p = self._palette
        card = ctk.CTkFrame(
            self._fb_container,
            fg_color=p.surface,
            border_width=p.border_width,
            border_color=p.border,
            corner_radius=4,
        )
        card.pack(fill="x", pady=4)
        if fb.severity == "Bloquant":
            sev_color = p.danger_text
            sev_mark = "✕"
        elif fb.severity == "Gênant":
            sev_color = p.warning_text
            sev_mark = "!"
        else:
            sev_color = p.text_muted
            sev_mark = "i"
        ctk.CTkLabel(
            card,
            text=f"{sev_mark} {fb.category_label} · {fb.severity}",
            font=ctk.CTkFont(family=UI_FONT, size=11, weight="bold"),
            text_color=sev_color,
        ).pack(anchor="w", padx=12, pady=(8, 1))
        ctk.CTkLabel(
            card,
            text=fb.local_datetime + (f" · trace {fb.linked_trace_id[:5]}" if fb.linked_trace_id else ""),
            font=ctk.CTkFont(family=UI_FONT, size=10),
            text_color=p.text_muted,
        ).pack(anchor="w", padx=12)
        ctk.CTkLabel(
            card,
            text=(fb.comment or fb.expected_text)[:240],
            font=ctk.CTkFont(family=UI_FONT, size=12),
            text_color=p.text_primary,
            wraplength=300,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(4, 10))

    def _render_trace_card(self, tr: OperationTrace) -> None:
        p = self._palette
        border_col = p.danger_text if tr.is_anomaly else p.border
        card = ctk.CTkFrame(
            self._trace_container,
            fg_color=p.surface,
            border_width=p.border_width,
            border_color=border_col,
            corner_radius=4,
        )
        card.pack(fill="x", pady=4)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 2))
        if tr.is_anomaly:
            status_col = p.danger_text
            mark = "✕"
        elif tr.outcome in ("success", "unchanged", "pasted_on_return"):
            status_col = p.success_text
            mark = "✓"
        else:
            status_col = p.warning_text
            mark = "!"
        app = tr.exe_name or tr.wm_class or tr.event_type
        hhmmss = tr.local_time.split(" ")[-1] if tr.local_time else ""
        ctk.CTkLabel(
            top,
            text=f"{mark} {hhmmss} · {app} · {tr.outcome}",
            font=ctk.CTkFont(family=UI_FONT, size=11, weight="bold"),
            text_color=status_col,
        ).pack(side="left")
        ctk.CTkButton(
            top,
            text="Signaler",
            width=72,
            height=24,
            font=ctk.CTkFont(family=UI_FONT, size=11),
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=lambda tid=tr.trace_id: self._on_new_feedback(tid),
        ).pack(side="right")

        detail = (
            tr.error_friendly
            or tr.toast_message
            or f"{tr.provider}/{tr.actual_model or tr.requested_model} · {tr.timings_ms.get('llm_ms', 0)} ms"
        )
        ctk.CTkLabel(
            card,
            text=detail[:180],
            font=ctk.CTkFont(family=UI_FONT, size=11),
            text_color=p.text_secondary,
            wraplength=300,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 8))
