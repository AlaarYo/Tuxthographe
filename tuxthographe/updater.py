"""Détection d'installation, vérification de version locale et lancement de mise à jour (Windows 11 / Linux NixOS)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from tuxthographe import __version__
from tuxthographe.config import APP_NAME, get_config_path

_VERSION_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")


def get_install_metadata_path() -> Path:
    """Retourne le chemin du fichier de métadonnées d'installation (`source.json` / `install_source.json`)."""
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        base = Path(local_app) if local_app else (Path.home() / "AppData" / "Local")
        return base / APP_NAME / "source.json"
    return get_config_path().parent / "install_source.json"


def load_install_metadata(path: Optional[Path] = None) -> dict[str, Any]:
    """Charge les métadonnées d'installation si elles existent."""
    meta_path = path or get_install_metadata_path()
    if not meta_path.exists():
        return {}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def read_version_from_dir(source_dir: Path) -> Optional[str]:
    """Extrait `__version__` depuis `<source_dir>/tuxthographe/__init__.py` sans importer le module."""
    init_file = source_dir / "tuxthographe" / "__init__.py"
    if not init_file.exists():
        return None
    try:
        content = init_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = _VERSION_RE.search(content)
    return match.group(1).strip() if match else None


def get_install_status(metadata_path: Optional[Path] = None) -> dict[str, Any]:
    """Retourne l'état courant de l'installation et si une mise à jour locale est disponible."""
    meta = load_install_metadata(metadata_path)
    current_root = Path(__file__).resolve().parent.parent
    install_dir_raw = str(meta.get("install_dir") or "").strip()
    source_dir_raw = str(meta.get("source_dir") or "").strip()

    is_installed = False
    if install_dir_raw:
        try:
            install_root = Path(install_dir_raw).resolve()
            is_installed = current_root == install_root or install_root in current_root.parents
        except OSError:
            is_installed = False

    source_version: Optional[str] = None
    if source_dir_raw:
        src_path = Path(source_dir_raw)
        if src_path.exists() and src_path.is_dir():
            source_version = read_version_from_dir(src_path)

    update_available = bool(source_version and source_version != __version__)
    return {
        "is_installed": is_installed,
        "current_version": __version__,
        "install_dir": install_dir_raw,
        "source_dir": source_dir_raw,
        "source_version": source_version or "",
        "installed_at": str(meta.get("installed_at") or ""),
        "mode": str(meta.get("mode") or ""),
        "update_available": update_available,
    }


def _find_linux_terminal() -> Optional[list[str]]:
    for term, flag in (
        ("kitty", "-e"),
        ("alacritty", "-e"),
        ("wezterm", "start"),
        ("foot", "-e"),
        ("konsole", "-e"),
        ("gnome-terminal", "--"),
        ("xfce4-terminal", "-x"),
        ("xterm", "-e"),
    ):
        if shutil.which(term):
            return [term, flag]
    return None


def launch_updater(source_dir: Optional[Path] = None) -> tuple[bool, str]:
    """Lance le script de mise à jour adapté à la plateforme courante.

    - Windows 11 : ouvre une console PowerShell lançant `install_windows.ps1 -Mode Update`.
    - Linux / NixOS : exécute `~/.local/bin/tuxthographe-update` (ou `install_nixos.sh --update`).
    """
    status = get_install_status()
    project_root = Path(__file__).resolve().parent.parent

    if sys.platform == "win32":
        candidates: list[Path] = []
        if status.get("install_dir"):
            candidates.append(Path(str(status["install_dir"])) / "install_windows.ps1")
        candidates.append(project_root / "installers" / "windows" / "install_windows.ps1")
        script_path = next((p for p in candidates if p.exists()), None)
        if script_path is None:
            return (False, "Script install_windows.ps1 introuvable.")

        mode = "Update" if status.get("is_installed") or (
            status.get("install_dir") and Path(str(status["install_dir"])).exists()
        ) else "Install"
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-Mode",
            mode,
        ]
        if source_dir is not None:
            cmd += ["-SourceDir", str(source_dir)]
        elif mode == "Install":
            cmd += ["-SourceDir", str(project_root)]

        try:
            creation_flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen(cmd, creationflags=creation_flags)
            verb = "Mise à jour" if mode == "Update" else "Installation"
            return (True, f"{verb} lancée dans une fenêtre PowerShell…")
        except Exception as exc:
            return (False, f"Impossible de lancer le script PowerShell : {exc}")

    if sys.platform.startswith("linux"):
        update_bin = Path.home() / ".local" / "bin" / "tuxthographe-update"
        fallback_script = project_root / "installers" / "nixos" / "install_nixos.sh"
        if update_bin.exists() and os.access(update_bin, os.X_OK):
            cmd = [str(update_bin)]
        elif fallback_script.exists():
            cmd = ["bash", str(fallback_script), "--update"]
        else:
            return (False, "Script de mise à jour NixOS introuvable.")

        if source_dir is not None:
            cmd.append(str(source_dir))

        term = _find_linux_terminal()
        try:
            if term is not None:
                shell_cmd = " ".join(f'"{c}"' for c in cmd)
                if term[0] in ("gnome-terminal", "wezterm"):
                    subprocess.Popen([*term, *cmd])
                else:
                    subprocess.Popen([*term, "bash", "-c", f"{shell_cmd}; echo; read -rp 'Appuie sur Entrée pour fermer...' _"])
                return (True, "Mise à jour NixOS lancée dans un terminal…")
            log_path = get_config_path().parent / "update.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("ab") as lf:
                subprocess.Popen(cmd, stdout=lf, stderr=lf, start_new_session=True)
            return (True, f"Mise à jour lancée en arrière-plan (log : {log_path}).")
        except Exception as exc:
            return (False, f"Impossible de lancer la mise à jour NixOS : {exc}")

    return (False, "Mise à jour automatique non supportée sur cet OS.")
