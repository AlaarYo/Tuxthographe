"""Couche Linux / NixOS v0.3-test : X11 + Wayland (Hyprland/Sway/Niri/i3/KDE/GNOME), IPC et presse-papier sûr."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import select
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from tuxthographe.context import is_browser_exe
from tuxthographe.logging_setup import get_logger

log = get_logger("linux")

IS_LINUX = sys.platform.startswith("linux")
IS_WINDOWS = False
IS_PLATFORM_MODULE = True

# Compatibilité constantes utilisées par controller / ui / tests
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_RETURN = 0x0D
VK_RIGHT = 0x27

_STANDALONE_KEYS = frozenset({"PAUSE", *(f"F{i}" for i in range(1, 25))})

_KEY_ALIASES: dict[str, str] = {
    "SPACE": "Space",
    "ESPACE": "Space",
    "TAB": "Tab",
    "ENTER": "Enter",
    "RETURN": "Enter",
    "ENTREE": "Enter",
    "BACKSPACE": "Backspace",
    "ESC": "Esc",
    "ESCAPE": "Esc",
    "INSERT": "Insert",
    "DELETE": "Delete",
    "DEL": "Delete",
    "SUPPR": "Delete",
    "HOME": "Home",
    "END": "End",
    "PAGEUP": "PageUp",
    "PGUP": "PageUp",
    "PAGEDOWN": "PageDown",
    "PGDN": "PageDown",
    "LEFT": "Left",
    "RIGHT": "Right",
    "UP": "Up",
    "DOWN": "Down",
    "PAUSE": "Pause",
}

_X11_KEYSYM_NAMES: dict[str, str] = {
    "Space": "space",
    "Tab": "Tab",
    "Enter": "Return",
    "Backspace": "BackSpace",
    "Esc": "Escape",
    "Insert": "Insert",
    "Delete": "Delete",
    "Home": "Home",
    "End": "End",
    "PageUp": "Prior",
    "PageDown": "Next",
    "Left": "Left",
    "Right": "Right",
    "Up": "Up",
    "Down": "Down",
    "Pause": "Pause",
}

_TERMINAL_AND_IDE_APPS = frozenset(
    {
        "alacritty",
        "kitty",
        "wezterm",
        "wezterm-gui",
        "foot",
        "ghostty",
        "konsole",
        "gnome-terminal",
        "gnome-terminal-server",
        "xterm",
        "urxvt",
        "rxvt",
        "tilix",
        "terminator",
        "st",
        "warp",
        "code",
        "code-oss",
        "codium",
        "vscodium",
        "cursor",
        "zed",
        "zed-editor",
        "nvim",
        "neovim",
        "vim",
        "emacs",
        "idea",
        "pycharm",
        "webstorm",
        "clion",
        "sublime_text",
    }
)

_KNOWN_EDITABLE_HINTS = (
    "discord",
    "vesktop",
    "webcord",
    "armcord",
    "slack",
    "teams",
    "whatsapp",
    "telegram",
    "signal",
    "element",
    "thunderbird",
    "geary",
    "evolution",
    "obsidian",
    "notion",
    "libreoffice",
    "soffice",
    "gedit",
    "kate",
    "gnome-text-editor",
    "mousepad",
    "abiword",
)

_last_io_lock = threading.Lock()
_last_io_diag: dict[str, str] = {
    "clipboard_backend": "none",
    "key_backend": "none",
    "last_error": "",
}


def _set_io_diag(clipboard_backend: Optional[str] = None, key_backend: Optional[str] = None, last_error: str = "") -> None:
    with _last_io_lock:
        if clipboard_backend is not None:
            _last_io_diag["clipboard_backend"] = clipboard_backend
        if key_backend is not None:
            _last_io_diag["key_backend"] = key_backend
        _last_io_diag["last_error"] = last_error


def get_last_io_diagnostics() -> dict[str, str]:
    with _last_io_lock:
        return dict(_last_io_diag)


# ─── Détection environnement Linux / NixOS ───────────────────────────────────

def _read_os_release() -> dict[str, str]:
    info: dict[str, str] = {}
    for candidate in ("/etc/os-release", "/usr/lib/os-release"):
        path = Path(candidate)
        if not path.exists():
            continue
        try:
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    info[k.strip()] = v.strip().strip('"')
            break
        except Exception:
            pass
    return info


def detect_linux_environment(env: Optional[dict[str, str]] = None) -> dict[str, object]:
    """Détecte session (Wayland/X11), compositeur, NixOS et outils CLI disponibles."""
    environ = env if env is not None else os.environ
    xdg_session = str(environ.get("XDG_SESSION_TYPE", "")).strip().lower()
    has_wayland = bool(environ.get("WAYLAND_DISPLAY"))
    has_x11 = bool(environ.get("DISPLAY"))
    if xdg_session not in ("wayland", "x11"):
        if has_wayland:
            xdg_session = "wayland"
        elif has_x11:
            xdg_session = "x11"
        else:
            xdg_session = "headless"

    desktop = str(environ.get("XDG_CURRENT_DESKTOP", "")).strip().lower()
    if environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        compositor = "hyprland"
    elif environ.get("SWAYSOCK"):
        compositor = "sway"
    elif environ.get("NIRI_SOCKET"):
        compositor = "niri"
    elif environ.get("I3SOCK"):
        compositor = "i3"
    elif "kde" in desktop or "plasma" in desktop:
        compositor = "kde"
    elif "gnome" in desktop:
        compositor = "gnome"
    elif xdg_session == "x11":
        compositor = "x11"
    elif xdg_session == "wayland":
        compositor = "wayland_generic"
    else:
        compositor = "unknown"

    tools_list = (
        "wl-copy",
        "wl-paste",
        "wtype",
        "dotool",
        "ydotool",
        "xdotool",
        "xclip",
        "xsel",
        "xprop",
        "hyprctl",
        "swaymsg",
        "niri",
        "i3-msg",
        "kdotool",
    )
    tools = {name: shutil.which(name) is not None for name in tools_list}
    os_rel = _read_os_release()
    pretty_name = os_rel.get("PRETTY_NAME") or platform.platform()

    return {
        "os": "linux",
        "distro_id": os_rel.get("ID", ""),
        "pretty_name": pretty_name,
        "is_nixos": os_rel.get("ID", "").lower() == "nixos" or "nixos" in pretty_name.lower(),
        "session_type": xdg_session,
        "compositor": compositor,
        "desktop": desktop,
        "tools": tools,
    }


def _preferred_clip_backend(env_info: Optional[dict[str, object]] = None) -> str:
    info = env_info or detect_linux_environment()
    tools = info["tools"]  # type: ignore[index]
    if info["session_type"] == "wayland" and tools.get("wl-copy") and tools.get("wl-paste"):  # type: ignore[attr-defined]
        return "wl-clipboard"
    if tools.get("xclip"):  # type: ignore[attr-defined]
        return "xclip"
    if tools.get("xsel"):  # type: ignore[attr-defined]
        return "xsel"
    if tools.get("wl-copy") and tools.get("wl-paste"):  # type: ignore[attr-defined]
        return "wl-clipboard"
    return "none"


def _preferred_key_backend(env_info: Optional[dict[str, object]] = None) -> str:
    info = env_info or detect_linux_environment()
    tools = info["tools"]  # type: ignore[index]
    if info["session_type"] == "wayland":
        if tools.get("wtype"):  # type: ignore[attr-defined]
            return "wtype"
        if tools.get("dotool"):  # type: ignore[attr-defined]
            return "dotool"
        if tools.get("ydotool"):  # type: ignore[attr-defined]
            return "ydotool"
        if tools.get("xdotool"):  # type: ignore[attr-defined]
            return "xdotool"
        return "none"
    if tools.get("xdotool"):  # type: ignore[attr-defined]
        return "xdotool"
    if tools.get("ydotool"):  # type: ignore[attr-defined]
        return "ydotool"
    return "none"


def get_platform_diagnostics() -> dict[str, object]:
    """Retourne un diagnostic complet de l'environnement Linux / NixOS."""
    info = detect_linux_environment()
    clip_b = _preferred_clip_backend(info)
    key_b = _preferred_key_backend(info)
    atspi_ok = False
    try:
        import pyatspi  # type: ignore # noqa: F401
        atspi_ok = True
    except Exception:
        pass

    return {
        **info,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "clipboard_backend": clip_b,
        "key_backend": key_b,
        "atspi_available": atspi_ok,
        "dpapi_available": False,
        "last_io": get_last_io_diagnostics(),
    }


# ─── Parsing / Formatage raccourcis ──────────────────────────────────────────

_CANONICAL_VKS: dict[str, int] = {
    "BACKSPACE": 0x08,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "PAUSE": 0x13,
    "ESC": 0x1B,
    "SPACE": 0x20,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
}

_VK_TO_NAME: dict[int, str] = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0D: "Enter",
    0x13: "Pause",
    0x1B: "Esc",
    0x20: "Space",
    0x21: "PageUp",
    0x22: "PageDown",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2D: "Insert",
    0x2E: "Delete",
}


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Valide et convertit une chaîne raccourci (ex: 'Ctrl+Shift+Space', 'F8') en (mods, code)."""
    raw = (hotkey_str or "").strip()
    if not raw:
        raise ValueError("Le raccourci ne peut pas être vide.")

    parts = [p.strip().upper() for p in raw.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Raccourci invalide : {hotkey_str}")

    modifiers = 0
    key_token: Optional[str] = None
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            modifiers |= MOD_CONTROL
        elif part in ("ALT", "MENU"):
            modifiers |= MOD_ALT
        elif part in ("SHIFT", "MAJ"):
            modifiers |= MOD_SHIFT
        elif part in ("WIN", "SUPER", "META"):
            modifiers |= MOD_WIN
        else:
            if key_token is not None:
                raise ValueError(f"Une seule touche principale autorisée dans '{hotkey_str}'.")
            if (
                part in _KEY_ALIASES
                or part in _STANDALONE_KEYS
                or (len(part) == 1 and part.isalnum())
                or part in (";", "=", ",", "-", ".", "/", "`", "[", "\\", "]", "'")
            ):
                key_token = part
            else:
                raise ValueError(f"Touche non reconnue : '{part}' dans '{hotkey_str}'.")

    if key_token is None:
        raise ValueError(f"Aucune touche principale trouvée dans '{hotkey_str}'.")
    if modifiers == 0 and key_token not in _STANDALONE_KEYS:
        raise ValueError("Ajoute un modificateur (Ctrl, Alt, Shift) ou choisis F1–F24 / Pause.")

    canonical = _KEY_ALIASES.get(key_token, key_token).upper()
    if canonical in _CANONICAL_VKS:
        vk = _CANONICAL_VKS[canonical]
    elif len(canonical) == 1:
        vk = ord(canonical)
    elif canonical.startswith("F") and canonical[1:].isdigit():
        vk = 0x6F + int(canonical[1:])
    else:
        vk = sum(ord(c) for c in canonical) + 0x100
    return (modifiers | MOD_NOREPEAT, vk)


def format_hotkey(modifiers: int, vk: int) -> str:
    parts: list[str] = []
    if modifiers & MOD_CONTROL:
        parts.append("Ctrl")
    if modifiers & MOD_ALT:
        parts.append("Alt")
    if modifiers & MOD_SHIFT:
        parts.append("Shift")
    if modifiers & MOD_WIN:
        parts.append("Win")
    if vk in _VK_TO_NAME:
        parts.append(_VK_TO_NAME[vk])
    elif 0x70 <= vk <= 0x87:
        parts.append(f"F{vk - 0x6F}")
    elif 32 <= vk <= 126:
        parts.append(chr(vk))
    else:
        parts.append(f"0x{vk:02X}")
    return "+".join(parts)


def get_live_modifiers() -> list[str]:
    """Non utilisé directement sous Linux (Tkinter gère event.state)."""
    return []


def _split_hotkey_for_compositor(hotkey_str: str) -> tuple[list[str], str]:
    parts = [p.strip() for p in (hotkey_str or "").split("+") if p.strip()]
    mods: list[str] = []
    key = "Space"
    for p in parts:
        up = p.upper()
        if up in ("CTRL", "CONTROL"):
            mods.append("CTRL")
        elif up in ("ALT", "MENU"):
            mods.append("ALT")
        elif up in ("SHIFT", "MAJ"):
            mods.append("SHIFT")
        elif up in ("WIN", "SUPER", "META"):
            mods.append("SUPER")
        else:
            key = _KEY_ALIASES.get(up, p.upper() if len(p) > 1 and p.upper().startswith("F") else p.lower())
    return (mods, key)


def get_wayland_hotkey_snippets(
    fast_hk: str = "Ctrl+Shift+Space",
    ref_hk: str = "Ctrl+Alt+Space",
    fb_hk: str = "Ctrl+Shift+F9",
) -> dict[str, str]:
    """Génère des snippets de raccourcis globaux prêts à copier pour les compositeurs Wayland."""
    def _hypr(hk: str, args: str) -> str:
        mods, key = _split_hotkey_for_compositor(hk)
        m = " ".join(mods) if mods else ""
        return f"bind = {m}, {key}, exec, tuxthographe {args}"

    def _sway(hk: str, args: str) -> str:
        mods, key = _split_hotkey_for_compositor(hk)
        m = "+".join(mod.title() if mod != "SUPER" else "Mod4" for mod in mods)
        combo = f"{m}+{key}" if m else key
        return f"bindsym {combo} exec tuxthographe {args}"

    def _niri(hk: str, args: str) -> str:
        mods, key = _split_hotkey_for_compositor(hk)
        m = "+".join(mod.title() if mod != "SUPER" else "Mod" for mod in mods)
        combo = f"{m}+{key}" if m else key
        parts = ", ".join(f'"{tok}"' for tok in ["tuxthographe", *args.split()])
        return f'    {combo} {{ spawn {parts}; }}'

    return {
        "Hyprland (~/.config/hypr/hyprland.conf)": "\n".join(
            [
                _hypr(fast_hk, "--trigger fast"),
                _hypr(ref_hk, "--trigger reformulate"),
                _hypr(fb_hk, "--feedback"),
            ]
        ),
        "Sway (~/.config/sway/config)": "\n".join(
            [
                _sway(fast_hk, "--trigger fast"),
                _sway(ref_hk, "--trigger reformulate"),
                _sway(fb_hk, "--feedback"),
            ]
        ),
        "Niri (~/.config/niri/config.kdl)": "\n".join(
            [
                "binds {",
                _niri(fast_hk, "--trigger fast"),
                _niri(ref_hk, "--trigger reformulate"),
                _niri(fb_hk, "--feedback"),
                "}",
            ]
        ),
        "GNOME / KDE (Raccourcis personnalisés)": "\n".join(
            [
                f"Correction rapide ({fast_hk})  →  tuxthographe --trigger fast",
                f"Reformulation     ({ref_hk})  →  tuxthographe --trigger reformulate",
                f"Retour test       ({fb_hk})  →  tuxthographe --feedback",
            ]
        ),
    }


# ─── IPC Unix Socket & Instance Unique ───────────────────────────────────────

def get_ipc_socket_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime:
        return Path(runtime) / "tuxthographe.sock"
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return Path(tempfile.gettempdir()) / f"tuxthographe-{uid}" / "ipc.sock"


def send_ipc_command(command: str, socket_path: Optional[Path] = None, timeout_s: float = 1.5) -> bool:
    """Envoie une commande à l'instance Tuxthographe déjà lancée via socket Unix."""
    if not hasattr(socket, "AF_UNIX"):
        return False
    sock_path = socket_path or get_ipc_socket_path()
    if not sock_path.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
            cli.settimeout(timeout_s)
            cli.connect(str(sock_path))
            cli.sendall((command.strip() + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


class SingleInstanceIPC:
    """Assure l'unicité d'instance sous Linux et reçoit les commandes IPC Wayland (--trigger / --feedback)."""

    def __init__(self, socket_path: Optional[Path] = None) -> None:
        self.socket_path = socket_path or get_ipc_socket_path()
        self._server: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._on_command: Optional[Callable[[str], None]] = None
        self.already_running = False

    def acquire(self) -> bool:
        if not IS_LINUX or not hasattr(socket, "AF_UNIX"):
            return True
        if self.socket_path.exists():
            # Vérifie si le socket répond (instance vivante) ou s'il est orphelin (crash précédent)
            if send_ipc_command("ping", self.socket_path, timeout_s=0.4):
                self.already_running = True
                return False
            try:
                self.socket_path.unlink()
            except OSError:
                pass
        srv: Optional[socket.socket] = None
        try:
            parent_dir = self.socket_path.parent
            parent_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            if parent_dir.name.startswith("tuxthographe-"):
                try:
                    os.chmod(parent_dir, 0o700)
                    st = os.lstat(parent_dir)
                    if hasattr(os, "getuid") and st.st_uid != os.getuid():
                        raise OSError(f"Répertoire IPC non possédé par l'utilisateur courant : {parent_dir}")
                    if stat.S_ISLNK(st.st_mode):
                        raise OSError(f"Lien symbolique refusé pour le répertoire IPC : {parent_dir}")
                except OSError:
                    raise
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(self.socket_path))
            try:
                os.chmod(self.socket_path, 0o600)
            except OSError:
                pass
            srv.listen(8)
            srv.settimeout(0.5)
            self._server = srv
            return True
        except OSError as exc:
            if srv is not None:
                try:
                    srv.close()
                except OSError:
                    pass
            log.warning("Impossible de créer le socket IPC %s: %s", self.socket_path, exc)
            return True

    def start_server(self, on_command: Callable[[str], None]) -> None:
        if self._server is None:
            return
        self._on_command = on_command
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve_loop, name="TuxLinuxIPC", daemon=True)
        self._thread.start()

    def _serve_loop(self) -> None:
        srv = self._server
        if srv is None:
            return
        while not self._stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                with conn:
                    conn.settimeout(0.5)
                    raw = conn.recv(1024).decode("utf-8", errors="ignore").strip()
                if raw and raw != "ping" and self._on_command is not None:
                    self._on_command(raw)
            except Exception as exc:
                log.warning("Erreur commande IPC: %s", exc)

    def release(self) -> None:
        self._stop.set()
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        try:
            if self.socket_path.exists():
                self.socket_path.unlink()
        except OSError:
            pass


# Alias compatible avec main.py
SingleInstanceMutex = SingleInstanceIPC


# ─── Inspection fenêtre active (Hyprland / Sway / Niri / i3 / KDE / X11) ────

def _run_cmd_capture(args: list[str], timeout_s: float = 1.2) -> str:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        return res.stdout or "" if res.returncode == 0 else ""
    except Exception:
        return ""


def _proc_comm(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:
        return ""


def _parse_hyprland_window(raw_json: str) -> Optional[dict[str, object]]:
    if not raw_json.strip():
        return None
    data = json.loads(raw_json)
    if not isinstance(data, dict) or not data.get("address"):
        return None
    addr = str(data.get("address", "0"))
    try:
        win_id = int(addr, 16) if addr.startswith("0x") else int(addr)
    except ValueError:
        win_id = abs(hash(addr)) & 0x7FFFFFFF
    pid = int(data.get("pid") or 0)
    wm_class = str(data.get("class") or data.get("initialClass") or "").strip()
    title = str(data.get("title") or data.get("initialTitle") or "").strip()
    exe = _proc_comm(pid) or wm_class
    return {"hwnd": win_id, "window_ref": addr, "pid": pid, "exe_name": exe, "wm_class": wm_class, "window_title": title}


def _find_focused_tree_node(node: dict) -> Optional[dict]:
    if node.get("focused"):
        return node
    for key in ("nodes", "floating_nodes"):
        for child in node.get(key) or []:
            if isinstance(child, dict):
                found = _find_focused_tree_node(child)
                if found is not None:
                    return found
    return None


def _parse_sway_i3_tree(raw_json: str) -> Optional[dict[str, object]]:
    if not raw_json.strip():
        return None
    root = json.loads(raw_json)
    if not isinstance(root, dict):
        return None
    node = _find_focused_tree_node(root)
    if not node:
        return None
    win_id = int(node.get("id") or node.get("window") or 0)
    pid = int(node.get("pid") or 0)
    props = node.get("window_properties") or {}
    wm_class = str(node.get("app_id") or props.get("class") or props.get("instance") or "").strip()
    title = str(node.get("name") or props.get("title") or "").strip()
    exe = _proc_comm(pid) or wm_class
    return {"hwnd": win_id, "window_ref": str(win_id), "pid": pid, "exe_name": exe, "wm_class": wm_class, "window_title": title}


def _parse_niri_window(raw_json: str) -> Optional[dict[str, object]]:
    if not raw_json.strip():
        return None
    data = json.loads(raw_json)
    if not isinstance(data, dict) or not data.get("id"):
        return None
    win_id = int(data.get("id") or 0)
    pid = int(data.get("pid") or 0)
    wm_class = str(data.get("app_id") or "").strip()
    title = str(data.get("title") or "").strip()
    exe = _proc_comm(pid) or wm_class
    return {"hwnd": win_id, "window_ref": str(win_id), "pid": pid, "exe_name": exe, "wm_class": wm_class, "window_title": title}


def get_active_window_details(read_url: bool = False, profiles=None) -> dict[str, object]:
    """Retourne les métadonnées de la fenêtre active selon le compositeur / serveur d'affichage."""
    empty: dict[str, object] = {
        "hwnd": 0,
        "pid": 0,
        "exe_name": "",
        "window_title": "",
        "url": "",
        "wm_class": "",
        "url_skipped_by_profile": False,
        "is_shell_or_taskbar": False,
    }
    if not IS_LINUX:
        return empty

    info = detect_linux_environment()
    comp = str(info["compositor"])
    tools = info["tools"]  # type: ignore[index]
    parsed: Optional[dict[str, object]] = None

    try:
        if comp == "hyprland" and tools.get("hyprctl"):  # type: ignore[attr-defined]
            parsed = _parse_hyprland_window(_run_cmd_capture(["hyprctl", "activewindow", "-j"]))
        elif comp == "sway" and tools.get("swaymsg"):  # type: ignore[attr-defined]
            parsed = _parse_sway_i3_tree(_run_cmd_capture(["swaymsg", "-t", "get_tree"]))
        elif comp == "niri" and tools.get("niri"):  # type: ignore[attr-defined]
            parsed = _parse_niri_window(_run_cmd_capture(["niri", "msg", "-j", "focused-window"]))
        elif comp == "i3" and tools.get("i3-msg"):  # type: ignore[attr-defined]
            parsed = _parse_sway_i3_tree(_run_cmd_capture(["i3-msg", "-t", "get_tree"]))
        elif comp == "kde" and tools.get("kdotool"):  # type: ignore[attr-defined]
            wid_str = _run_cmd_capture(["kdotool", "getactivewindow"]).strip()
            if wid_str:
                title = _run_cmd_capture(["kdotool", "getwindowname", wid_str]).strip()
                wm_class = _run_cmd_capture(["kdotool", "getwindowclassname", wid_str]).strip()
                pid_s = _run_cmd_capture(["kdotool", "getwindowpid", wid_str]).strip()
                pid = int(pid_s) if pid_s.isdigit() else 0
                win_id = abs(hash(wid_str)) & 0x7FFFFFFF
                parsed = {
                    "hwnd": win_id,
                    "window_ref": wid_str,
                    "pid": pid,
                    "exe_name": _proc_comm(pid) or wm_class,
                    "wm_class": wm_class,
                    "window_title": title,
                }
        elif tools.get("xdotool"):  # type: ignore[attr-defined]
            wid_s = _run_cmd_capture(["xdotool", "getactivewindow"]).strip()
            if wid_s.isdigit():
                win_id = int(wid_s)
                title = _run_cmd_capture(["xdotool", "getwindowname", wid_s]).strip()
                pid_s = _run_cmd_capture(["xdotool", "getwindowpid", wid_s]).strip()
                pid = int(pid_s) if pid_s.isdigit() else 0
                wm_class = ""
                if tools.get("xprop"):  # type: ignore[attr-defined]
                    xp = _run_cmd_capture(["xprop", "-id", wid_s, "WM_CLASS"])
                    if "=" in xp:
                        wm_class = xp.split("=", 1)[1].split(",")[-1].strip().strip('"')
                parsed = {
                    "hwnd": win_id,
                    "window_ref": wid_s,
                    "pid": pid,
                    "exe_name": _proc_comm(pid) or wm_class,
                    "wm_class": wm_class,
                    "window_title": title,
                }
    except Exception as exc:
        log.warning("Erreur lecture fenêtre active (%s): %s", comp, exc)

    if not parsed:
        return empty
    return {
        **empty,
        **parsed,
        "compositor": comp,
    }


def get_active_window_info(read_url: bool = False, profiles=None) -> tuple[int, str, str, str]:
    details = get_active_window_details(read_url=read_url, profiles=profiles)
    return (
        int(details.get("hwnd") or 0),
        str(details.get("exe_name") or ""),
        str(details.get("window_title") or ""),
        str(details.get("url") or ""),
    )


def get_foreground_window() -> int:
    return int(get_active_window_details(read_url=False).get("hwnd") or 0)


def get_window_title(hwnd: int) -> str:
    details = get_active_window_details(read_url=False)
    if int(details.get("hwnd") or 0) == int(hwnd):
        return str(details.get("window_title") or "")
    return ""


def try_focus_window(hwnd: int) -> bool:
    """Tente de ramener une fenêtre au premier plan (Hyprland/Sway/X11)."""
    if not IS_LINUX or not hwnd:
        return False
    info = detect_linux_environment()
    comp = str(info["compositor"])
    tools = info["tools"]  # type: ignore[index]
    try:
        if comp == "hyprland" and tools.get("hyprctl"):  # type: ignore[attr-defined]
            subprocess.run(
                ["hyprctl", "dispatch", "focuswindow", f"address:0x{hwnd:x}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
            return get_foreground_window() == hwnd
        if comp == "sway" and tools.get("swaymsg"):  # type: ignore[attr-defined]
            subprocess.run(
                ["swaymsg", f"[con_id={hwnd}]", "focus"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
            return get_foreground_window() == hwnd
        if tools.get("xdotool"):  # type: ignore[attr-defined]
            subprocess.run(
                ["xdotool", "windowactivate", str(hwnd)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
            return get_foreground_window() == hwnd
    except Exception:
        pass
    return False


# ─── Éditabilité (AT-SPI2 si dispo + heuristique sûre par application) ───────

def _evaluate_editability_heuristic(exe_name: str, wm_class: str = "") -> tuple[bool, str]:
    tokens = f"{exe_name or ''} {wm_class or ''}".lower()
    for app in _TERMINAL_AND_IDE_APPS:
        if app == (exe_name or "").lower() or app == (wm_class or "").lower():
            return (False, f"linux_terminal_or_ide:{app}")
    if is_browser_exe(exe_name) or is_browser_exe(wm_class):
        return (True, "linux_browser_heuristic")
    for hint in _KNOWN_EDITABLE_HINTS:
        if hint in tokens:
            return (True, f"linux_app_heuristic:{hint}")
    return (False, "linux_unknown_app")


def get_focused_element_diagnostics() -> dict[str, object]:
    diag: dict[str, object] = {
        "backend": "heuristic",
        "editable": False,
        "reason": "unknown",
        "chain": [],
    }
    if not IS_LINUX:
        diag["reason"] = "non_linux"
        return diag

    # Tentative AT-SPI2 (optionnel)
    try:
        import pyatspi  # type: ignore

        desktop = pyatspi.Registry.getDesktop(0)
        for app in desktop:
            if app is None:
                continue
            for child in app:
                if child is None:
                    continue
                try:
                    states = child.getState()
                    if states.contains(pyatspi.STATE_FOCUSED):
                        role = str(child.getRoleName() or "")
                        editable = bool(states.contains(pyatspi.STATE_EDITABLE))
                        diag["backend"] = "atspi2"
                        diag["editable"] = editable or role in ("text", "entry", "document text")
                        diag["reason"] = f"atspi_{role}"
                        diag["chain"] = [{"role": role, "name": str(child.name or "")[:60]}]
                        return diag
                except Exception:
                    continue
    except Exception:
        pass

    details = get_active_window_details(read_url=False)
    editable, reason = _evaluate_editability_heuristic(
        str(details.get("exe_name") or ""),
        str(details.get("wm_class") or ""),
    )
    diag["editable"] = editable
    diag["reason"] = reason
    diag["app"] = str(details.get("exe_name") or "")
    diag["wm_class"] = str(details.get("wm_class") or "")
    return diag


def is_focused_element_editable() -> tuple[bool, str]:
    diag = get_focused_element_diagnostics()
    return (bool(diag.get("editable")), str(diag.get("reason") or "unknown"))


# ─── Presse-papier sûr (sans blocage sur wl-copy / xclip forkés) ────────────

@dataclass
class ClipboardBackup:
    text: Optional[str] = None
    had_content: bool = False
    formats: dict[int, bytes] = field(default_factory=dict)


_clip_seq_counter = 0
_last_clip_hash = ""
_clip_lock = threading.Lock()
_clip_procs: list[subprocess.Popen[bytes]] = []


def _read_clipboard_raw() -> str:
    if not IS_LINUX:
        return ""
    backend = _preferred_clip_backend()
    _set_io_diag(clipboard_backend=backend)
    try:
        if backend == "wl-clipboard":
            res = subprocess.run(
                ["wl-paste", "--no-newline", "--type", "text/plain"],
                capture_output=True,
                timeout=1.0,
                check=False,
            )
            return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else ""
        if backend == "xclip":
            res = subprocess.run(
                ["xclip", "-selection", "clipboard", "-o"],
                capture_output=True,
                timeout=1.0,
                check=False,
            )
            return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else ""
        if backend == "xsel":
            res = subprocess.run(
                ["xsel", "--clipboard", "--output"],
                capture_output=True,
                timeout=1.0,
                check=False,
            )
            return res.stdout.decode("utf-8", errors="replace") if res.returncode == 0 else ""
    except Exception as exc:
        _set_io_diag(last_error=f"clipboard_read: {exc}")
    return ""


def _reap_clipboard_procs_locked() -> None:
    if not _clip_procs:
        return
    alive: list[subprocess.Popen[bytes]] = []
    for p in _clip_procs:
        if p.poll() is None:
            alive.append(p)
    _clip_procs[:] = alive


def _write_clipboard_daemon_safe(cmd: list[str], data: bytes) -> bool:
    """Lance wl-copy / xclip -i sans capture_output (évite tout deadlock de pipe forké)."""
    proc: Optional[subprocess.Popen[bytes]] = None
    try:
        with _clip_lock:
            _reap_clipboard_procs_locked()
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if proc.stdin is not None:
            try:
                proc.stdin.write(data)
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
        try:
            proc.wait(timeout=0.35)
        except subprocess.TimeoutExpired:
            # Normal pour wl-copy / xclip qui restent résidents pour servir le presse-papier !
            with _clip_lock:
                _reap_clipboard_procs_locked()
                _clip_procs.append(proc)
        return True
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.2)
            except Exception:
                pass
        _set_io_diag(last_error=f"clipboard_write: {exc}")
        return False


def get_clipboard_sequence() -> int:
    global _clip_seq_counter, _last_clip_hash
    raw = _read_clipboard_raw()
    digest = hashlib.blake2b(raw.encode("utf-8", errors="ignore"), digest_size=8).hexdigest()
    with _clip_lock:
        if digest != _last_clip_hash:
            _last_clip_hash = digest
            _clip_seq_counter += 1
        return _clip_seq_counter


def clear_clipboard() -> bool:
    """Vide le presse-papier avant Ctrl+C sous Linux (garantit la détection même d'un texte identique)."""
    global _clip_seq_counter, _last_clip_hash
    if not IS_LINUX:
        return False
    backend = _preferred_clip_backend()
    _set_io_diag(clipboard_backend=backend)
    ok = False
    try:
        if backend == "wl-clipboard":
            res = subprocess.run(
                ["wl-copy", "--clear"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=0.8,
                check=False,
            )
            ok = res.returncode == 0
        elif backend == "xclip":
            ok = _write_clipboard_daemon_safe(["xclip", "-selection", "clipboard", "-i"], b"")
        elif backend == "xsel":
            res = subprocess.run(
                ["xsel", "--clipboard", "--clear"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=0.8,
                check=False,
            )
            ok = res.returncode == 0
    except Exception as exc:
        _set_io_diag(last_error=f"clipboard_clear: {exc}")
    if ok:
        with _clip_lock:
            _last_clip_hash = hashlib.blake2b(b"", digest_size=8).hexdigest()
            _clip_seq_counter += 1
    return ok


def save_clipboard() -> ClipboardBackup:
    txt = _read_clipboard_raw()
    return ClipboardBackup(text=txt, had_content=bool(txt))


def restore_clipboard(backup: ClipboardBackup) -> bool:
    if not isinstance(backup, ClipboardBackup):
        return False
    if backup.text is None or not backup.had_content:
        return clear_clipboard()
    return set_clipboard_text(backup.text)


def restore_clipboard_if_unchanged(backup: ClipboardBackup, expected_seq: int) -> bool:
    if get_clipboard_sequence() != expected_seq:
        return False
    return restore_clipboard(backup)


def get_clipboard_text() -> str:
    return _read_clipboard_raw()


def set_clipboard_text(text: str) -> bool:
    global _clip_seq_counter, _last_clip_hash
    if not IS_LINUX:
        return False
    backend = _preferred_clip_backend()
    _set_io_diag(clipboard_backend=backend)
    data = (text or "").encode("utf-8")
    ok = False
    if backend == "wl-clipboard":
        ok = _write_clipboard_daemon_safe(["wl-copy", "--type", "text/plain;charset=utf-8"], data)
    elif backend == "xclip":
        ok = _write_clipboard_daemon_safe(["xclip", "-selection", "clipboard", "-i"], data)
    elif backend == "xsel":
        ok = _write_clipboard_daemon_safe(["xsel", "--clipboard", "--input"], data)
    if ok:
        with _clip_lock:
            _last_clip_hash = hashlib.blake2b(data, digest_size=8).hexdigest()
            _clip_seq_counter += 1
    return ok


def wait_for_clipboard_change(prev_seq: int, timeout_s: float = 0.22) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if get_clipboard_sequence() != prev_seq:
            time.sleep(0.015)
            return True
        time.sleep(0.02)
    return False


# ─── Injection clavier (wtype / dotool / ydotool / xdotool) ─────────────────

def wait_modifiers_released(timeout_s: float = 0.45) -> None:
    """Laisse un léger délai sous Linux pour que l'utilisateur relâche le raccourci."""
    if not IS_LINUX:
        return
    time.sleep(min(0.12, max(0.03, timeout_s * 0.25)))


def send_ctrl_key(char: str) -> bool:
    if not IS_LINUX:
        return True
    c = char.lower()
    backend = _preferred_key_backend()
    _set_io_diag(key_backend=backend)
    try:
        if backend == "wtype":
            res = subprocess.run(
                ["wtype", "-M", "ctrl", "-k", c, "-m", "ctrl"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "dotool":
            res = subprocess.run(
                ["dotool"],
                input=f"key ctrl+{c}\n".encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "ydotool":
            # Codes evdev Linux standards (A=30, C=46, V=47, CTRL=29)
            ev_map = {"a": "30", "c": "46", "v": "47"}
            code = ev_map.get(c)
            if not code:
                return False
            res = subprocess.run(
                ["ydotool", "key", f"29:1", f"{code}:1", f"{code}:0", "29:0"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "xdotool":
            res = subprocess.run(
                ["xdotool", "key", "--clearmodifiers", f"ctrl+{c}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
    except Exception as exc:
        _set_io_diag(last_error=f"send_ctrl_{c}: {exc}")
        return False
    _set_io_diag(last_error="Aucun outil d'injection clavier installé (wtype / dotool / ydotool / xdotool).")
    return False


def send_key(vk: int) -> bool:
    if not IS_LINUX:
        return True
    backend = _preferred_key_backend()
    _set_io_diag(key_backend=backend)
    if vk == VK_RETURN:
        key_name = "Return"
        dotool_key = "enter"
    elif vk == VK_RIGHT:
        key_name = "Right"
        dotool_key = "right"
    else:
        key_name = "Escape"
        dotool_key = "esc"
    try:
        if backend == "wtype":
            res = subprocess.run(
                ["wtype", "-k", key_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "dotool":
            res = subprocess.run(
                ["dotool"],
                input=f"key {dotool_key}\n".encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "xdotool":
            res = subprocess.run(
                ["xdotool", "key", "--clearmodifiers", key_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "ydotool" and vk == VK_RIGHT:
            res = subprocess.run(
                ["ydotool", "key", "106:1", "106:0"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
        if backend == "ydotool" and vk == VK_RETURN:
            res = subprocess.run(
                ["ydotool", "key", "28:1", "28:0"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
            return res.returncode == 0
    except Exception as exc:
        _set_io_diag(last_error=f"send_key: {exc}")
        return False
    return False


# ─── Raccourcis globaux (X11 libX11.so.6 / Mode IPC sous Wayland) ──────────

def _hotkey_to_x11_spec(hotkey_str: str) -> tuple[int, str]:
    """Convertit 'Ctrl+Shift+Space' vers (x11_mod_mask, x11_keysym_name)."""
    parts = [p.strip() for p in (hotkey_str or "").split("+") if p.strip()]
    mask = 0
    key_sym = ""
    for p in parts:
        up = p.upper()
        if up in ("CTRL", "CONTROL"):
            mask |= 1 << 2  # ControlMask
        elif up in ("SHIFT", "MAJ"):
            mask |= 1 << 0  # ShiftMask
        elif up in ("ALT", "MENU"):
            mask |= 1 << 3  # Mod1Mask
        elif up in ("WIN", "SUPER", "META"):
            mask |= 1 << 6  # Mod4Mask
        else:
            canonical = _KEY_ALIASES.get(up)
            if canonical:
                key_sym = _X11_KEYSYM_NAMES.get(canonical, canonical)
            elif up.startswith("F") and up[1:].isdigit():
                key_sym = up
            elif len(p) == 1:
                key_sym = p.lower()
            else:
                key_sym = p
    return (mask, key_sym)


class GlobalHotkeyManager:
    """Écoute les raccourcis globaux via XGrabKey sous X11, ou informe d'utiliser IPC sous Wayland."""

    def __init__(
        self,
        fast_hotkey: str,
        reformulate_hotkey: str,
        on_trigger: Callable[[str], None],
        on_status: Optional[Callable[[list[str]], None]] = None,
        feedback_hotkey: str = "",
    ) -> None:
        self._fast_hotkey = fast_hotkey
        self._reformulate_hotkey = reformulate_hotkey
        self._feedback_hotkey = (feedback_hotkey or "").strip()
        self._on_trigger = on_trigger
        self._on_status = on_status
        self._lock = threading.Lock()
        self._last_errors: list[str] = []
        self._suspended = False
        self._stop_flag = False
        self._pipe_r: int = -1
        self._pipe_w: int = -1
        self._thread: Optional[threading.Thread] = None
        self.wayland_mode = False

    @property
    def last_errors(self) -> list[str]:
        with self._lock:
            return list(self._last_errors)

    def _emit_status(self, errors: list[str]) -> None:
        with self._lock:
            self._last_errors = list(errors)
        if self._on_status is not None:
            try:
                self._on_status(list(errors))
            except Exception:
                pass

    def _wake(self, cmd: bytes) -> None:
        if self._pipe_w >= 0:
            try:
                os.write(self._pipe_w, cmd)
            except OSError:
                pass

    def start(self) -> list[str]:
        info = detect_linux_environment()
        if info["session_type"] == "wayland":
            self.wayland_mode = True
            msg = [
                f"Session Wayland ({info['compositor']}) : configure les raccourcis système vers "
                "`tuxthographe --trigger fast`, `--trigger reformulate` et `--feedback` "
                "(snippets prêts dans l'onglet Retours & Debug)."
            ]
            self._emit_status(msg)
            return msg

        if info["session_type"] != "x11":
            msg = ["Aucune session graphique X11/Wayland détectée pour les raccourcis globaux."]
            self._emit_status(msg)
            return msg

        if self._thread is not None and self._thread.is_alive():
            return self.update_hotkeys(self._fast_hotkey, self._reformulate_hotkey, self._feedback_hotkey)

        self._stop_flag = False
        try:
            self._pipe_r, self._pipe_w = os.pipe()
        except OSError:
            return ["Impossible d'initialiser le canal interne des raccourcis X11."]
        self._thread = threading.Thread(target=self._x11_loop, name="TuxX11Hotkeys", daemon=True)
        self._thread.start()
        time.sleep(0.15)
        return self.last_errors

    def update_hotkeys(
        self,
        fast_hotkey: str,
        reformulate_hotkey: str,
        feedback_hotkey: Optional[str] = None,
    ) -> list[str]:
        with self._lock:
            self._fast_hotkey = fast_hotkey
            self._reformulate_hotkey = reformulate_hotkey
            if feedback_hotkey is not None:
                self._feedback_hotkey = feedback_hotkey.strip()
        if not self.wayland_mode:
            self._wake(b"R")
        return self.last_errors

    def suspend(self) -> None:
        with self._lock:
            self._suspended = True
        if not self.wayland_mode:
            self._wake(b"S")

    def resume(self) -> list[str]:
        with self._lock:
            self._suspended = False
        if not self.wayland_mode:
            self._wake(b"R")
        return self.last_errors

    def stop(self) -> None:
        self._stop_flag = True
        self._wake(b"Q")
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        for fd in (self._pipe_r, self._pipe_w):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self._pipe_r = self._pipe_w = -1

    def _x11_loop(self) -> None:  # pragma: no cover - exécuté uniquement sous Linux X11
        try:
            x11 = ctypes.CDLL("libX11.so.6")
        except OSError:
            self._emit_status(["libX11.so.6 introuvable : utilise `tuxthographe --trigger ...`."])
            return

        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XConnectionNumber.restype = ctypes.c_int
        x11.XConnectionNumber.argtypes = [ctypes.c_void_p]
        x11.XStringToKeysym.restype = ctypes.c_ulong
        x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XGrabKey.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_uint,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        x11.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong]
        x11.XPending.restype = ctypes.c_int
        x11.XPending.argtypes = [ctypes.c_void_p]
        x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

        class _XErrorEvent(ctypes.Structure):
            _fields_ = [
                ("type", ctypes.c_int),
                ("display", ctypes.c_void_p),
                ("resourceid", ctypes.c_ulong),
                ("serial", ctypes.c_ulong),
                ("error_code", ctypes.c_ubyte),
                ("request_code", ctypes.c_ubyte),
                ("minor_code", ctypes.c_ubyte),
            ]

        class _XKeyEvent(ctypes.Structure):
            _fields_ = [
                ("type", ctypes.c_int),
                ("serial", ctypes.c_ulong),
                ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p),
                ("window", ctypes.c_ulong),
                ("root", ctypes.c_ulong),
                ("subwindow", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("x", ctypes.c_int),
                ("y", ctypes.c_int),
                ("x_root", ctypes.c_int),
                ("y_root", ctypes.c_int),
                ("state", ctypes.c_uint),
                ("keycode", ctypes.c_uint),
                ("same_screen", ctypes.c_int),
            ]

        class _XEvent(ctypes.Union):
            _fields_ = [
                ("type", ctypes.c_int),
                ("xkey", _XKeyEvent),
                ("pad", ctypes.c_long * 24),
            ]

        _ErrorHandlerFn = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_XErrorEvent))
        x11.XSetErrorHandler.argtypes = [_ErrorHandlerFn]
        x11.XSetErrorHandler.restype = ctypes.c_void_p
        last_x_error = [0]

        def _on_x_error(_dpy: int, ev_ptr: Any) -> int:
            try:
                last_x_error[0] = int(ev_ptr.contents.error_code)
            except Exception:
                last_x_error[0] = -1
            return 0

        err_cb = _ErrorHandlerFn(_on_x_error)
        prev_handler = x11.XSetErrorHandler(err_cb)

        dpy = x11.XOpenDisplay(None)
        if not dpy:
            if prev_handler:
                try:
                    x11.XSetErrorHandler(ctypes.cast(prev_handler, _ErrorHandlerFn))
                except Exception:
                    pass
            self._emit_status(["Impossible d'ouvrir le Display X11."])
            return

        root = x11.XDefaultRootWindow(dpy)
        xfd = x11.XConnectionNumber(dpy)
        ignored_masks = (0, 2, 16, 18)  # None, LockMask, Mod2Mask (NumLock), both
        grabbed: list[tuple[int, int, str]] = []

        def _ungrab_all() -> None:
            for kc, mask, _ in grabbed:
                for extra in ignored_masks:
                    x11.XUngrabKey(dpy, kc, mask | extra, root)
            grabbed.clear()
            x11.XFlush(dpy)

        def _grab_all() -> None:
            _ungrab_all()
            with self._lock:
                if self._suspended:
                    return
                pairs = [
                    ("fast", self._fast_hotkey),
                    ("reformulate", self._reformulate_hotkey),
                ]
                if self._feedback_hotkey:
                    pairs.append(("feedback", self._feedback_hotkey))
            errors: list[str] = []
            for mode_name, hk_str in pairs:
                try:
                    parse_hotkey(hk_str)
                    mask, sym_name = _hotkey_to_x11_spec(hk_str)
                    ks = x11.XStringToKeysym(sym_name.encode("utf-8"))
                    if not ks:
                        errors.append(f"Keysym X11 inconnu pour {hk_str} ({sym_name}).")
                        continue
                    kc = int(x11.XKeysymToKeycode(dpy, ks))
                    if not kc:
                        errors.append(f"Keycode X11 introuvable pour {hk_str}.")
                        continue
                    grab_failed = False
                    for extra in ignored_masks:
                        last_x_error[0] = 0
                        x11.XGrabKey(dpy, kc, mask | extra, root, 0, 1, 1)
                        x11.XSync(dpy, 0)
                        if last_x_error[0] != 0:
                            grab_failed = True
                            break
                    if grab_failed:
                        for extra in ignored_masks:
                            x11.XUngrabKey(dpy, kc, mask | extra, root)
                        x11.XSync(dpy, 0)
                        errors.append(f"Raccourci {hk_str} déjà utilisé par une autre application (X11 BadAccess).")
                        continue
                    grabbed.append((kc, mask, mode_name))
                except ValueError as exc:
                    errors.append(str(exc))
            x11.XFlush(dpy)
            self._emit_status(errors)

        ev = _XEvent()
        try:
            _grab_all()
            while not self._stop_flag:
                rlist = [xfd] + ([self._pipe_r] if self._pipe_r >= 0 else [])
                readable, _, _ = select.select(rlist, [], [], 0.5)
                if self._pipe_r in readable:
                    cmd = os.read(self._pipe_r, 64)
                    if b"Q" in cmd:
                        break
                    if b"S" in cmd:
                        _ungrab_all()
                    elif b"R" in cmd:
                        _grab_all()
                while x11.XPending(dpy) > 0:
                    x11.XNextEvent(dpy, ctypes.byref(ev))
                    if ev.type == 2:  # KeyPress
                        clean_state = int(ev.xkey.state) & ~(2 | 16)
                        keycode = int(ev.xkey.keycode)
                        for kc, mask, mode_name in grabbed:
                            if kc == keycode and mask == clean_state:
                                try:
                                    self._on_trigger(mode_name)
                                except Exception as exc:
                                    log.error("Erreur callback X11 hotkey: %s", exc)
                                break
        finally:
            _ungrab_all()
            x11.XCloseDisplay(dpy)
            if prev_handler:
                try:
                    x11.XSetErrorHandler(ctypes.cast(prev_handler, _ErrorHandlerFn))
                except Exception:
                    pass
