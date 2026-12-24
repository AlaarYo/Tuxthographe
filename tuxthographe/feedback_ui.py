"""Fenêtre rapide de retour de test (1-clic) et onglet Debug / Rapports pour Tuxthographe."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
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

ACCENT_BLUE = "#38BDF8"
ACCENT_GREEN = "#22C55E"
ACCENT_AMBER = "#F59E0B"
ACCENT_RED = "#EF4444"
CARD_BG = "#18181B"
CARD_BORDER = "#27272A"
TEXT_MUTED = "#A1A1AA"

UI_FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO_FONT = "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"

_CAT_LABEL_TO_ID = {label: cid for cid, label in FEEDBACK_CATEGORIES}
_CAT_ID_TO_LABEL = dict(FEEDBACK_CATEGORIES)


def _open_path_in_os(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


def _apply_window_icon(win: tk.Misc, ico_path: Optional[Path] = None) -> None:
    """Applique l'icône Tux Professeur à une fenêtre Tk/CTk (avec délai anti-écrasement CTk)."""
    try:
        pil_img = create_tux_icon(state="ready", size=64, show_status_dot=False)
        from PIL import ImageTk

        photo = ImageTk.PhotoImage(pil_img)
        win.iconphoto(False, photo)  # type: ignore[attr-defined]
        setattr(win, "_tux_icon_photo_ref", photo)
    except Exception:
        pass
    if sys.platform == "win32" and ico_path and ico_path.exists():
        def _set_ico() -> None:
            try:
                win.iconbitmap(str(ico_path))  # type: ignore[attr-defined]
            except Exception:
                pass

        _set_ico()
        try:
            win.after(250, _set_ico)
        except Exception:
            pass


class FeedbackDialog(ctk.CTkToplevel):
    """Fenêtre de signalement rapide de bug ou retour UX (ouverte en 1 clic gauche)."""

    def __init__(
        self,
        master: tk.Misc,
        controller: TuxthographeController,
        active_window_snapshot: Optional[dict] = None,
        linked_trace_id: str = "",
        ico_path: Optional[Path] = None,
        on_open_main: Optional[Callable[[], None]] = None,
        on_submitted: Optional[Callable[[FeedbackReport, tuple[Path, Path]], None]] = None,
    ) -> None:
        super().__init__(master)
        self.controller = controller
        self._snapshot = dict(active_window_snapshot or {})
        self._on_open_main = on_open_main
        self._on_submitted = on_submitted
        self._last_report_paths: Optional[tuple[Path, Path]] = None
        self._choice_to_trace_id: dict[str, str] = {}

        self.title("Tuxthographe [TEST] — Retour rapide")
        self.geometry("680x690")
        self.minsize(580, 560)
        self.attributes("-topmost", True)
        self.after(200, lambda: self._safe_drop_topmost())
        _apply_window_icon(self, ico_path)

        # Logo CTkImage conservé sur l'instance
        self._logo_img = ctk.CTkImage(
            light_image=create_tux_icon(state="ready", size=64, show_status_dot=False),
            dark_image=create_tux_icon(state="ready", size=64, show_status_dot=False),
            size=(32, 32),
        )

        self._build_ui(linked_trace_id)
        self.bind("<Control-Return>", lambda _e: self._submit())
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
        # ── En-tête ──────────────────────────────────────────────────────────
        header = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=0, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", padx=16)
        ctk.CTkLabel(left, image=self._logo_img, text="").pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            left,
            text="Retour de test",
            font=ctk.CTkFont(family=UI_FONT, size=17, weight="bold"),
        ).pack(side="left")

        os_tag = "Windows" if sys.platform == "win32" else "Linux"
        prov_tag = get_provider_label(self.controller.config.active_provider, short=True)
        ctk.CTkLabel(
            header,
            text=f"{os_tag} · {prov_tag}",
            font=ctk.CTkFont(family=UI_FONT, size=12, weight="bold"),
            text_color=ACCENT_BLUE,
        ).pack(side="right", padx=18)

        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(10, 6))

        # ── Catégorie & Gravité ──────────────────────────────────────────────
        meta_card = ctk.CTkFrame(body, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=10)
        meta_card.pack(fill="x", pady=(0, 8))

        row1 = ctk.CTkFrame(meta_card, fg_color="transparent")
        row1.pack(fill="x", padx=12, pady=(10, 6))
        ctk.CTkLabel(row1, text="Catégorie :", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(0, 8))
        self._cat_menu = ctk.CTkOptionMenu(
            row1,
            values=[lbl for _, lbl in FEEDBACK_CATEGORIES],
            width=280,
        )
        self._cat_menu.set(_CAT_ID_TO_LABEL["app_bug"])
        self._cat_menu.pack(side="left")

        ctk.CTkLabel(row1, text="Gravité :", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(16, 8))
        self._sev_seg = ctk.CTkSegmentedButton(row1, values=FEEDBACK_SEVERITIES, height=28)
        self._sev_seg.set("Gênant")
        self._sev_seg.pack(side="left")

        # ── Trace / Contexte lié ─────────────────────────────────────────────
        row2 = ctk.CTkFrame(meta_card, fg_color="transparent")
        row2.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkLabel(row2, text="Contexte lié :", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=(0, 8))

        choices: list[str] = []
        self._choice_to_trace_id.clear()
        recent_traces = self.controller.telemetry.get_recent_traces(15)
        initial_choice = ""

        for tr in recent_traces:
            lbl = tr.short_summary + f" (#{tr.trace_id[:5]})"
            choices.append(lbl)
            self._choice_to_trace_id[lbl] = tr.trace_id
            if initial_trace_id and tr.trace_id == initial_trace_id:
                initial_choice = lbl

        snap_exe = str(self._snapshot.get("exe_name") or self._snapshot.get("wm_class") or "").strip()
        snap_title = str(self._snapshot.get("window_title") or "").strip()
        snap_label = f"Fenêtre active : {snap_exe or '?'} — {snap_title[:42]}" if (snap_exe or snap_title) else "Fenêtre active capturée"
        choices.append(snap_label)
        self._choice_to_trace_id[snap_label] = ""

        general_label = "Retour général / UI Tuxthographe"
        choices.append(general_label)
        self._choice_to_trace_id[general_label] = ""

        if not initial_choice:
            if recent_traces and not initial_trace_id:
                # Si la dernière trace est très récente ou si on vient du tray, propose la dernière trace
                initial_choice = choices[0]
            else:
                initial_choice = snap_label

        self._context_menu = ctk.CTkOptionMenu(
            row2,
            values=choices,
            width=460,
            command=self._on_context_changed,
        )
        self._context_menu.set(initial_choice)
        self._context_menu.pack(side="left", fill="x", expand=True)

        # ── Aperçu des infos capturées ───────────────────────────────────────
        preview_card = ctk.CTkFrame(body, fg_color="#111114", border_width=1, border_color=CARD_BORDER, corner_radius=10)
        preview_card.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            preview_card,
            text="Infos automatiques jointes au rapport :",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=12, pady=(8, 2))
        self._preview_text = ctk.CTkTextbox(
            preview_card,
            height=92,
            font=ctk.CTkFont(family=MONO_FONT, size=11),
            fg_color="transparent",
        )
        self._preview_text.pack(fill="x", padx=10, pady=(0, 8))
        self._update_preview()

        # ── Zone commentaire ─────────────────────────────────────────────────
        ctk.CTkLabel(
            body,
            text="Que s'est-il passé ? (Ctrl+Entrée pour enregistrer)",
            font=ctk.CTkFont(size=12, weight="bold"),
        ).pack(anchor="w", padx=2, pady=(2, 3))
        self._comment_box = ctk.CTkTextbox(body, height=115, font=ctk.CTkFont(family=UI_FONT, size=13))
        self._comment_box.pack(fill="x", pady=(0, 8))

        # ── Texte attendu (optionnel) ────────────────────────────────────────
        ctk.CTkLabel(
            body,
            text="Texte attendu / souhaité (optionnel) :",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=2, pady=(0, 3))
        self._expected_box = ctk.CTkTextbox(body, height=62, font=ctk.CTkFont(family=UI_FONT, size=12))
        self._expected_box.pack(fill="x", pady=(0, 8))

        # ── Options confidentialité ──────────────────────────────────────────
        self._include_texts_cb = ctk.CTkCheckBox(
            body,
            text="Inclure le texte original et le résultat corrigé",
        )
        self._include_texts_cb.select()
        self._include_texts_cb.pack(anchor="w", padx=4, pady=2)

        self._include_tech_cb = ctk.CTkCheckBox(
            body,
            text="Inclure les infos techniques (appli, fenêtre, URL, profil, focus/UIA, prompt, timings)",
        )
        self._include_tech_cb.select()
        self._include_tech_cb.pack(anchor="w", padx=4, pady=(2, 6))

        self._status_lbl = ctk.CTkLabel(body, text="", font=ctk.CTkFont(size=12), text_color=ACCENT_GREEN, anchor="w")
        self._status_lbl.pack(fill="x", padx=4, pady=(2, 2))

        # ── Boutons d'action ─────────────────────────────────────────────────
        footer = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=0, height=56)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self._save_btn = ctk.CTkButton(
            footer,
            text="💾 Enregistrer le retour",
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#052E16",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=34,
            command=self._submit,
        )
        self._save_btn.pack(side="left", padx=(14, 8), pady=11)

        self._open_report_btn = ctk.CTkButton(
            footer,
            text="📄 Ouvrir le rapport",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=34,
            command=self._open_latest_report,
        )
        self._open_report_btn.pack(side="left", padx=(0, 8), pady=11)

        if self._on_open_main is not None:
            ctk.CTkButton(
                footer,
                text="⚙️ Paramètres",
                fg_color="#27272A",
                hover_color="#3F3F46",
                width=116,
                height=34,
                command=self._open_main_and_close,
            ).pack(side="left", pady=11)

        ctk.CTkButton(
            footer,
            text="Fermer",
            fg_color="#27272A",
            hover_color="#3F3F46",
            width=82,
            height=34,
            command=self.destroy,
        ).pack(side="right", padx=14, pady=11)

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
                lines.append("Source : Dernière fenêtre active mémorisée avant le clic tray")
        else:
            lines.append("Aucun contexte applicatif spécifique — le rapport contiendra la config & l'environnement.")

        self._preview_text.configure(state="normal")
        self._preview_text.delete("1.0", "end")
        self._preview_text.insert("1.0", "\n".join(lines))
        self._preview_text.configure(state="disabled")

    def _submit(self) -> None:
        comment = self._comment_box.get("1.0", "end-1c").strip()
        expected = self._expected_box.get("1.0", "end-1c").strip()
        if not comment and not expected:
            self._status_lbl.configure(
                text="Écris quelques mots pour décrire le problème (ou un texte attendu).",
                text_color=ACCENT_AMBER,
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
        paths = self.controller.export_debug_reports()
        self._last_report_paths = paths
        self._status_lbl.configure(
            text=f"Retour #{report.report_id[:6]} enregistré et rapport mis à jour ✅ ({paths[0].name})",
            text_color=ACCENT_GREEN,
        )
        self._comment_box.delete("1.0", "end")
        self._expected_box.delete("1.0", "end")
        if callable(self._on_submitted):
            self._on_submitted(report, paths)

    def _open_latest_report(self) -> None:
        if self._last_report_paths is None:
            self._last_report_paths = self.controller.export_debug_reports()
        _open_path_in_os(self._last_report_paths[0])

    def _open_main_and_close(self) -> None:
        cb = self._on_open_main
        self.destroy()
        if callable(cb):
            cb()


class DebugReportsTab:
    """Construit et rafraîchit l'onglet 🧪 Retours & Debug."""

    def __init__(
        self,
        parent: ctk.CTkFrame,
        controller: TuxthographeController,
        on_new_feedback: Callable[[str], None],
        on_export_reports: Callable[[], tuple[Path, Path]],
        on_copy_text: Callable[[str], None],
        on_status: Callable[[str, str], None],
    ) -> None:
        self.parent = parent
        self.controller = controller
        self._on_new_feedback = on_new_feedback
        self._on_export_reports = on_export_reports
        self._on_copy_text = on_copy_text
        self._on_status = on_status
        self._last_md_path: Optional[Path] = None

        self._build()
        self.refresh()

    def _build(self) -> None:
        # Carte diagnostic système
        self._diag_card = ctk.CTkFrame(
            self.parent,
            fg_color=CARD_BG,
            border_width=1,
            border_color=CARD_BORDER,
            corner_radius=12,
        )
        self._diag_card.pack(fill="x", padx=8, pady=(6, 8))

        diag_top = ctk.CTkFrame(self._diag_card, fg_color="transparent")
        diag_top.pack(fill="x", padx=14, pady=(10, 2))
        ctk.CTkLabel(
            diag_top,
            text="🧪 Diagnostic environnement & Mode Test",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")
        self._counts_lbl = ctk.CTkLabel(
            diag_top,
            text="",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=ACCENT_BLUE,
        )
        self._counts_lbl.pack(side="right")

        self._env_lbl = ctk.CTkLabel(
            self._diag_card,
            text="",
            font=ctk.CTkFont(family=MONO_FONT, size=11),
            text_color=TEXT_MUTED,
            justify="left",
            anchor="w",
        )
        self._env_lbl.pack(fill="x", padx=14, pady=(2, 10))

        # Barre d'actions
        bar = ctk.CTkFrame(self.parent, fg_color="transparent")
        bar.pack(fill="x", padx=8, pady=(0, 8))

        ctk.CTkButton(
            bar,
            text="🐛 Nouveau retour",
            fg_color="#B45309",
            hover_color="#92400E",
            height=32,
            command=lambda: self._on_new_feedback(""),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="📦 Exporter rapport (.md + .json)",
            fg_color=ACCENT_GREEN,
            hover_color="#16A34A",
            text_color="#052E16",
            font=ctk.CTkFont(size=12, weight="bold"),
            height=32,
            command=self._handle_export,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="📂 Dossier rapports",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=32,
            command=self._open_reports_folder,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="📋 Copier chemin",
            fg_color="#27272A",
            hover_color="#3F3F46",
            height=32,
            command=self._copy_report_path,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            bar,
            text="🗑️ Vider",
            width=78,
            fg_color="#7F1D1D",
            hover_color="#991B1B",
            height=32,
            command=self._clear_data,
        ).pack(side="right")

        # Snippets Wayland (affiché uniquement sous Linux Wayland)
        plat = platform_ops.get_platform_diagnostics()
        if plat.get("os") == "linux" and plat.get("session_type") == "wayland":
            wl_card = ctk.CTkFrame(
                self.parent,
                fg_color="#0F172A",
                border_width=1,
                border_color="#1E3A5F",
                corner_radius=10,
            )
            wl_card.pack(fill="x", padx=8, pady=(0, 8))
            ctk.CTkLabel(
                wl_card,
                text=f"Raccourcis globaux Wayland ({plat.get('compositor', 'wayland')}) — à copier dans la config compositeur :",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=ACCENT_BLUE,
            ).pack(anchor="w", padx=12, pady=(8, 4))
            snippets = platform_ops.get_wayland_hotkey_snippets(
                self.controller.config.fast_mode.hotkey,
                self.controller.config.reformulate_mode.hotkey,
                self.controller.config.feedback_hotkey,
            )
            comp = str(plat.get("compositor", "")).lower()
            default_key = next((k for k in snippets if comp in k.lower()), next(iter(snippets)))
            self._wl_box = ctk.CTkTextbox(wl_card, height=68, font=ctk.CTkFont(family=MONO_FONT, size=11))
            self._wl_box.pack(fill="x", padx=12, pady=(0, 8))
            self._wl_box.insert("1.0", snippets[default_key])
            self._wl_box.configure(state="disabled")

        # Vue à deux colonnes : Retours enregistrés & Traces techniques récentes
        split = ctk.CTkFrame(self.parent, fg_color="transparent")
        split.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        split.grid_columnconfigure((0, 1), weight=1)
        split.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(split, text="Retours utilisateur", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(0, 4)
        )
        ctk.CTkLabel(split, text="Dernières traces techniques (erreurs incluses)", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=1, sticky="w", padx=8, pady=(0, 4)
        )

        self._fb_scroll = ctk.CTkScrollableFrame(split, fg_color="transparent")
        self._fb_scroll.grid(row=1, column=0, sticky="nsew", padx=(0, 4))

        self._trace_scroll = ctk.CTkScrollableFrame(split, fg_color="transparent")
        self._trace_scroll.grid(row=1, column=1, sticky="nsew", padx=(4, 0))

    def _handle_export(self) -> None:
        md_path, json_path = self._on_export_reports()
        self._last_md_path = md_path
        self._on_status(f"Rapport exporté : {md_path.name} + {json_path.name}", ACCENT_GREEN)

    def _open_reports_folder(self) -> None:
        folder = self.controller.telemetry.storage_dir
        folder.mkdir(parents=True, exist_ok=True)
        _open_path_in_os(folder)

    def _copy_report_path(self) -> None:
        if self._last_md_path is None:
            md_path, _ = self._on_export_reports()
            self._last_md_path = md_path
        self._on_copy_text(str(self._last_md_path))
        self._on_status(f"Chemin copié : {self._last_md_path}", ACCENT_BLUE)

    def _clear_data(self) -> None:
        self.controller.telemetry.clear_test_data()
        self.refresh()
        self._on_status("Données de test effacées.", ACCENT_GREEN)

    def refresh(self) -> None:
        env = self.controller.telemetry.collect_environment_snapshot(
            config=self.controller.config,
            ops_module=self.controller._ops,
            hotkey_errors=self.controller.hotkey_errors,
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
            f"I/O : {plat.get('clipboard_backend')} / {plat.get('key_backend')}  |  "
            f"LLM actif : {cfg.get('active_provider')}  |  Dossier : {self.controller.telemetry.storage_dir}"
        )
        self._env_lbl.configure(text=env_text)

        # Liste retours
        for child in self._fb_scroll.winfo_children():
            child.destroy()
        feedbacks = self.controller.telemetry.get_feedbacks()
        if not feedbacks:
            ctk.CTkLabel(
                self._fb_scroll,
                text="Aucun retour encore.\nClique gauche sur Tux dans la barre ou appuie sur le raccourci Retour.",
                font=ctk.CTkFont(size=12),
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(pady=30)
        else:
            for fb in feedbacks[:30]:
                self._render_feedback_card(fb)

        # Liste traces
        for child in self._trace_scroll.winfo_children():
            child.destroy()
        traces = self.controller.telemetry.get_recent_traces(30)
        if not traces:
            ctk.CTkLabel(
                self._trace_scroll,
                text="Aucune trace technique enregistrée.",
                font=ctk.CTkFont(size=12),
                text_color=TEXT_MUTED,
            ).pack(pady=30)
        else:
            for tr in traces:
                self._render_trace_card(tr)

    def _render_feedback_card(self, fb: FeedbackReport) -> None:
        card = ctk.CTkFrame(self._fb_scroll, fg_color=CARD_BG, border_width=1, border_color=CARD_BORDER, corner_radius=8)
        card.pack(fill="x", padx=2, pady=4)
        sev_color = ACCENT_RED if fb.severity == "Bloquant" else ACCENT_AMBER if fb.severity == "Gênant" else TEXT_MUTED
        ctk.CTkLabel(
            card,
            text=f"{fb.category_label} · {fb.severity}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=sev_color,
        ).pack(anchor="w", padx=10, pady=(6, 1))
        ctk.CTkLabel(
            card,
            text=fb.local_datetime + (f" · trace {fb.linked_trace_id[:5]}" if fb.linked_trace_id else ""),
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=10)
        ctk.CTkLabel(
            card,
            text=(fb.comment or fb.expected_text)[:220],
            font=ctk.CTkFont(size=12),
            wraplength=340,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=10, pady=(4, 8))

    def _render_trace_card(self, tr: OperationTrace) -> None:
        border_col = "#7F1D1D" if tr.is_anomaly else CARD_BORDER
        card = ctk.CTkFrame(self._trace_scroll, fg_color=CARD_BG, border_width=1, border_color=border_col, corner_radius=8)
        card.pack(fill="x", padx=2, pady=3)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(6, 2))
        status_col = ACCENT_RED if tr.is_anomaly else ACCENT_GREEN if tr.outcome in ("success", "unchanged", "pasted_on_return") else ACCENT_AMBER
        app = tr.exe_name or tr.wm_class or tr.event_type
        hhmmss = tr.local_time.split(" ")[-1] if tr.local_time else ""
        ctk.CTkLabel(
            top,
            text=f"{hhmmss} · {app} · {tr.outcome}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=status_col,
        ).pack(side="left")
        ctk.CTkButton(
            top,
            text="🐛",
            width=30,
            height=22,
            fg_color="#27272A",
            hover_color="#B45309",
            command=lambda tid=tr.trace_id: self._on_new_feedback(tid),
        ).pack(side="right")

        detail = tr.error_friendly or tr.toast_message or f"{tr.provider}/{tr.actual_model or tr.requested_model} · {tr.timings_ms.get('llm_ms', 0)} ms"
        ctk.CTkLabel(
            card,
            text=detail[:160],
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            wraplength=340,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=10, pady=(0, 6))
