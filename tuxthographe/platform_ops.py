"""Sélecteur de couche OS (Windows 11 / Linux NixOS)."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    from tuxthographe import win32_ops as _ACTIVE_OPS
else:
    from tuxthographe import linux_ops as _ACTIVE_OPS


def get_platform_ops():
    """Retourne le module d'opérations OS adapté à la plateforme courante."""
    return _ACTIVE_OPS


parse_hotkey = _ACTIVE_OPS.parse_hotkey
format_hotkey = _ACTIVE_OPS.format_hotkey
get_live_modifiers = _ACTIVE_OPS.get_live_modifiers
SingleInstanceMutex = _ACTIVE_OPS.SingleInstanceMutex
get_platform_diagnostics = _ACTIVE_OPS.get_platform_diagnostics
get_wayland_hotkey_snippets = _ACTIVE_OPS.get_wayland_hotkey_snippets

__all__ = [
    "SingleInstanceMutex",
    "format_hotkey",
    "get_live_modifiers",
    "get_platform_diagnostics",
    "get_platform_ops",
    "get_wayland_hotkey_snippets",
    "parse_hotkey",
]
