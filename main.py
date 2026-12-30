"""Point d'entrée principal de Tuxthographe v0.5.0 (Windows 11 / Linux NixOS)."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import queue
import sys
import tkinter as tk
from tkinter import messagebox

from tuxthographe import __version__, platform_ops
from tuxthographe.config import get_config_path, load_config, save_config
from tuxthographe.controller import TuxthographeController
from tuxthographe.core.crash_guard import CrashGuard, record_breadcrumb
from tuxthographe.telemetry import TelemetryManager
from tuxthographe.ui import TuxthographeApp


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AlaarYo.Tuxthographe.Desktop")
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _notify_already_running() -> None:
    try:
        tmp_root = tk.Tk()
        tmp_root.withdraw()
        messagebox.showinfo(
            "Tuxthographe",
            "Tuxthographe est déjà en cours d'exécution dans la barre des tâches (zone de notification).",
        )
        tmp_root.destroy()
    except Exception:
        print("Tuxthographe est déjà en cours d'exécution.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Tuxthographe — Assistant de correction et reformulation IA")
    parser.add_argument(
        "--version",
        action="version",
        version=f"Tuxthographe {__version__}",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Démarrer réduit dans la zone de notification.",
    )
    parser.add_argument(
        "--provider",
        choices=("gemini", "claude", "openai_compatible"),
        default=None,
        help="Sélectionne/force le fournisseur LLM actif.",
    )
    parser.add_argument(
        "--trigger",
        choices=("fast", "reformulate"),
        default=None,
        help="Envoie un déclenchement IPC (utile pour les raccourcis Wayland sur Linux/NixOS).",
    )
    parser.add_argument(
        "--feedback",
        action="store_true",
        help="Ouvre la fenêtre de retour de test (IPC si déjà lancé).",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Affiche la fenêtre principale (IPC si déjà lancé).",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Affiche un diagnostic JSON sanitisé de l'environnement et quitte.",
    )
    args = parser.parse_args()

    cfg_path = get_config_path()
    first_run = not cfg_path.exists()
    config = load_config(cfg_path)

    # Sous Linux au premier lancement, bascule sur Claude si pas de GEMINI_API_KEY
    if first_run and args.provider is None and sys.platform.startswith("linux"):
        if os.environ.get("ANTHROPIC_API_KEY", "").strip() or not os.environ.get("GEMINI_API_KEY", "").strip():
            config.apply_provider_defaults("claude", force_models=True)
            save_config(config, cfg_path)

    if args.provider:
        config.apply_provider_defaults(args.provider, force_models=False)
        save_config(config, cfg_path)

    if args.diagnose:
        ops = platform_ops.get_platform_ops()
        tm = TelemetryManager(persist=False, extra_secrets_provider=lambda: [
            k
            for p in ("gemini", "claude", "openai_compatible")
            for k in config.get_effective_api_keys(p)
        ])
        snap = tm.collect_environment_snapshot(config=config, ops_module=ops)
        payload_txt = json.dumps(snap, ensure_ascii=False, indent=2) + "\n"
        if sys.stdout is not None:
            try:
                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
                sys.stdout.write(payload_txt)
                sys.stdout.flush()
            except Exception:
                buf = getattr(sys.stdout, "buffer", None)
                if buf is not None:
                    buf.write(payload_txt.encode("utf-8", errors="replace"))
                    buf.flush()
                else:
                    print(json.dumps(snap, ensure_ascii=True, indent=2), flush=True)
        return 0

    # Si une commande IPC est passée et qu'une instance Linux tourne déjà, on lui transmet et on quitte.
    ipc_cmd = ""
    if args.trigger:
        ipc_cmd = f"trigger:{args.trigger}"
    elif args.feedback:
        ipc_cmd = "feedback"
    elif args.open:
        ipc_cmd = "open"

    if ipc_cmd and sys.platform.startswith("linux"):
        from tuxthographe.linux_ops import send_ipc_command

        if send_ipc_command(ipc_cmd):
            return 0

    _enable_dpi_awareness()

    mutex = platform_ops.SingleInstanceMutex()
    if not mutex.acquire():
        if sys.platform.startswith("linux") and ipc_cmd:
            from tuxthographe.linux_ops import send_ipc_command

            send_ipc_command(ipc_cmd)
            return 0
        _notify_already_running()
        return 0

    crash_guard: CrashGuard | None = None
    try:
        ui_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        controller = TuxthographeController(config=config, ui_queue=ui_queue)
        crash_guard = CrashGuard(
            config_provider=lambda: config,
            extra_secrets_provider=lambda: [
                k
                for p in ("gemini", "claude", "openai_compatible")
                for k in config.get_effective_api_keys(p)
            ],
            ops_module=platform_ops.get_platform_ops(),
        )
        crash_guard.install()
        record_breadcrumb("app_start", f"version={__version__}")

        if hasattr(mutex, "start_server"):
            mutex.start_server(controller.trigger_external_action)

        app = TuxthographeApp(
            config=config,
            controller=controller,
            ui_queue=ui_queue,
            start_minimized=args.minimized and not args.feedback,
            enable_tray=True,
            crash_guard=crash_guard,
        )

        if args.feedback:
            app.root.after(150, lambda: app.open_feedback_dialog(source="cli"))
        elif args.trigger:
            app.root.after(200, lambda: controller.trigger_external_action(ipc_cmd))

        app.run()
        return 0
    finally:
        if crash_guard is not None:
            crash_guard.uninstall()
        mutex.release()


if __name__ == "__main__":
    raise SystemExit(main())
