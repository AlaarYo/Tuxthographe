"""Notification flottante discrète, non interactive et qui ne vole jamais le focus (Windows & Linux)."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from ctypes import wintypes

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = wintypes.HWND(-1) if sys.platform == "win32" else None

_TOAST_FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"


def _apply_no_activate_clickthrough(widget: tk.Toplevel) -> None:
    """Empêche le wrapper top-level du toast de prendre le focus ou d'intercepter les clics."""
    if sys.platform != "win32":
        try:
            widget.wm_attributes("-type", "notification")
        except Exception:
            pass
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        get_parent = user32.GetParent
        get_parent.argtypes = [wintypes.HWND]
        get_parent.restype = wintypes.HWND

        get_window_long = (
            user32.GetWindowLongPtrW
            if ctypes.sizeof(ctypes.c_void_p) == 8
            else user32.GetWindowLongW
        )
        set_window_long = (
            user32.SetWindowLongPtrW
            if ctypes.sizeof(ctypes.c_void_p) == 8
            else user32.SetWindowLongW
        )
        get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_window_long.restype = ctypes.c_ssize_t
        set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_window_long.restype = ctypes.c_ssize_t

        set_window_pos = user32.SetWindowPos
        set_window_pos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        set_window_pos.restype = wintypes.BOOL

        hwnd = wintypes.HWND(widget.winfo_id())
        parent = get_parent(hwnd)
        target = parent if parent else hwnd

        extra = WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_TOPMOST
        style = get_window_long(target, GWL_EXSTYLE)
        set_window_long(target, GWL_EXSTYLE, style | extra)
        set_window_pos(
            target,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
    except Exception:
        pass


def _get_work_area(master: tk.Misc | None = None) -> tuple[int, int, int, int]:
    """Retourne la zone de travail de l'écran principal en évitant la barre des tâches."""
    if sys.platform != "win32":
        if master is not None:
            try:
                return (0, 0, int(master.winfo_screenwidth()), max(480, int(master.winfo_screenheight()) - 48))
            except Exception:
                pass
        return (0, 0, 1280, 720)
    left, top, right, bottom = 0, 0, 1280, 720
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        rect = wintypes.RECT()
        if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom

        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        tray_hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        if tray_hwnd:
            trect = wintypes.RECT()
            if user32.GetWindowRect(tray_hwnd, ctypes.byref(trect)):
                if trect.top > top and trect.top < bottom and (trect.bottom - trect.top) < 160:
                    bottom = min(bottom, trect.top)
    except Exception:
        pass
    return (left, top, right, bottom)


class StatusToast:
    """Bulle d'état purement informative en bas à droite de l'écran."""

    COLORS = {
        "working": ("#38BDF8", "#0F172A", "#1E3A5F"),  # cyan accent
        "success": ("#22C55E", "#101614", "#1F4D36"),  # green accent
        "info": ("#A1A1AA", "#18181B", "#3F3F46"),     # neutral
        "warning": ("#F59E0B", "#1A1610", "#6B4F14"),  # amber
        "error": ("#EF4444", "#1C1214", "#6B242B"),    # red
    }

    def __init__(self, master: tk.Misc) -> None:
        self._master = master
        self._after_id: str | None = None
        self._win = tk.Toplevel(master)
        self._win.withdraw()
        self._win.overrideredirect(True)
        self._win.attributes("-topmost", True)
        try:
            self._win.attributes("-alpha", 0.95)
        except Exception:
            pass

        self._border = tk.Frame(self._win, bg="#3F3F46", bd=0, highlightthickness=0)
        self._border.pack(fill="both", expand=True)

        self._inner = tk.Frame(self._border, bg="#18181B", padx=14, pady=9)
        self._inner.pack(fill="both", expand=True, padx=1, pady=1)

        self._dot = tk.Label(
            self._inner,
            text="●",
            font=(_TOAST_FONT, 10, "bold"),
            fg="#22C55E",
            bg="#18181B",
        )
        self._dot.pack(side="left", padx=(0, 8))

        self._label = tk.Label(
            self._inner,
            text="",
            font=(_TOAST_FONT, 10),
            fg="#F4F4F5",
            bg="#18181B",
            justify="left",
            wraplength=340,
        )
        self._label.pack(side="left")

        self._win.update_idletasks()
        _apply_no_activate_clickthrough(self._win)

    def show(self, message: str, kind: str = "info", duration_ms: int | None = None) -> None:
        if self._after_id is not None:
            try:
                self._master.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

        accent, bg, border = self.COLORS.get(kind, self.COLORS["info"])
        self._win.withdraw()
        self._win.geometry("")
        self._label.configure(text=message, bg=bg)
        self._dot.configure(fg=accent, bg=bg)
        self._inner.configure(bg=bg)
        self._border.configure(bg=border)
        self._win.update_idletasks()

        left, top, right, bottom = _get_work_area(self._master)
        max_w = max(220, right - left - 36)
        req_w = self._dot.winfo_reqwidth() + self._label.winfo_reqwidth() + 8 + 28 + 2
        req_h = max(self._dot.winfo_reqheight(), self._label.winfo_reqheight()) + 18 + 2
        width = max(190, min(max(self._inner.winfo_reqwidth() + 2, req_w), max_w))
        height = max(40, max(self._inner.winfo_reqheight() + 2, req_h))
        x = max(left + 12, right - width - 20)
        y = max(top + 12, bottom - height - 18)
        self._win.geometry(f"{width}x{height}+{x}+{y}")

        _apply_no_activate_clickthrough(self._win)
        self._win.deiconify()
        self._win.lift()
        self._win.update_idletasks()

        if duration_ms is None:
            if kind == "working":
                duration_ms = 0
            elif kind in ("error", "warning"):
                duration_ms = 4000
            else:
                duration_ms = 2200

        if duration_ms > 0:
            self._after_id = self._master.after(duration_ms, self.hide)

    def hide(self) -> None:
        if self._after_id is not None:
            try:
                self._master.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        try:
            self._win.withdraw()
        except Exception:
            pass

    def destroy(self) -> None:
        self.hide()
        try:
            self._win.destroy()
        except Exception:
            pass
