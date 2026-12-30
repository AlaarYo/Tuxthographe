"""Package UI modulaire de Tuxthographe v0.5 (Mode Simple/Avancé, Accessibilité WCAG & Tutoriel)."""

from __future__ import annotations

from tuxthographe.ui.app import ADVANCED_NAV_ITEMS, SIMPLE_NAV_ITEMS, TuxthographeApp
from tuxthographe.ui.helpers import (
    EngineBadgeInfo,
    checkbox_colors,
    compute_engine_badge,
    detect_provider_from_key,
    format_hotkey_fr,
    install_focus_rings,
    option_menu_colors,
    parse_dictionary_text,
    render_diff_into_textbox,
    safe_open_path,
    segmented_button_colors,
    switch_colors,
)

__all__ = [
    "ADVANCED_NAV_ITEMS",
    "EngineBadgeInfo",
    "SIMPLE_NAV_ITEMS",
    "TuxthographeApp",
    "checkbox_colors",
    "compute_engine_badge",
    "detect_provider_from_key",
    "format_hotkey_fr",
    "install_focus_rings",
    "option_menu_colors",
    "parse_dictionary_text",
    "render_diff_into_textbox",
    "safe_open_path",
    "segmented_button_colors",
    "switch_colors",
]
