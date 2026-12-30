"""Fenêtres modales v0.5 (Erreurs TUX-*, Crash anonyme, QR Code, Aide IA, Mise à jour, Alerte 4G)."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from typing import Any, Callable, Optional

import customtkinter as ctk

from tuxthographe import __version__
from tuxthographe.config import AppConfig, get_reports_dir, resolve_resource_path
from tuxthographe.core.ai_help import (
    build_ai_help_context,
    build_ai_help_prompt,
    build_desktop_ai_help_action,
)
from tuxthographe.core.bug_reporter import (
    BugReportClient,
    MAX_REPORT_BYTES,
    _sanitize_tree,
    build_v2_report_payload,
    enforce_payload_size_limit,
    export_v2_report_files,
    format_offline_markdown,
    format_readable_preview,
    resolve_worker_url,
    sanitize_crash_text,
)
from tuxthographe.core.error_catalog import ErrorDescriptor, get_error_descriptor
from tuxthographe.core.qr_transfer import (
    LanSyncServer,
    encrypt_keys_payload,
    generate_pin,
    render_qr_image,
)
from tuxthographe.feedback_ui import _apply_window_icon
from tuxthographe.theme import DARK_PALETTE, ThemePalette
from tuxthographe.ui.helpers import MONO_FONT, UI_FONT, install_focus_rings, safe_open_path
from tuxthographe.updater import UpdateCheckResult, ignore_update_version


def _center_modal(win: ctk.CTkToplevel, master: tk.Misc, width: int, height: int) -> None:
    try:
        win.update_idletasks()
        mx = master.winfo_rootx()
        my = master.winfo_rooty()
        mw = master.winfo_width()
        mh = master.winfo_height()
        if mw > 100 and mh > 100:
            x = max(20, mx + (mw - width) // 2)
            y = max(20, my + (mh - height) // 2)
            win.geometry(f"{width}x{height}+{x}+{y}")
            return
    except Exception:
        pass
    win.geometry(f"{width}x{height}")


def bring_toplevel_to_front(
    win: ctk.CTkToplevel,
    master: Optional[tk.Misc] = None,
    *,
    modal: bool = False,
) -> None:
    """Maintient une fenêtre fille (modale/tutoriel) au-dessus de la fenêtre parente sous Windows/Linux."""
    try:
        if master is not None and master.winfo_exists():
            win.transient(master)  # type: ignore[arg-type]
    except Exception:
        pass
    try:
        if master is not None and master.winfo_exists() and master.state() == "withdrawn":
            return
    except Exception:
        pass
    try:
        win.attributes("-topmost", True)
        win.lift()
        win.focus_force()
    except Exception:
        pass
    if modal:
        try:
            win.grab_set()
        except Exception:
            pass

    def _release_topmost() -> None:
        try:
            if not win.winfo_exists():
                return
            win.attributes("-topmost", False)
            win.lift()
            win.focus_force()
        except Exception:
            pass

    try:
        win.after(260, _release_topmost)
    except Exception:
        pass


class ErrorCatalogModal(ctk.CTkToplevel):
    """Affiche une erreur du catalogue TUX-* en français simple avec actions directes."""

    def __init__(
        self,
        master: tk.Misc,
        error_code: str,
        *,
        detail: str = "",
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
        on_install_offline: Optional[Callable[[], None]] = None,
        on_open_ai_help: Optional[Callable[[str], None]] = None,
        on_open_engines: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self.descriptor: ErrorDescriptor = get_error_descriptor(error_code)
        self._on_install_offline = on_install_offline
        self._on_open_ai_help = on_open_ai_help
        self._on_open_engines = on_open_engines

        self.title(f"Tuxthographe — {self.descriptor.title}")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(460, 300)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 520, 360)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self.destroy())
        if callable(self._on_open_ai_help):
            self.bind("<F1>", lambda _e: self._on_open_ai_help(self.descriptor.code))

        self._build_ui(detail)
        install_focus_rings(self, self._palette)

    def _build_ui(self, detail: str) -> None:
        p = self._palette
        container = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        container.pack(fill="both", expand=True, padx=18, pady=18)

        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(16, 6))
        ctk.CTkLabel(
            header,
            text=f"!  {self.descriptor.title}",
            font=(UI_FONT, 17, "bold"),
            text_color=p.warning_text if self.descriptor.category == "privacy" else p.danger_text,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            header,
            text=self.descriptor.code,
            font=(MONO_FONT, 11),
            text_color=p.text_muted,
        ).pack(side="right")

        ctk.CTkLabel(
            container,
            text=self.descriptor.message,
            font=(UI_FONT, 13),
            text_color=p.text_primary,
            justify="left",
            wraplength=440,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(4, 10))

        if detail.strip() and self.descriptor.code not in detail:
            ctk.CTkLabel(
                container,
                text=detail.strip()[:220],
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                justify="left",
                wraplength=440,
                anchor="w",
            ).pack(fill="x", padx=18, pady=(0, 8))

        if self.descriptor.actions:
            box = ctk.CTkFrame(container, fg_color=p.surface_alt, corner_radius=4)
            box.pack(fill="x", padx=18, pady=(4, 12))
            ctk.CTkLabel(
                box,
                text="Que faire ?",
                font=(UI_FONT, 12, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 4))
            for act in self.descriptor.actions:
                ctk.CTkLabel(
                    box,
                    text=f"• {act}",
                    font=(UI_FONT, 12),
                    text_color=p.text_secondary,
                    justify="left",
                    wraplength=420,
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(0, 6))

        self.install_offline_btn: Optional[ctk.CTkButton] = None
        if (
            self.descriptor.code in ("TUX-PRIV-BLOCK", "TUX-NET-OFF", "TUX-LOC-UNAVAIL")
            and callable(self._on_install_offline)
        ):
            def _do_install() -> None:
                cb = self._on_install_offline
                self.destroy()
                if cb:
                    cb()

            self.install_offline_btn = ctk.CTkButton(
                container,
                text="Installer la correction hors-ligne (15 Mo)",
                height=38,
                font=(UI_FONT, 13, "bold"),
                fg_color=p.accent,
                hover_color=p.accent_hover,
                text_color=p.text_on_accent,
                command=_do_install,
            )
            self.install_offline_btn.pack(fill="x", padx=18, pady=(0, 10))

        btns = ctk.CTkFrame(container, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(4, 16), side="bottom")

        if callable(self._on_open_ai_help):
            def _help() -> None:
                code = self.descriptor.code
                cb = self._on_open_ai_help
                self.destroy()
                if cb:
                    cb(code)

            ctk.CTkButton(
                btns,
                text="Aide (mon IA)",
                width=120,
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=_help,
            ).pack(side="left")

        if callable(self._on_open_engines) and self.descriptor.category == "api":
            def _open_eng() -> None:
                cb = self._on_open_engines
                self.destroy()
                if cb:
                    cb()

            ctk.CTkButton(
                btns,
                text="Ouvrir Moteur & Clés",
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=_open_eng,
            ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            btns,
            text="Fermer",
            width=100,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.destroy,
        ).pack(side="right")


class CrashReportModal(ctk.CTkToplevel):
    """Rapport de bug ou de crash 100 % anonyme (schéma v2, aperçu avant envoi + secours hors-ligne)."""

    def __init__(
        self,
        master: tk.Misc,
        config: AppConfig,
        *,
        payload: Optional[dict[str, Any]] = None,
        is_crash: bool = False,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
        on_resolved: Optional[Callable[[], None]] = None,
        on_notify: Optional[Callable[[str, str], None]] = None,
        env_snapshot: Optional[dict[str, Any]] = None,
        client_factory: Optional[Callable[[str], BugReportClient]] = None,
        post_ui: Optional[Callable[[Callable[[], None]], None]] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self._config = config
        self._is_crash = bool(is_crash)
        self._on_resolved = on_resolved
        self._on_notify = on_notify
        self._client_factory = client_factory
        self._post_ui = post_ui
        self._env_snapshot = env_snapshot
        self._local_ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._local_poll_id: Optional[str] = None

        if payload is not None:
            self._payload = dict(payload)
        else:
            self._payload = build_v2_report_payload(
                report_type="bug",
                severity="genant",
                area="ui",
                summary="Signalement envoyé depuis Réglages",
                config=config,
                env_snapshot=env_snapshot,
                simple_mode=not config.advanced_mode,
            )

        self.has_contact_field = False  # Décision Q4.1 : 100 % anonyme

        title = "Rapport de plantage (anonyme)" if self._is_crash else "Signaler un bug (anonyme)"
        self.title(f"Tuxthographe — {title}")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(560, 480)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 640, 560)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self.destroy())

        self._build_ui()
        install_focus_rings(self, self._palette)

    def _build_ui(self) -> None:
        p = self._palette
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        heading = (
            "Un plantage récent a été détecté"
            if self._is_crash
            else "Signaler un problème (100 % anonyme)"
        )
        ctk.CTkLabel(
            outer,
            text=heading,
            font=(UI_FONT, 16, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 4))

        ctk.CTkLabel(
            outer,
            text=(
                "Ce rapport est strictement anonyme : il ne contient ni prénom, ni texte rédigé, "
                "ni clé API, ni chemin personnel. Tu peux tout relire ci-dessous avant l'envoi."
            ),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            justify="left",
            wraplength=560,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 10))

        self._desc_entry: Optional[ctk.CTkTextbox] = None
        if not self._is_crash:
            ctk.CTkLabel(
                outer,
                text="Que s'est-il passé ? (optionnel)",
                font=(UI_FONT, 12, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=18, pady=(0, 4))
            self._desc_entry = ctk.CTkTextbox(
                outer,
                height=74,
                font=(UI_FONT, 12),
                fg_color=p.input_bg,
                text_color=p.text_primary,
                border_width=p.border_width,
                border_color=p.border,
            )
            self._desc_entry.pack(fill="x", padx=18, pady=(0, 10))

        ctk.CTkLabel(
            outer,
            text="Aperçu exact des informations techniques incluses :",
            font=(UI_FONT, 12, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 4))

        self._preview_box = ctk.CTkTextbox(
            outer,
            height=190,
            font=(MONO_FONT, 11),
            fg_color=p.input_bg,
            text_color=p.text_secondary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._preview_box.pack(fill="both", expand=True, padx=18, pady=(0, 10))
        self._preview_box.insert("1.0", format_readable_preview(self._payload))
        self._preview_box.configure(state="disabled")

        self._status_label = ctk.CTkLabel(
            outer,
            text="",
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=560,
            anchor="w",
            justify="left",
        )
        self._status_label.pack(fill="x", padx=18, pady=(0, 8))

        btns = ctk.CTkFrame(outer, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(0, 16))

        self._send_btn = ctk.CTkButton(
            btns,
            text="Envoyer le rapport",
            height=36,
            font=(UI_FONT, 13, "bold"),
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._on_send,
        )
        self._send_btn.pack(side="left")

        ctk.CTkButton(
            btns,
            text="Copier le rapport",
            height=36,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._on_copy,
        ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            btns,
            text="Enregistrer le fichier",
            height=36,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._on_export,
        ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            btns,
            text="Ignorer" if self._is_crash else "Fermer",
            height=36,
            width=90,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._on_ignore,
        ).pack(side="right")

    def _collect_extra_secrets(self) -> tuple[str, ...]:
        secrets_list: list[str] = []
        for pid in ("gemini", "claude", "openai_compatible"):
            for k in self._config.get_effective_api_keys(pid):
                clean = str(k or "").strip()
                if len(clean) >= 8 and clean not in secrets_list:
                    secrets_list.append(clean)
        return tuple(secrets_list)

    def _current_payload(self) -> dict[str, Any]:
        secrets_tuple = self._collect_extra_secrets()
        payload = dict(self._payload)
        if self._desc_entry is not None:
            desc = self._desc_entry.get("1.0", "end-1c").strip()
            if desc:
                payload["summary"] = sanitize_crash_text(desc, secrets_tuple)[:1200]
        sanitized = _sanitize_tree(payload, secrets_tuple)
        return enforce_payload_size_limit(sanitized, MAX_REPORT_BYTES)

    def _on_copy(self) -> None:
        md = format_offline_markdown(self._current_payload())
        target = self.master if self.master is not None else self
        try:
            target.clipboard_clear()
            target.clipboard_append(md)
            target.update_idletasks()
        except Exception:
            self.clipboard_clear()
            self.clipboard_append(md)
        self._status_label.configure(
            text="✓ Rapport copié dans le presse-papier.",
            text_color=self._palette.success_text,
        )

    def _on_export(self) -> None:
        try:
            md_path, _json_path = export_v2_report_files(self._current_payload(), get_reports_dir())
            self._status_label.configure(
                text=f"✓ Rapport enregistré : {md_path.name}",
                text_color=self._palette.success_text,
            )
            safe_open_path(md_path.parent)
        except Exception as exc:
            self._status_label.configure(
                text=f"✕ Impossible d'exporter : {str(exc)[:100]}",
                text_color=self._palette.danger_text,
            )

    def _on_send(self) -> None:
        payload = self._current_payload()
        extra_secrets = self._collect_extra_secrets()
        worker_url = resolve_worker_url(self._config)
        self._send_btn.configure(state="disabled", text="Envoi…")
        self._status_label.configure(
            text="Envoi anonyme en cours…",
            text_color=self._palette.accent_text,
        )

        def _worker() -> None:
            try:
                client = (
                    self._client_factory(worker_url)
                    if callable(self._client_factory)
                    else BugReportClient(worker_url)
                )
                res = client.send_report(payload, extra_secrets=extra_secrets)
                ok = bool(res.ok)
                msg = str(res.message)
            except Exception as exc:
                ok = False
                msg = f"Échec de l'envoi : {str(exc)[:110]}"

            def _apply() -> None:
                try:
                    if not self.winfo_exists():
                        return
                except Exception:
                    return
                self._send_btn.configure(state="normal", text="Envoyer le rapport")
                if ok:
                    if callable(self._on_resolved):
                        self._on_resolved()
                    if callable(self._on_notify):
                        self._on_notify(msg, "success")
                    self._status_label.configure(
                        text="✓ " + msg,
                        text_color=self._palette.success_text,
                    )
                    self.after(900, self.destroy)
                else:
                    self._status_label.configure(
                        text="! " + msg,
                        text_color=self._palette.warning_text,
                    )

            if callable(self._post_ui):
                self._post_ui(_apply)
            else:
                self._local_ui_queue.put(_apply)

        if not callable(self._post_ui):
            self._schedule_local_poll()
        threading.Thread(target=_worker, daemon=True).start()

    def _schedule_local_poll(self) -> None:
        if self._local_poll_id is not None:
            return
        try:
            if not self.winfo_exists():
                return
            self._local_poll_id = self.after(60, self._drain_local_ui_queue)
        except Exception:
            pass

    def _drain_local_ui_queue(self) -> None:
        self._local_poll_id = None
        try:
            while True:
                fn = self._local_ui_queue.get_nowait()
                fn()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            if self.winfo_exists():
                self._schedule_local_poll()
        except Exception:
            pass

    def destroy(self) -> None:
        if self._local_poll_id is not None:
            try:
                self.after_cancel(self._local_poll_id)
            except Exception:
                pass
            self._local_poll_id = None
        super().destroy()

    def _on_ignore(self) -> None:
        if self._is_crash and callable(self._on_resolved):
            self._on_resolved()
        self.destroy()


class QRTransferModal(ctk.CTkToplevel):
    """Transfert chiffré des clés API vers téléphone (QR AES-256-GCM + PIN 6 chiffres)."""

    def __init__(
        self,
        master: tk.Misc,
        config: AppConfig,
        *,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self._config = config
        self._pin = generate_pin()
        self._qr_ctk_img: Optional[ctk.CTkImage] = None
        self._lan_server: Optional[LanSyncServer] = None

        self.title("Tuxthographe — Transférer vers mon téléphone")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(460, 520)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 500, 600)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self._close())
        self.protocol("WM_DELETE_WINDOW", self._close)

        self._build_ui()
        install_focus_rings(self, self._palette)
        self._refresh_qr()

    def _build_ui(self) -> None:
        p = self._palette
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            outer,
            text="Transférer mes clés vers mon téléphone",
            font=(UI_FONT, 16, "bold"),
            text_color=p.text_primary,
        ).pack(padx=18, pady=(16, 4))

        ctk.CTkLabel(
            outer,
            text=(
                "Ouvre Tuxthographe sur ton téléphone, scanne ce QR code puis saisis "
                "le code à 6 chiffres ci-dessous. Tes clés sont chiffrées de bout en bout."
            ),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=420,
            justify="center",
        ).pack(padx=18, pady=(0, 12))

        self._qr_holder = ctk.CTkFrame(outer, fg_color="#FFFFFF", corner_radius=4, width=252, height=252)
        self._qr_holder.pack(pady=4)
        self._qr_label = ctk.CTkLabel(self._qr_holder, text="")
        self._qr_label.pack(padx=10, pady=10)

        self._pin_label = ctk.CTkLabel(
            outer,
            text="",
            font=(MONO_FONT, 24, "bold"),
            text_color=p.accent_text,
        )
        self._pin_label.pack(pady=(12, 4))

        self._info_label = ctk.CTkLabel(
            outer,
            text="",
            font=(UI_FONT, 12),
            text_color=p.text_muted,
            wraplength=420,
            justify="center",
        )
        self._info_label.pack(padx=18, pady=(0, 12))

        row = ctk.CTkFrame(outer, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(4, 10))
        ctk.CTkButton(
            row,
            text="Nouveau code PIN",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._regenerate_pin,
        ).pack(side="left")

        if self._config.advanced_mode:
            self._lan_btn = ctk.CTkButton(
                row,
                text="Synchro complète Wi-Fi",
                fg_color=p.btn_secondary_bg,
                hover_color=p.btn_secondary_hover,
                text_color=p.btn_secondary_text,
                command=self._toggle_lan_sync,
            )
            self._lan_btn.pack(side="left", padx=(8, 0))
        else:
            self._lan_btn = None

        ctk.CTkButton(
            row,
            text="Fermer",
            width=90,
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._close,
        ).pack(side="right")

    @property
    def pin(self) -> str:
        return self._pin

    def _has_any_key(self) -> bool:
        for pid in ("gemini", "claude", "openai_compatible"):
            if self._config.get_stored_api_keys(pid):
                return True
        return False

    def _refresh_qr(self) -> None:
        self._stop_lan()
        formatted_pin = f"{self._pin[:3]} {self._pin[3:]}"
        self._pin_label.configure(text=f"PIN : {formatted_pin}")
        if not self._has_any_key():
            self._qr_label.configure(
                text="Ajoute d'abord au moins\nune clé API dans Moteur & Clés.",
                image=None,
                text_color="#111827",
                font=(UI_FONT, 12),
                width=230,
                height=230,
            )
            self._info_label.configure(text="Aucune clé API à transférer pour le moment.")
            return
        try:
            payload = encrypt_keys_payload(self._config, self._pin)
            pil_img = render_qr_image(payload, scale=6, border=2)
            self._qr_ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(232, 232))
            self._qr_label.configure(image=self._qr_ctk_img, text="")
            self._info_label.configure(
                text="QR prêt — fonctionne même sans Wi-Fi commun."
            )
        except Exception as exc:
            self._qr_label.configure(
                text=f"Impossible de générer le QR :\n{str(exc)[:120]}",
                image=None,
                text_color="#B91C1C",
            )
            self._info_label.configure(text="")

    def _regenerate_pin(self) -> None:
        self._pin = generate_pin()
        self._refresh_qr()

    def _toggle_lan_sync(self) -> None:
        if self._lan_server is not None:
            self._refresh_qr()
            if self._lan_btn:
                self._lan_btn.configure(text="Synchro complète Wi-Fi")
            return
        try:
            srv = LanSyncServer(self._config, pin=self._pin).start()
            self._lan_server = srv
            pil_img = render_qr_image(srv.pairing_qr_text, scale=6, border=2)
            self._qr_ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(232, 232))
            self._qr_label.configure(image=self._qr_ctk_img, text="")
            self._info_label.configure(
                text="Serveur Wi-Fi local actif (usage unique, expire dans 2 minutes)."
            )
            if self._lan_btn:
                self._lan_btn.configure(text="Revenir au QR compact")
        except Exception as exc:
            self._info_label.configure(text=f"Erreur Wi-Fi local : {str(exc)[:100]}")

    def _stop_lan(self) -> None:
        if self._lan_server is not None:
            try:
                self._lan_server.stop()
            except Exception:
                pass
            self._lan_server = None

    def _close(self) -> None:
        self._stop_lan()
        self.destroy()

    def destroy(self) -> None:
        self._stop_lan()
        super().destroy()


class AIHelpModal(ctk.CTkToplevel):
    """Aide (mon IA) PC : copie uniquement le prompt sanitisé (aucun lien vers un site d'IA, Q4.2)."""

    def __init__(
        self,
        master: tk.Misc,
        config: AppConfig,
        *,
        current_screen: str = "Accueil",
        last_error_code: str = "",
        hardware_snapshot: Optional[dict[str, Any]] = None,
        network_snapshot: Optional[dict[str, Any]] = None,
        local_ai_snapshot: Optional[dict[str, Any]] = None,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        ctx = build_ai_help_context(
            config,
            current_screen=current_screen,
            last_error_code=last_error_code,
            hardware_snapshot=hardware_snapshot,
            network_snapshot=network_snapshot,
            local_ai_snapshot=local_ai_snapshot,
        )
        secrets = [
            k
            for pid in ("gemini", "claude", "openai_compatible")
            for k in config.get_effective_api_keys(pid)
        ]
        prompt = build_ai_help_prompt(ctx, extra_secrets=secrets)
        self.action = build_desktop_ai_help_action(prompt)
        self.copied_prompt = self.action.clipboard_text
        self.has_external_ai_buttons = False  # Décision Q4.2 : copie seule sur PC

        self.title("Tuxthographe — Aide (mon IA)")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(480, 320)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 540, 420)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self.destroy())

        self._copy_prompt()
        self._build_ui()
        install_focus_rings(self, self._palette)

    def _copy_prompt(self) -> None:
        try:
            target = self.master if self.master is not None else self
            target.clipboard_clear()
            target.clipboard_append(self.action.clipboard_text)
            target.update_idletasks()
        except Exception:
            pass

    def _build_ui(self) -> None:
        p = self._palette
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            outer,
            text="✓  Message d'aide copié !",
            font=(UI_FONT, 17, "bold"),
            text_color=p.success_text,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 6))

        ctk.CTkLabel(
            outer,
            text=self.action.user_instruction_fr,
            font=(UI_FONT, 13),
            text_color=p.text_primary,
            wraplength=470,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 8))

        ctk.CTkLabel(
            outer,
            text="Aucune donnée personnelle ni clé API n'est incluse.",
            font=(UI_FONT, 12),
            text_color=p.text_muted,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 10))

        self._preview_visible = False
        self._preview_box = ctk.CTkTextbox(
            outer,
            height=160,
            font=(MONO_FONT, 11),
            fg_color=p.input_bg,
            text_color=p.text_secondary,
            border_width=p.border_width,
            border_color=p.border,
        )
        self._preview_box.insert("1.0", self.action.clipboard_text)
        self._preview_box.configure(state="disabled")

        self._toggle_btn = ctk.CTkButton(
            outer,
            text="Voir le message copié",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            anchor="w",
            command=self._toggle_preview,
        )
        self._toggle_btn.pack(fill="x", padx=18, pady=(0, 10))

        btns = ctk.CTkFrame(outer, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(4, 16), side="bottom")
        ctk.CTkButton(
            btns,
            text="Copier à nouveau",
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=self._copy_again,
        ).pack(side="left")
        self._feedback_lbl = ctk.CTkLabel(btns, text="", font=(UI_FONT, 12), text_color=p.success_text)
        self._feedback_lbl.pack(side="left", padx=10)
        ctk.CTkButton(
            btns,
            text="Fermer",
            width=90,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.destroy,
        ).pack(side="right")

    def _toggle_preview(self) -> None:
        if self._preview_visible:
            self._preview_box.pack_forget()
            self._toggle_btn.configure(text="Voir le message copié")
            self._preview_visible = False
        else:
            self._preview_box.pack(fill="both", expand=True, padx=18, pady=(0, 10), before=self._toggle_btn)
            self._toggle_btn.configure(text="Masquer le message")
            self._preview_visible = True

    def _copy_again(self) -> None:
        self._copy_prompt()
        self._feedback_lbl.configure(text="Copié ✓")


class UpdateAvailableModal(ctk.CTkToplevel):
    """Proposition optionnelle de mise à jour (Mettre à jour / Plus tard / Ignorer)."""

    def __init__(
        self,
        master: tk.Misc,
        update_info: UpdateCheckResult,
        config: AppConfig,
        *,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
        on_update: Optional[Callable[[UpdateCheckResult], None]] = None,
        on_ignored: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self._update_info = update_info
        self._config = config
        self._on_update = on_update
        self._on_ignored = on_ignored

        self.title(f"Tuxthographe — Mise à jour {update_info.latest_version}")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(460, 310)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 520, 380)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self.destroy())

        self._build_ui()
        install_focus_rings(self, self._palette)

    def _build_ui(self) -> None:
        p = self._palette
        u = self._update_info
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            outer,
            text=f"↑  Nouvelle version disponible : {u.latest_version}",
            font=(UI_FONT, 16, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 4))

        ctk.CTkLabel(
            outer,
            text=f"Version actuelle : {__version__}",
            font=(UI_FONT, 12),
            text_color=p.text_muted,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 10))

        notes = (u.release_notes or "").strip() or "Améliorations et corrections de bugs."
        box = ctk.CTkTextbox(
            outer,
            height=150,
            font=(UI_FONT, 12),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
        )
        box.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        box.insert("1.0", notes[:2000])
        box.configure(state="disabled")

        btns = ctk.CTkFrame(outer, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(0, 16))

        def _do_update() -> None:
            cb = self._on_update
            self.destroy()
            if cb:
                cb(u)

        def _do_ignore() -> None:
            try:
                ignore_update_version(self._config, u.latest_version)
            except Exception:
                self._config.ignored_update_version = u.latest_version
            if callable(self._on_ignored):
                self._on_ignored(u.latest_version)
            self.destroy()

        ctk.CTkButton(
            btns,
            text="Mettre à jour",
            font=(UI_FONT, 13, "bold"),
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=_do_update,
        ).pack(side="left")

        ctk.CTkButton(
            btns,
            text="Ignorer cette version",
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=_do_ignore,
        ).pack(side="left", padx=(8, 0))

        ctk.CTkButton(
            btns,
            text="Plus tard",
            width=90,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.destroy,
        ).pack(side="right")


class MeteredDownloadConfirmModal(ctk.CTkToplevel):
    """Alerte explicite avant tout téléchargement sur connexion 4G / limitée (Q3.8)."""

    def __init__(
        self,
        master: tk.Misc,
        item_label: str,
        size_label: str,
        *,
        network_reason: str = "connexion limitée ou forfait mobile (4G/5G)",
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
        on_confirm: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self._on_confirm = on_confirm
        self.confirmed = False

        self.title("Tuxthographe — Connexion limitée détectée")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(440, 240)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 470, 260)
        bring_toplevel_to_front(self, master, modal=True)
        self.bind("<Escape>", lambda _e: self.destroy())

        p = self._palette
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            outer,
            text="!  Connexion limitée détectée",
            font=(UI_FONT, 16, "bold"),
            text_color=p.warning_text,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 6))

        ctk.CTkLabel(
            outer,
            text=(
                f"Ton réseau semble être une {network_reason}.\n"
                f"Télécharger « {item_label} » ({size_label}) utilisera ton forfait de données."
            ),
            font=(UI_FONT, 13),
            text_color=p.text_primary,
            wraplength=400,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 16))

        btns = ctk.CTkFrame(outer, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(0, 16), side="bottom")

        def _confirm() -> None:
            self.confirmed = True
            cb = self._on_confirm
            self.destroy()
            if cb:
                cb()

        ctk.CTkButton(
            btns,
            text="Télécharger quand même",
            fg_color=p.accent,
            hover_color=p.accent_hover,
            text_color=p.text_on_accent,
            command=_confirm,
        ).pack(side="left")
        ctk.CTkButton(
            btns,
            text="Annuler",
            width=90,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.destroy,
        ).pack(side="right")
        install_focus_rings(self, p)


class CreditsModal(ctk.CTkToplevel):
    """Fenêtre « À propos & Crédits » affichant CREDITS.md complet."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        palette: Optional[ThemePalette] = None,
        ico_path: Optional[Path] = None,
    ) -> None:
        super().__init__(master)
        self._palette = palette or DARK_PALETTE
        self.title(f"Tuxthographe {__version__} — À propos & Crédits")
        self.configure(fg_color=self._palette.window_bg)
        self.minsize(520, 420)
        _apply_window_icon(self, ico_path)
        _center_modal(self, master, 640, 560)
        bring_toplevel_to_front(self, master)
        self.bind("<Escape>", lambda _e: self.destroy())

        p = self._palette
        outer = ctk.CTkFrame(
            self,
            fg_color=p.surface,
            corner_radius=4,
            border_width=p.border_width,
            border_color=p.border,
        )
        outer.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            outer,
            text=f"À propos de Tuxthographe v{__version__}",
            font=(UI_FONT, 16, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 8))

        content = self._load_credits_text()
        box = ctk.CTkTextbox(
            outer,
            font=(UI_FONT, 12),
            fg_color=p.input_bg,
            text_color=p.text_primary,
            border_width=p.border_width,
            border_color=p.border,
            wrap="word",
        )
        box.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        box.insert("1.0", content)
        box.configure(state="disabled")

        btns = ctk.CTkFrame(outer, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(0, 16))
        ctk.CTkButton(
            btns,
            text="Fermer",
            width=100,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self.destroy,
        ).pack(side="right")
        install_focus_rings(self, p)

    @staticmethod
    def _load_credits_text() -> str:
        candidates = [
            resolve_resource_path("CREDITS.md"),
            Path(__file__).resolve().parents[2] / "CREDITS.md",
        ]
        for path in candidates:
            try:
                if path.exists() and path.is_file():
                    return path.read_text(encoding="utf-8")
            except OSError:
                continue
        return (
            f"Tuxthographe v{__version__}\n\n"
            "Assistant de correction et de reformulation libre et accessible.\n"
            "(Fichier CREDITS.md introuvable.)"
        )
