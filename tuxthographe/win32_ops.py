"""Couche Win32 64-bit sécurisée v0.2 : raccourcis globaux, presse-papier, SendInput cadencé, UIA rapide et refocus."""

from __future__ import annotations

import collections
import ctypes
import ctypes.wintypes as wintypes
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from tuxthographe.context import is_browser_exe, resolve_profile
from tuxthographe.logging_setup import get_logger

log = get_logger("win32")

IS_WINDOWS = sys.platform == "win32"
IS_PLATFORM_MODULE = True
IS_64BIT = ctypes.sizeof(ctypes.c_void_p) == 8

# ─── Constantes Win32 ────────────────────────────────────────────────────────

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_APP = 0x8000
WM_RELOAD_HOTKEYS = WM_APP + 1
WM_SUSPEND_HOTKEYS = WM_APP + 2
WM_RESUME_HOTKEYS = WM_APP + 3

HOTKEY_ID_FAST = 1
HOTKEY_ID_REFORMULATE = 2
HOTKEY_ID_FEEDBACK = 3

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_PAUSE = 0x13
VK_CAPITAL = 0x14
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_INSERT = 0x2D
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5

VK_KEY_MAP: dict[str, int] = {
    "SPACE": VK_SPACE,
    "ESPACE": VK_SPACE,
    "TAB": VK_TAB,
    "ENTER": VK_RETURN,
    "RETURN": VK_RETURN,
    "ENTREE": VK_RETURN,
    "BACKSPACE": VK_BACK,
    "ESC": VK_ESCAPE,
    "ESCAPE": VK_ESCAPE,
    "INSERT": VK_INSERT,
    "DELETE": VK_DELETE,
    "DEL": VK_DELETE,
    "SUPPR": VK_DELETE,
    "HOME": VK_HOME,
    "END": VK_END,
    "PAGEUP": VK_PRIOR,
    "PGUP": VK_PRIOR,
    "PAGEDOWN": VK_NEXT,
    "PGDN": VK_NEXT,
    "LEFT": VK_LEFT,
    "RIGHT": VK_RIGHT,
    "UP": VK_UP,
    "DOWN": VK_DOWN,
    "PAUSE": VK_PAUSE,
    "CAPSLOCK": VK_CAPITAL,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    VK_KEY_MAP[_ch] = ord(_ch)
for _d in "0123456789":
    VK_KEY_MAP[_d] = ord(_d)
for _i in range(1, 25):
    VK_KEY_MAP[f"F{_i}"] = 0x6F + _i

_STANDALONE_VKS = frozenset({VK_PAUSE, *(0x6F + i for i in range(1, 25))})

VK_NAME_MAP: dict[int, str] = {}
for _name, _vk in VK_KEY_MAP.items():
    if _vk not in VK_NAME_MAP and _name not in ("ESPACE", "RETURN", "ENTREE", "DEL", "SUPPR", "PGUP", "PGDN", "ESCAPE"):
        VK_NAME_MAP[_vk] = (
            _name.title()
            if _name in ("SPACE", "TAB", "ENTER", "HOME", "END", "INSERT", "DELETE", "PAUSE")
            else _name
        )

# SendInput
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2
KEYEVENTF_KEYUP = 0x0002
MAPVK_VK_TO_VSC = 0

# Clipboard formats (uniquement formats HGLOBAL autonomes sûrs)
CF_DIB = 8
CF_UNICODETEXT = 13
CF_HDROP = 15
SAFE_CLIPBOARD_FORMATS = (CF_UNICODETEXT, CF_DIB, CF_HDROP)

GMEM_MOVEABLE = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ALREADY_EXISTS = 183
SW_RESTORE = 9

# UI Automation IDs
UIA_CONTROL_TYPE_EDIT = 50004
UIA_CONTROL_TYPE_TEXT = 50020
UIA_CONTROL_TYPE_CUSTOM = 50025
UIA_CONTROL_TYPE_GROUP = 50026
UIA_CONTROL_TYPE_DOCUMENT = 50030
UIA_CONTROL_TYPE_PANE = 50033
UIA_VALUE_PATTERN_ID = 10002
UIA_TEXT_EDIT_PATTERN_ID = 10032
UIA_ARIA_ROLE_PROPERTY_ID = 30101
UIA_CLSID = "{ff48dba4-60ef-4201-aa87-54103eef594e}"
COINIT_APARTMENTTHREADED = 0x2


# ─── Structures ctypes 64-bit sûres ──────────────────────────────────────────

ULONG_PTR = ctypes.c_uint64 if IS_64BIT else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", _INPUT_UNION),
    ]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


if IS_WINDOWS and IS_64BIT:
    assert ctypes.sizeof(INPUT) == 40, f"sizeof(INPUT) attendu=40, obtenu={ctypes.sizeof(INPUT)}"


# ─── Bindings Win32 typés ────────────────────────────────────────────────────

if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _ole32 = ctypes.WinDLL("ole32", use_last_error=True)

    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.UnregisterHotKey.restype = wintypes.BOOL
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _user32.GetMessageW.restype = wintypes.BOOL
    _user32.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.UINT,
    ]
    _user32.PeekMessageW.restype = wintypes.BOOL
    _user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostThreadMessageW.restype = wintypes.BOOL

    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = [wintypes.HWND]
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _user32.AttachThreadInput.restype = wintypes.BOOL
    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindow.restype = wintypes.BOOL

    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
    _user32.GetGUIThreadInfo.restype = wintypes.BOOL

    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    _user32.MapVirtualKeyW.restype = wintypes.UINT
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT

    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.OpenClipboard.restype = wintypes.BOOL
    _user32.CloseClipboard.argtypes = []
    _user32.CloseClipboard.restype = wintypes.BOOL
    _user32.EmptyClipboard.argtypes = []
    _user32.EmptyClipboard.restype = wintypes.BOOL
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = ctypes.c_void_p
    _user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    _user32.SetClipboardData.restype = ctypes.c_void_p
    _user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    _user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
    _user32.GetClipboardSequenceNumber.argtypes = []
    _user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    _kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    _kernel32.GlobalAlloc.restype = ctypes.c_void_p
    _kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalUnlock.restype = wintypes.BOOL
    _kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalSize.restype = ctypes.c_size_t
    _kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    _kernel32.GlobalFree.restype = ctypes.c_void_p

    _kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE

    _ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    _ole32.CoInitializeEx.restype = ctypes.c_long
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None


# ─── Parsing / Formatage / Modificateurs réels ───────────────────────────────

def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Parse une chaîne comme 'Ctrl+Shift+Space' ou 'F8' vers (modifiers | MOD_NOREPEAT, vk)."""
    raw = (hotkey_str or "").strip()
    if not raw:
        raise ValueError("Le raccourci ne peut pas être vide.")

    parts = [p.strip().upper() for p in raw.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Raccourci invalide : {hotkey_str}")

    modifiers = 0
    vk: Optional[int] = None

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
            if vk is not None:
                raise ValueError(f"Une seule touche principale autorisée dans '{hotkey_str}'.")
            if part not in VK_KEY_MAP:
                raise ValueError(f"Touche non reconnue : '{part}' dans '{hotkey_str}'.")
            vk = VK_KEY_MAP[part]

    if vk is None:
        raise ValueError(f"Aucune touche principale trouvée dans '{hotkey_str}'.")
    if modifiers == 0 and vk not in _STANDALONE_VKS:
        raise ValueError("Ajoute un modificateur (Ctrl, Alt, Shift) ou choisis F1–F24 / Pause.")

    return (modifiers | MOD_NOREPEAT, vk)


def format_hotkey(modifiers: int, vk: int) -> str:
    """Formate un couple (modifiers, vk) vers une chaîne lisible."""
    parts: list[str] = []
    if modifiers & MOD_CONTROL:
        parts.append("Ctrl")
    if modifiers & MOD_ALT:
        parts.append("Alt")
    if modifiers & MOD_SHIFT:
        parts.append("Shift")
    if modifiers & MOD_WIN:
        parts.append("Win")
    key_name = VK_NAME_MAP.get(vk, f"0x{vk:02X}")
    parts.append(key_name)
    return "+".join(parts)


def get_live_modifiers() -> list[str]:
    """Lit les vrais modificateurs appuyés via Win32 (immunisé contre le bit NumLock Tkinter)."""
    if not IS_WINDOWS:
        return []
    mods: list[str] = []
    if (_user32.GetAsyncKeyState(VK_CONTROL) & 0x8000) or (
        _user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000
    ) or (_user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000):
        mods.append("Ctrl")
    if (_user32.GetAsyncKeyState(VK_MENU) & 0x8000) or (
        _user32.GetAsyncKeyState(VK_LMENU) & 0x8000
    ) or (_user32.GetAsyncKeyState(VK_RMENU) & 0x8000):
        mods.append("Alt")
    if (_user32.GetAsyncKeyState(VK_SHIFT) & 0x8000) or (
        _user32.GetAsyncKeyState(VK_LSHIFT) & 0x8000
    ) or (_user32.GetAsyncKeyState(VK_RSHIFT) & 0x8000):
        mods.append("Shift")
    return mods


# ─── Gestionnaire de raccourcis globaux ──────────────────────────────────────

class GlobalHotkeyManager:
    """Enregistre et écoute les raccourcis globaux Windows dans un thread dédié."""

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
        self._thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._ready = threading.Event()
        self._last_errors: list[str] = []
        self._suspended = False

    @property
    def last_errors(self) -> list[str]:
        with self._lock:
            return list(self._last_errors)

    def start(self) -> list[str]:
        if not IS_WINDOWS:
            return ["Les raccourcis globaux Win32 ne fonctionnent que sous Windows."]
        if self._thread is not None and self._thread.is_alive():
            return self.update_hotkeys(self._fast_hotkey, self._reformulate_hotkey)

        self._ready.clear()
        self._thread = threading.Thread(target=self._run_loop, name="TuxHotkeyLoop", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=3.0)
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
            tid = self._thread_id
        if IS_WINDOWS and tid:
            self._ready.clear()
            _user32.PostThreadMessageW(tid, WM_RELOAD_HOTKEYS, 0, 0)
            self._ready.wait(timeout=2.0)
        return self.last_errors

    def suspend(self) -> None:
        """Désactive temporairement les raccourcis (ex. pendant la capture clavier)."""
        with self._lock:
            self._suspended = True
            tid = self._thread_id
        if IS_WINDOWS and tid:
            self._ready.clear()
            _user32.PostThreadMessageW(tid, WM_SUSPEND_HOTKEYS, 0, 0)
            self._ready.wait(timeout=1.5)

    def resume(self) -> list[str]:
        """Réenregistre les raccourcis après une suspension."""
        with self._lock:
            self._suspended = False
            tid = self._thread_id
        if IS_WINDOWS and tid:
            self._ready.clear()
            _user32.PostThreadMessageW(tid, WM_RESUME_HOTKEYS, 0, 0)
            self._ready.wait(timeout=1.5)
        return self.last_errors

    def stop(self) -> None:
        with self._lock:
            tid = self._thread_id
        if IS_WINDOWS and tid:
            _user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _unregister_all(self) -> None:
        _user32.UnregisterHotKey(None, HOTKEY_ID_FAST)
        _user32.UnregisterHotKey(None, HOTKEY_ID_REFORMULATE)
        _user32.UnregisterHotKey(None, HOTKEY_ID_FEEDBACK)

    def _register_all(self) -> list[str]:
        self._unregister_all()

        with self._lock:
            fast_str = self._fast_hotkey
            ref_str = self._reformulate_hotkey
            fb_str = self._feedback_hotkey
            if self._suspended:
                return []

        errors: list[str] = []
        pairs = [
            (HOTKEY_ID_FAST, "Correction Rapide", fast_str),
            (HOTKEY_ID_REFORMULATE, "Reformulation Soignée", ref_str),
        ]
        if fb_str:
            pairs.append((HOTKEY_ID_FEEDBACK, "Fenêtre Retour Test", fb_str))

        seen_combos: dict[tuple[int, int], str] = {}
        for hid, label, hk_str in pairs:
            try:
                mods, vk = parse_hotkey(hk_str)
            except ValueError as exc:
                errors.append(f"{label} : {exc}")
                continue
            combo = (mods & ~MOD_NOREPEAT, vk)
            if combo in seen_combos:
                errors.append(f"{label} : même raccourci que {seen_combos[combo]} ({hk_str}).")
                continue
            seen_combos[combo] = label
            ok = _user32.RegisterHotKey(None, hid, mods, vk)
            if not ok:
                err_code = ctypes.get_last_error()
                msg = f"{label} ({hk_str}) déjà utilisé par une autre application (code Win32 {err_code})."
                errors.append(msg)
                log.warning(msg)
            else:
                log.info("Raccourci enregistré : %s -> %s", label, hk_str)

        with self._lock:
            self._last_errors = errors
        if self._on_status is not None:
            try:
                self._on_status(list(errors))
            except Exception:
                pass
        return errors

    def _run_loop(self) -> None:
        msg = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        with self._lock:
            self._thread_id = int(_kernel32.GetCurrentThreadId())

        try:
            self._register_all()
            self._ready.set()

            while True:
                ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret == 0 or ret == -1:
                    break
                if msg.message == WM_HOTKEY:
                    hid = int(msg.wParam)
                    mode_name = (
                        "fast"
                        if hid == HOTKEY_ID_FAST
                        else "reformulate"
                        if hid == HOTKEY_ID_REFORMULATE
                        else "feedback"
                        if hid == HOTKEY_ID_FEEDBACK
                        else ""
                    )
                    if mode_name:
                        try:
                            # Le callback du contrôleur est non-bloquant (enfile dans son worker STA persistant).
                            self._on_trigger(mode_name)
                        except Exception as exc:
                            log.error("Erreur callback hotkey: %s", exc)
                elif msg.message == WM_RELOAD_HOTKEYS:
                    self._register_all()
                    self._ready.set()
                elif msg.message == WM_SUSPEND_HOTKEYS:
                    self._unregister_all()
                    self._ready.set()
                elif msg.message == WM_RESUME_HOTKEYS:
                    self._register_all()
                    self._ready.set()
        finally:
            self._unregister_all()
            with self._lock:
                self._thread_id = 0
            self._ready.set()


# ─── Single Instance Mutex ───────────────────────────────────────────────────

class SingleInstanceMutex:
    """Empêche le lancement simultané de deux instances de Tuxthographe."""

    def __init__(self, name: str = "Tuxthographe_SingleInstance_Mutex") -> None:
        self._name = name
        self._handle: Optional[int] = None
        self.already_running = False

    def acquire(self) -> bool:
        if not IS_WINDOWS:
            return True
        ctypes.set_last_error(0)
        handle = _kernel32.CreateMutexW(None, False, self._name)
        if not handle:
            return True
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
            self.already_running = True
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if IS_WINDOWS and self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None


# ─── Fenêtre active & Focus ──────────────────────────────────────────────────

def get_foreground_window() -> int:
    if not IS_WINDOWS:
        return 0
    hwnd = _user32.GetForegroundWindow()
    return int(hwnd or 0)


def get_window_title(hwnd: int) -> str:
    """Retourne le titre actuel d'un HWND donné."""
    if not IS_WINDOWS or not hwnd:
        return ""
    length = _user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 2)
    _user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 2)
    return buf.value or ""


_get_window_title = get_window_title  # Alias compatibilité


def _get_process_exe_name(hwnd: int) -> str:
    if not IS_WINDOWS or not hwnd:
        return ""
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return ""
    proc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not proc:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if _kernel32.QueryFullProcessImageNameW(proc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        _kernel32.CloseHandle(proc)


def try_focus_window(hwnd: int) -> bool:
    """Ramène prudemment une fenêtre au premier plan via AttachThreadInput."""
    if not IS_WINDOWS or not hwnd:
        return False
    target = wintypes.HWND(hwnd)
    if not _user32.IsWindow(target):
        return False
    try:
        if _user32.IsIconic(target):
            _user32.ShowWindow(target, SW_RESTORE)
        fg = _user32.GetForegroundWindow()
        cur_tid = _kernel32.GetCurrentThreadId()
        fg_tid = _user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(_user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            _user32.BringWindowToTop(target)
            _user32.SetForegroundWindow(target)
        finally:
            if attached:
                _user32.AttachThreadInput(fg_tid, cur_tid, False)
        return get_foreground_window() == hwnd
    except Exception:
        return False


# ─── UI Automation (rapide, ancêtres, nettoyage COM) ─────────────────────────

_uia_tls = threading.local()


def _ensure_uia():
    """Initialise paresseusement UI Automation (STA) sur le thread courant."""
    if not IS_WINDOWS:
        return None
    if getattr(_uia_tls, "failed", False):
        return None
    cached = getattr(_uia_tls, "uia", None)
    if cached is not None:
        return cached
    try:
        hr = _ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
        if hr in (0, 1):
            _uia_tls.com_init = True
        import comtypes.client  # type: ignore

        uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(
            UIA_CLSID,
            interface=uia_mod.IUIAutomation,
        )
        _uia_tls.uia_mod = uia_mod
        _uia_tls.uia = uia
        return uia
    except Exception as exc:
        log.warning("UI Automation indisponible sur ce thread: %s", exc)
        _uia_tls.failed = True
        return None


def uninitialize_uia_thread() -> None:
    """Libère proprement le cache UIA et COM sur le thread courant."""
    if not IS_WINDOWS:
        return
    if hasattr(_uia_tls, "uia"):
        delattr(_uia_tls, "uia")
    if hasattr(_uia_tls, "uia_mod"):
        delattr(_uia_tls, "uia_mod")
    if getattr(_uia_tls, "com_init", False):
        try:
            _ole32.CoUninitialize()
        except Exception:
            pass
        _uia_tls.com_init = False
    _uia_tls.failed = False


def _get_browser_url_uia(hwnd: int, max_depth: int = 8, max_nodes: int = 80) -> str:
    """Lit rapidement l'URL de la barre d'adresse en parcourant uniquement la barre navigateur (exclut Document)."""
    uia = _ensure_uia()
    if uia is None or not hwnd:
        return ""
    uia_mod = _uia_tls.uia_mod
    try:
        root = uia.ElementFromHandle(hwnd)
        if not root:
            return ""
        walker = uia.ControlViewWalker
        queue_bfs: collections.deque = collections.deque([(root, 0)])
        visited = 0
        fallback_url = ""

        while queue_bfs and visited < max_nodes:
            elem, depth = queue_bfs.popleft()
            visited += 1
            try:
                ctrl_type = int(elem.CurrentControlType)
            except Exception:
                continue

            # Ignore totalement le contenu de la page web (rapide + évite de lire un <input> aléatoire).
            if depth > 0 and ctrl_type == UIA_CONTROL_TYPE_DOCUMENT:
                continue

            if ctrl_type == UIA_CONTROL_TYPE_EDIT:
                try:
                    name = (elem.CurrentName or "").lower()
                    val_pat_raw = elem.GetCurrentPattern(UIA_VALUE_PATTERN_ID)
                    if val_pat_raw:
                        val_pat = val_pat_raw.QueryInterface(uia_mod.IUIAutomationValuePattern)
                        value = (val_pat.CurrentValue or "").strip()
                        if value and " " not in value and len(value) <= 512:
                            looks_like_url = (
                                value.startswith(("http://", "https://", "file://", "edge://", "chrome://", "about:"))
                                or ("." in value and not value.startswith("."))
                            )
                            if looks_like_url:
                                if any(
                                    hint in name
                                    for hint in (
                                        "adresse",
                                        "address",
                                        "url",
                                        "search or enter",
                                        "rechercher ou saisir",
                                        "location",
                                    )
                                ):
                                    return value
                                if not fallback_url:
                                    fallback_url = value
                except Exception:
                    pass
                continue

            if depth < max_depth:
                try:
                    child = walker.GetFirstChildElement(elem)
                    while child and visited + len(queue_bfs) < max_nodes * 2:
                        queue_bfs.append((child, depth + 1))
                        child = walker.GetNextSiblingElement(child)
                except Exception:
                    pass

        return fallback_url
    except Exception:
        return ""


def get_active_window_info(read_url: bool = False, profiles=None) -> tuple[int, str, str, str]:
    """Retourne (hwnd, exe_name, window_title, url) de la fenêtre au premier plan.

    Optimisation : si `profiles` est fourni et que le titre/exe identifie déjà un profil
    spécifique (non `default`), on évite l'appel UIA d'URL.
    """
    if not IS_WINDOWS:
        return (0, "", "", "")
    hwnd = get_foreground_window()
    if not hwnd:
        return (0, "", "", "")
    title = get_window_title(hwnd)
    exe = _get_process_exe_name(hwnd)
    url = ""
    if read_url and is_browser_exe(exe):
        need_url = True
        if profiles:
            matched = resolve_profile(exe, title, "", profiles)
            if matched.id != "default":
                need_url = False
        if need_url:
            url = _get_browser_url_uia(hwnd)
    return (hwnd, exe, title, url)


def _check_single_element_editable(elem, uia_mod) -> Optional[tuple[bool, str]]:
    """Teste si un nœud UIA précis représente un champ texte éditable (ou None si ambigu)."""
    ctrl_type = int(elem.CurrentControlType)
    aria_role = ""
    try:
        raw_role = elem.GetCurrentPropertyValue(UIA_ARIA_ROLE_PROPERTY_ID)
        if isinstance(raw_role, str):
            aria_role = raw_role.strip().lower()
    except Exception:
        pass

    def _value_readonly_state() -> Optional[bool]:
        try:
            pat = elem.GetCurrentPattern(UIA_VALUE_PATTERN_ID)
            if not pat:
                return None
            val_pat = pat.QueryInterface(uia_mod.IUIAutomationValuePattern)
            return bool(val_pat.CurrentIsReadOnly)
        except Exception:
            return None

    if ctrl_type == UIA_CONTROL_TYPE_EDIT:
        ro = _value_readonly_state()
        if ro is True:
            return (False, "readonly_edit")
        return (True, "uia_edit")

    if aria_role in ("textbox", "searchbox", "combobox"):
        ro = _value_readonly_state()
        if ro is True:
            return (False, "readonly_aria")
        return (True, f"uia_aria_{aria_role}")

    if ctrl_type == UIA_CONTROL_TYPE_DOCUMENT:
        ro = _value_readonly_state()
        if ro is False:
            return (True, "uia_document_editable")
        try:
            text_edit = elem.GetCurrentPattern(UIA_TEXT_EDIT_PATTERN_ID)
            if text_edit:
                return (True, "uia_text_edit")
        except Exception:
            pass
        return (False, "uia_document_readonly")

    return None


def is_focused_element_editable() -> tuple[bool, str]:
    """Détecte si le focus clavier est dans un champ texte éditable (remonte jusqu'à 4 parents pour Electron/Discord)."""
    if not IS_WINDOWS:
        return (False, "non_windows")

    uia = _ensure_uia()
    if uia is not None:
        uia_mod = _uia_tls.uia_mod
        try:
            elem = uia.GetFocusedElement()
            if elem:
                walker = uia.ControlViewWalker
                curr = elem
                first_type = int(elem.CurrentControlType)
                for depth in range(5):  # Element focalisé + jusqu'à 4 ancêtres
                    verdict = _check_single_element_editable(curr, uia_mod)
                    if verdict is not None:
                        tag = verdict[1] if depth == 0 else f"{verdict[1]}_p{depth}"
                        return (verdict[0], tag)
                    # On ne remonte que depuis des conteneurs texte internes classiques.
                    try:
                        curr_type = int(curr.CurrentControlType)
                    except Exception:
                        break
                    if curr_type not in (
                        UIA_CONTROL_TYPE_TEXT,
                        UIA_CONTROL_TYPE_GROUP,
                        UIA_CONTROL_TYPE_PANE,
                        UIA_CONTROL_TYPE_CUSTOM,
                    ):
                        break
                    try:
                        parent = walker.GetParentElement(curr)
                    except Exception:
                        break
                    if not parent:
                        break
                    curr = parent
                return (False, f"uia_type_{first_type}")
        except Exception:
            pass

    # Fallback Win32 classique : présence d'un caret texte (hwndCaret)
    try:
        hwnd = get_foreground_window()
        if hwnd:
            tid = _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
            info = GUITHREADINFO()
            info.cbSize = ctypes.sizeof(GUITHREADINFO)
            if _user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
                if info.hwndCaret:
                    return (True, "win32_caret")
    except Exception:
        pass

    return (False, "unknown")


# ─── Presse-papier sûr ───────────────────────────────────────────────────────

@dataclass
class ClipboardBackup:
    """Sauvegarde légère des formats HGLOBAL sûrs du presse-papier."""

    formats: dict[int, bytes] = field(default_factory=dict)


def _open_clipboard_retry(retries: int = 15, delay_s: float = 0.015) -> bool:
    if not IS_WINDOWS:
        return False
    for _ in range(retries):
        if _user32.OpenClipboard(None):
            return True
        time.sleep(delay_s)
    return False


def get_clipboard_sequence() -> int:
    if not IS_WINDOWS:
        return 0
    return int(_user32.GetClipboardSequenceNumber())


def save_clipboard() -> ClipboardBackup:
    backup = ClipboardBackup()
    if not _open_clipboard_retry():
        return backup
    try:
        for fmt in SAFE_CLIPBOARD_FORMATS:
            if not _user32.IsClipboardFormatAvailable(fmt):
                continue
            handle = _user32.GetClipboardData(fmt)
            if not handle:
                continue
            size = int(_kernel32.GlobalSize(handle))
            if size <= 0 or size > 32 * 1024 * 1024:
                continue
            ptr = _kernel32.GlobalLock(handle)
            if not ptr:
                continue
            try:
                backup.formats[fmt] = ctypes.string_at(ptr, size)
            finally:
                _kernel32.GlobalUnlock(handle)
    except Exception:
        pass
    finally:
        _user32.CloseClipboard()
    return backup


def restore_clipboard(backup: ClipboardBackup) -> bool:
    if not IS_WINDOWS:
        return False
    if not _open_clipboard_retry():
        return False
    try:
        _user32.EmptyClipboard()
        for fmt, raw in backup.formats.items():
            if not raw:
                continue
            hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(raw))
            if not hmem:
                continue
            ptr = _kernel32.GlobalLock(hmem)
            if not ptr:
                _kernel32.GlobalFree(hmem)
                continue
            try:
                ctypes.memmove(ptr, raw, len(raw))
            finally:
                _kernel32.GlobalUnlock(hmem)
            res = _user32.SetClipboardData(fmt, hmem)
            if not res:
                _kernel32.GlobalFree(hmem)
        return True
    except Exception:
        return False
    finally:
        _user32.CloseClipboard()


def restore_clipboard_if_unchanged(backup: ClipboardBackup, expected_seq: int) -> bool:
    """Restaure le presse-papier uniquement si l'utilisateur n'a rien copié entre-temps."""
    if not IS_WINDOWS:
        return False
    if get_clipboard_sequence() != expected_seq:
        return False
    return restore_clipboard(backup)


def get_clipboard_text() -> str:
    if not _open_clipboard_retry():
        return ""
    try:
        if not _user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return ""
        handle = _user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            _kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        _user32.CloseClipboard()


def set_clipboard_text(text: str) -> bool:
    if not IS_WINDOWS:
        return False
    encoded = (text + "\x00").encode("utf-16-le")
    if not _open_clipboard_retry():
        return False
    try:
        _user32.EmptyClipboard()
        hmem = _kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
        if not hmem:
            return False
        ptr = _kernel32.GlobalLock(hmem)
        if not ptr:
            _kernel32.GlobalFree(hmem)
            return False
        try:
            ctypes.memmove(ptr, encoded, len(encoded))
        finally:
            _kernel32.GlobalUnlock(hmem)
        res = _user32.SetClipboardData(CF_UNICODETEXT, hmem)
        if not res:
            _kernel32.GlobalFree(hmem)
            return False
        return True
    except Exception:
        return False
    finally:
        _user32.CloseClipboard()


# ─── Simulation clavier cadencée avec scan codes (SendInput) ──────────────────

_MODIFIER_VKS = (
    VK_LSHIFT,
    VK_RSHIFT,
    VK_SHIFT,
    VK_LCONTROL,
    VK_RCONTROL,
    VK_CONTROL,
    VK_LMENU,
    VK_RMENU,
    VK_MENU,
    VK_LWIN,
    VK_RWIN,
)


def _make_key_input(vk: int, keyup: bool = False) -> INPUT:
    scan = int(_user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)) if IS_WINDOWS else 0
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki.wVk = vk
    inp.u.ki.wScan = scan
    inp.u.ki.dwFlags = KEYEVENTF_KEYUP if keyup else 0
    inp.u.ki.time = 0
    inp.u.ki.dwExtraInfo = 0
    return inp


def _send_single(vk: int, keyup: bool = False) -> bool:
    inp = _make_key_input(vk, keyup=keyup)
    sent = _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    return sent == 1


def wait_modifiers_released(timeout_s: float = 0.45) -> None:
    """Attend le relâchement de TOUS les modificateurs (gauche/droite) avant SendInput."""
    if not IS_WINDOWS:
        return
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not any(_user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIER_VKS):
            return
        time.sleep(0.01)

    ups = [
        _make_key_input(vk, keyup=True)
        for vk in _MODIFIER_VKS
        if _user32.GetAsyncKeyState(vk) & 0x8000
    ]
    if ups:
        arr = (INPUT * len(ups))(*ups)
        _user32.SendInput(len(ups), arr, ctypes.sizeof(INPUT))
        time.sleep(0.02)


def send_ctrl_key(char: str) -> bool:
    """Envoie Ctrl+<lettre> en 4 événements cadencés (fiable avec Discord/Chrome/Electron).

    Retourne False si SendInput a été bloqué (ex. fenêtre Administrateur / UIPI).
    """
    if not IS_WINDOWS:
        return True
    vk = ord(char.upper())
    ok1 = _send_single(VK_LCONTROL, keyup=False)
    time.sleep(0.018)
    ok2 = _send_single(vk, keyup=False)
    time.sleep(0.022)
    ok3 = _send_single(vk, keyup=True)
    time.sleep(0.016)
    ok4 = _send_single(VK_LCONTROL, keyup=True)
    all_ok = ok1 and ok2 and ok3 and ok4
    if not all_ok:
        log.warning("SendInput Ctrl+%s bloqué/partiel (UIPI ?)", char.upper())
    return all_ok


def send_key(vk: int) -> bool:
    """Envoie un appui + relâchement cadencé de touche unique."""
    if not IS_WINDOWS:
        return True
    ok1 = _send_single(vk, keyup=False)
    time.sleep(0.016)
    ok2 = _send_single(vk, keyup=True)
    return ok1 and ok2


def get_process_pid(hwnd: int) -> int:
    if not IS_WINDOWS or not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value or 0)


def get_active_window_details(read_url: bool = False, profiles=None) -> dict[str, object]:
    """Retourne un dictionnaire complet sur la fenêtre active (pour contexte + télémétrie debug)."""
    if not IS_WINDOWS:
        return {
            "hwnd": 0,
            "pid": 0,
            "exe_name": "",
            "window_title": "",
            "url": "",
            "wm_class": "",
            "url_skipped_by_profile": False,
            "is_shell_or_taskbar": False,
        }
    hwnd = get_foreground_window()
    if not hwnd:
        return {
            "hwnd": 0,
            "pid": 0,
            "exe_name": "",
            "window_title": "",
            "url": "",
            "wm_class": "",
            "url_skipped_by_profile": False,
            "is_shell_or_taskbar": False,
        }
    title = get_window_title(hwnd)
    exe = _get_process_exe_name(hwnd)
    pid = get_process_pid(hwnd)
    url = ""
    url_skipped = False
    if read_url and is_browser_exe(exe):
        need_url = True
        if profiles:
            matched = resolve_profile(exe, title, "", profiles)
            if matched.id != "default":
                need_url = False
                url_skipped = True
        if need_url:
            url = _get_browser_url_uia(hwnd)

    exe_low = exe.lower()
    is_shell = exe_low in ("shellexperiencehost.exe", "searchhost.exe", "startmenuexperiencehost.exe") or (
        exe_low == "explorer.exe" and not title.strip()
    )
    return {
        "hwnd": hwnd,
        "pid": pid,
        "exe_name": exe,
        "window_title": title,
        "url": url,
        "wm_class": "",
        "url_skipped_by_profile": url_skipped,
        "is_shell_or_taskbar": is_shell,
    }


def get_focused_element_diagnostics() -> dict[str, object]:
    """Inspecte en détail le contrôle UIA focalisé + ses 4 ancêtres (diagnostic debug)."""
    diag: dict[str, object] = {
        "backend": "uia" if IS_WINDOWS else "none",
        "editable": False,
        "reason": "unknown",
        "chain": [],
        "win32_has_caret": False,
    }
    if not IS_WINDOWS:
        diag["reason"] = "non_windows"
        return diag

    uia = _ensure_uia()
    chain: list[dict[str, object]] = []
    if uia is not None:
        uia_mod = _uia_tls.uia_mod
        try:
            elem = uia.GetFocusedElement()
            if elem:
                walker = uia.ControlViewWalker
                curr = elem
                first_type = int(elem.CurrentControlType)
                decided = False
                for depth in range(5):
                    node_info: dict[str, object] = {"depth": depth}
                    try:
                        node_info["control_type"] = int(curr.CurrentControlType)
                    except Exception:
                        node_info["control_type"] = None
                    try:
                        node_info["name"] = str(curr.CurrentName or "")[:80]
                    except Exception:
                        node_info["name"] = ""
                    try:
                        node_info["automation_id"] = str(curr.CurrentAutomationId or "")[:60]
                    except Exception:
                        node_info["automation_id"] = ""
                    try:
                        node_info["class_name"] = str(curr.CurrentClassName or "")[:60]
                    except Exception:
                        node_info["class_name"] = ""
                    try:
                        raw_role = curr.GetCurrentPropertyValue(UIA_ARIA_ROLE_PROPERTY_ID)
                        node_info["aria_role"] = str(raw_role or "")[:40] if isinstance(raw_role, str) else ""
                    except Exception:
                        node_info["aria_role"] = ""
                    chain.append(node_info)

                    verdict = _check_single_element_editable(curr, uia_mod)
                    if verdict is not None and not decided:
                        tag = verdict[1] if depth == 0 else f"{verdict[1]}_p{depth}"
                        diag["editable"] = bool(verdict[0])
                        diag["reason"] = tag
                        decided = True
                        break

                    try:
                        curr_type = int(curr.CurrentControlType)
                    except Exception:
                        break
                    if curr_type not in (
                        UIA_CONTROL_TYPE_TEXT,
                        UIA_CONTROL_TYPE_GROUP,
                        UIA_CONTROL_TYPE_PANE,
                        UIA_CONTROL_TYPE_CUSTOM,
                    ):
                        break
                    try:
                        parent = walker.GetParentElement(curr)
                    except Exception:
                        break
                    if not parent:
                        break
                    curr = parent

                if not decided:
                    diag["editable"] = False
                    diag["reason"] = f"uia_type_{first_type}"
                diag["chain"] = chain
                return diag
        except Exception as exc:
            diag["uia_error"] = str(exc)[:140]

    try:
        hwnd = get_foreground_window()
        if hwnd:
            tid = _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
            info = GUITHREADINFO()
            info.cbSize = ctypes.sizeof(GUITHREADINFO)
            if _user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
                if info.hwndCaret:
                    diag["win32_has_caret"] = True
                    diag["editable"] = True
                    diag["reason"] = "win32_caret"
                    diag["backend"] = "win32_caret"
    except Exception:
        pass

    diag["chain"] = chain
    return diag


def get_platform_diagnostics() -> dict[str, object]:
    """Retourne les informations techniques de la plateforme Windows."""
    import platform

    uia_ok = False
    try:
        import comtypes  # noqa: F401
        uia_ok = True
    except Exception:
        pass

    return {
        "os": "windows",
        "platform": platform.platform(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
        "session_type": "win32",
        "compositor": "DWM (Windows 11/10)",
        "is_64bit": IS_64BIT,
        "dpapi_available": IS_WINDOWS,
        "uia_available": uia_ok,
        "clipboard_backend": "win32_clipboard",
        "key_backend": "win32_sendinput",
    }


def get_last_io_diagnostics() -> dict[str, str]:
    """Retourne les backends clavier/presse-papier actifs sous Windows."""
    return {
        "clipboard_backend": "win32_clipboard",
        "key_backend": "win32_sendinput",
    }


def get_wayland_hotkey_snippets(fast_hk: str, ref_hk: str, fb_hk: str) -> dict[str, str]:
    """Non applicable sous Windows (retourne un dictionnaire vide)."""
    return {}


def wait_for_clipboard_change(prev_seq: int, timeout_s: float = 0.13) -> bool:
    """Attend qu'une copie mette à jour le numéro de séquence du presse-papier."""
    if not IS_WINDOWS:
        return False
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if get_clipboard_sequence() != prev_seq:
            time.sleep(0.015)
            return True
        time.sleep(0.01)
    return False
