"""Panneau IA Locale & Hors-ligne (Grammalecte sans IA + SLM GGUF 1-clic)."""

from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Optional

import customtkinter as ctk

from tuxthographe.core.hardware_probe import build_hardware_summary_fr, probe_hardware
from tuxthographe.core.local_runtime import get_manifest_models, load_models_manifest
from tuxthographe.core.model_downloader import (
    DownloadHandle,
    DownloadProgress,
    MeteredConnectionBlockedError,
    format_bytes_fr,
    get_storage_usage,
)
from tuxthographe.theme import ThemePalette
from tuxthographe.ui.helpers import UI_FONT, checkbox_colors, option_menu_colors
from tuxthographe.ui.modals import MeteredDownloadConfirmModal


class LocalAIPanel(ctk.CTkFrame):
    """Gestion complète du hors-ligne : Grammalecte (sans IA) et modèles IA locaux."""

    def __init__(self, master: tk.Misc, app: Any, palette: ThemePalette) -> None:
        super().__init__(
            master,
            fg_color=palette.surface,
            corner_radius=4,
            border_width=palette.border_width,
            border_color=palette.border,
        )
        self.app = app
        self._palette = palette
        self._build()
        if hasattr(self.app, "subscribe_local_download"):
            self.app.subscribe_local_download(self._on_download_state)
        self.bind("<Destroy>", self._on_destroy, add="+")
        if hasattr(self.app, "get_local_download_state"):
            self._on_download_state(self.app.get_local_download_state())

    def _build(self) -> None:
        p = self._palette
        cfg = self.app.config

        ctk.CTkLabel(
            self,
            text="Correction hors-ligne (sans internet)",
            font=(UI_FONT, 15, "bold"),
            text_color=p.text_primary,
            anchor="w",
        ).pack(fill="x", padx=18, pady=(16, 4))

        hw = probe_hardware(models_dir=cfg.get_models_dir())
        self._hw = hw
        ctk.CTkLabel(
            self,
            text=build_hardware_summary_fr(hw),
            font=(UI_FONT, 12),
            text_color=p.text_secondary,
            wraplength=680,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=18, pady=(0, 10))

        # Stockage + espace libre
        storage_box = ctk.CTkFrame(self, fg_color=p.surface_alt, corner_radius=4)
        storage_box.pack(fill="x", padx=18, pady=(0, 12))
        s_row = ctk.CTkFrame(storage_box, fg_color="transparent")
        s_row.pack(fill="x", padx=12, pady=10)

        usage = get_storage_usage(cfg.get_models_dir())
        self._storage_lbl = ctk.CTkLabel(
            s_row,
            text=f"Dossier : {cfg.get_models_dir()}  ·  Utilisé : {format_bytes_fr(usage['total_bytes'])}  ·  Libre : {format_bytes_fr(usage['free_bytes'])}",
            font=(UI_FONT, 11),
            text_color=p.text_secondary,
            wraplength=460,
            justify="left",
            anchor="w",
        )
        self._storage_lbl.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            s_row,
            text="Supprimer",
            width=86,
            height=28,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._delete_models,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            s_row,
            text="Déplacer",
            width=86,
            height=28,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._move_storage,
        ).pack(side="right")

        # Barre de progression intégrée (masquée hors téléchargement)
        self._dl_frame = ctk.CTkFrame(self, fg_color=p.accent_subtle, corner_radius=4)
        self._dl_label = ctk.CTkLabel(
            self._dl_frame,
            text="",
            font=(UI_FONT, 12, "bold"),
            text_color=p.accent_text,
            anchor="w",
        )
        self._dl_label.pack(fill="x", padx=12, pady=(8, 4))
        self._dl_bar = ctk.CTkProgressBar(self._dl_frame, progress_color=p.accent)
        self._dl_bar.pack(fill="x", padx=12, pady=(0, 8))
        self._dl_bar.set(0.0)
        dl_btns = ctk.CTkFrame(self._dl_frame, fg_color="transparent")
        dl_btns.pack(fill="x", padx=12, pady=(0, 8))
        self._dl_pause_btn = ctk.CTkButton(
            dl_btns,
            text="Pause",
            width=90,
            height=28,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._toggle_pause_download,
        )
        self._dl_pause_btn.pack(side="left")
        ctk.CTkButton(
            dl_btns,
            text="Annuler",
            width=90,
            height=28,
            fg_color=p.btn_secondary_bg,
            hover_color=p.btn_secondary_hover,
            text_color=p.btn_secondary_text,
            command=self._cancel_download,
        ).pack(side="left", padx=(8, 0))

        # Cartes paliers hors-ligne
        self._models_container = ctk.CTkFrame(self, fg_color="transparent")
        self._models_container.pack(fill="x", padx=18, pady=(0, 12))
        self._populate_models(hw.recommended_tier)

        # Réglages batterie (Mode Avancé uniquement)
        if cfg.advanced_mode:
            adv = ctk.CTkFrame(self, fg_color=p.surface_alt, corner_radius=4)
            adv.pack(fill="x", padx=18, pady=(0, 16))
            ctk.CTkLabel(
                adv,
                text="Options avancées hors-ligne & batterie",
                font=(UI_FONT, 12, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 6))

            bat_var = tk.BooleanVar(value=bool(cfg.battery_saver_enabled))
            ctk.CTkCheckBox(
                adv,
                text="Activer l'économie d'énergie automatique sur batterie",
                variable=bat_var,
                command=lambda: self.app.update_config_field("battery_saver_enabled", bat_var.get()),
                **checkbox_colors(p),
            ).pack(anchor="w", padx=12, pady=3)

            os_only_var = tk.BooleanVar(value=bool(cfg.battery_saver_os_only))
            ctk.CTkCheckBox(
                adv,
                text="Déclencher uniquement quand le mode économie de Windows/Linux est actif",
                variable=os_only_var,
                command=lambda: self.app.update_config_field("battery_saver_os_only", os_only_var.get()),
                **checkbox_colors(p),
            ).pack(anchor="w", padx=12, pady=3)

            row_bat = ctk.CTkFrame(adv, fg_color="transparent")
            row_bat.pack(fill="x", padx=12, pady=(4, 10))
            ctk.CTkLabel(row_bat, text="Bascule économie :", font=(UI_FONT, 12), text_color=p.text_secondary).pack(side="left")
            fb_menu = ctk.CTkOptionMenu(
                row_bat,
                values=["Cloud (avec avertissement)", "Grammalecte (hors-ligne)"],
                width=220,
                **option_menu_colors(p),
                command=lambda lbl: self.app.update_config_field(
                    "battery_saver_fallback",
                    "cloud" if lbl.startswith("Cloud") else "grammalecte",
                ),
            )
            fb_menu.set("Cloud (avec avertissement)" if cfg.battery_saver_fallback == "cloud" else "Grammalecte (hors-ligne)")
            fb_menu.pack(side="left", padx=(8, 0))

    def _populate_models(self, recommended_tier: str) -> None:
        for child in self._models_container.winfo_children():
            child.destroy()
        p = self._palette
        cfg = self.app.config
        local_ai = getattr(self.app.controller, "local_ai", None)
        installed_ids = {m["id"] for m in (local_ai.get_installed_models() if local_ai is not None else [])}

        manifest = load_models_manifest()
        all_models = get_manifest_models(manifest=manifest)
        hw = getattr(self, "_hw", None)
        # Q3.3 / Q7.2 : en Mode Simple, 1 seul modèle recommandé par palier ;
        # sur PC limité (4 Go RAM ou sans AVX2), n'afficher que la correction classique (sans IA).
        if not cfg.advanced_mode:
            simple_models = [m for m in all_models if not m.get("advanced_only", False)]
            if recommended_tier == "classique":
                visible = [
                    m for m in simple_models if m.get("tier") == "classique" or m.get("engine_kind") == "classic_no_ai"
                ]
                ctk.CTkLabel(
                    self._models_container,
                    text=(
                        "Ton ordinateur dispose de peu de mémoire vive : la correction classique (sans IA) "
                        "est affichée pour rester fluide. Les modèles IA locaux restent accessibles dans les options avancées."
                    ),
                    font=(UI_FONT, 11),
                    text_color=p.text_muted,
                    wraplength=640,
                    justify="left",
                    anchor="w",
                ).pack(fill="x", pady=(0, 6))
            elif hw is not None and getattr(hw, "ram_total_mb", 0) > 0:
                ram_gb = hw.ram_total_mb / 1024.0
                visible = [
                    m
                    for m in simple_models
                    if m.get("engine_kind") == "classic_no_ai"
                    or m.get("tier") == recommended_tier
                    or float(m.get("min_ram_gb", 0) or 0) <= ram_gb + 0.5
                ]
            else:
                visible = simple_models
        else:
            visible = all_models

        for entry in visible:
            mid = str(entry.get("id", ""))
            tier = str(entry.get("tier", ""))
            is_classic = entry.get("engine_kind") == "classic_no_ai"
            name = str(entry.get("name") or entry.get("label") or mid)
            size_b = int(entry.get("size_bytes", 0) or 0)
            size_lbl = format_bytes_fr(size_b) if size_b else ""
            installed = mid in installed_ids
            is_reco = tier == recommended_tier and not entry.get("advanced_only", False)

            card = ctk.CTkFrame(
                self._models_container,
                fg_color=p.surface_alt,
                corner_radius=4,
                border_width=p.border_width,
                border_color=p.accent_text if is_reco else p.border,
            )
            card.pack(fill="x", pady=4)

            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=12, pady=10)

            title_text = name
            if is_classic and "sans ia" not in name.lower():
                title_text = f"{name} — Sans IA (orthographe/grammaire uniquement)"
            elif is_reco:
                title_text = f"{name}  ★ Recommandé pour ce PC"

            ctk.CTkLabel(
                info,
                text=title_text,
                font=(UI_FONT, 13, "bold"),
                text_color=p.text_primary,
                anchor="w",
            ).pack(fill="x")

            sub = str(entry.get("description") or "")
            if is_classic and not sub:
                sub = "Très léger et instantané. Ne fait pas de reformulation."
            meta = f"{size_lbl} · {sub}".strip(" ·")
            ctk.CTkLabel(
                info,
                text=meta,
                font=(UI_FONT, 11),
                text_color=p.text_secondary,
                wraplength=460,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(2, 0))

            right = ctk.CTkFrame(card, fg_color="transparent")
            right.pack(side="right", padx=12, pady=10)
            if installed:
                ctk.CTkLabel(
                    right,
                    text="✓ Installé",
                    font=(UI_FONT, 12, "bold"),
                    text_color=p.success_text,
                ).pack()
            else:
                ctk.CTkButton(
                    right,
                    text=f"Installer ({size_lbl})" if size_lbl else "Installer",
                    width=136,
                    height=32,
                    fg_color=p.accent if (is_reco or is_classic) else p.btn_secondary_bg,
                    hover_color=p.accent_hover if (is_reco or is_classic) else p.btn_secondary_hover,
                    text_color=p.text_on_accent if (is_reco or is_classic) else p.btn_secondary_text,
                    command=lambda m_id=mid, lbl=name, sz=size_lbl: self.start_install(m_id, lbl, sz),
                ).pack()

    def _on_destroy(self, event: object = None) -> None:
        if getattr(event, "widget", None) is self and hasattr(self.app, "unsubscribe_local_download"):
            self.app.unsubscribe_local_download(self._on_download_state)

    def refresh_models_view(self) -> None:
        try:
            if not self.winfo_exists():
                return
            self._refresh_storage_label()
            hw = probe_hardware(models_dir=self.app.config.get_models_dir())
            self._hw = hw
            self._populate_models(hw.recommended_tier)
        except Exception:
            pass

    def _on_download_state(self, state: dict[str, Any]) -> None:
        try:
            if not self.winfo_exists():
                return
            if state.get("active"):
                self._dl_frame.pack(fill="x", padx=18, pady=(0, 12))
                pct = max(0.0, min(1.0, float(state.get("percent", 0.0)) / 100.0))
                self._dl_bar.set(pct)
                self._dl_label.configure(text=str(state.get("status_text") or "Téléchargement…"))
                self._dl_pause_btn.configure(text="Reprendre" if state.get("paused") else "Pause")
            else:
                self._dl_frame.pack_forget()
        except Exception:
            pass

    def start_install(self, model_id: str, label: str, size_label: str, *, allow_metered: bool = False) -> None:
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if hasattr(self.app, "start_local_model_download"):
            self.app.start_local_model_download(
                model_id,
                label,
                size_label,
                allow_metered=allow_metered,
                dialog_parent=self.app.root,
            )

    def _toggle_pause_download(self) -> None:
        if hasattr(self.app, "pause_or_resume_local_download"):
            self.app.pause_or_resume_local_download()

    def _cancel_download(self) -> None:
        if hasattr(self.app, "cancel_local_download"):
            self.app.cancel_local_download()
        try:
            self._dl_frame.pack_forget()
        except Exception:
            pass

    def _move_storage(self) -> None:
        dl_st = self.app.get_local_download_state() if hasattr(self.app, "get_local_download_state") else {}
        if dl_st.get("active"):
            self.app.notify("Patiente la fin du téléchargement avant de déplacer le dossier.", "warning")
            return
        new_dir = filedialog.askdirectory(title="Choisir le nouveau dossier de stockage des modèles")
        if not new_dir:
            return
        local_ai = getattr(self.app.controller, "local_ai", None)
        if local_ai is None:
            return
        target = Path(new_dir)
        self.app.notify("Déplacement des modèles en cours…", "working")

        def _post(fn: Any) -> None:
            if hasattr(self.app, "post_ui"):
                self.app.post_ui(fn)
            elif hasattr(self.app, "ui_queue"):
                self.app.ui_queue.put(("run_ui", fn))

        def _worker() -> None:
            try:
                local_ai.move_storage(target)

                def _done() -> None:
                    self.app.update_config_field("local_models_dir", str(target))
                    try:
                        if self.winfo_exists():
                            self._refresh_storage_label()
                    except Exception:
                        pass
                    self.app.notify("Dossier de stockage déplacé.", "success")

                _post(_done)
            except Exception as exc:
                msg = str(exc)[:90]
                _post(lambda m=msg: self.app.notify(f"Déplacement impossible : {m}", "warning"))

        threading.Thread(target=_worker, daemon=True).start()

    def _delete_models(self) -> None:
        dl_st = self.app.get_local_download_state() if hasattr(self.app, "get_local_download_state") else {}
        if dl_st.get("active"):
            self.app.notify("Annule d'abord le téléchargement en cours avant de supprimer.", "warning")
            return
        if not messagebox.askyesno(
            "Supprimer les modèles hors-ligne",
            "Supprimer tous les modèles hors-ligne téléchargés sur cet ordinateur ?",
        ):
            return
        local_ai = getattr(self.app.controller, "local_ai", None)
        if local_ai is None:
            return

        def _post(fn: Any) -> None:
            if hasattr(self.app, "post_ui"):
                self.app.post_ui(fn)
            elif hasattr(self.app, "ui_queue"):
                self.app.ui_queue.put(("run_ui", fn))

        def _worker() -> None:
            try:
                freed = local_ai.delete_storage()

                def _done() -> None:
                    try:
                        if self.winfo_exists():
                            self._refresh_storage_label()
                            hw = probe_hardware(models_dir=self.app.config.get_models_dir())
                            self._hw = hw
                            self._populate_models(hw.recommended_tier)
                    except Exception:
                        pass
                    self.app.refresh_all_status()
                    self.app.notify(f"Espace libéré : {format_bytes_fr(freed)}", "info")

                _post(_done)
            except Exception as exc:
                msg = str(exc)[:90]
                _post(lambda m=msg: self.app.notify(f"Suppression impossible : {m}", "warning"))

        threading.Thread(target=_worker, daemon=True).start()

    def _refresh_storage_label(self) -> None:
        cfg = self.app.config
        usage = get_storage_usage(cfg.get_models_dir())
        self._storage_lbl.configure(
            text=f"Dossier : {cfg.get_models_dir()}  ·  Utilisé : {format_bytes_fr(usage['total_bytes'])}  ·  Libre : {format_bytes_fr(usage['free_bytes'])}"
        )
