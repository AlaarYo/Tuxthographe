"""Système de thèmes sobre, professionnel et conforme WCAG 2.1 (Clair, Sombre, Contraste élevé)."""

from __future__ import annotations

from dataclasses import dataclass

try:
    import darkdetect  # type: ignore
except Exception:  # pragma: no cover - dépend de l'environnement
    darkdetect = None  # type: ignore[assignment]

THEME_MODES: list[tuple[str, str]] = [
    ("system", "Système (auto)"),
    ("light", "Clair"),
    ("dark", "Sombre"),
    ("high_contrast", "Contraste élevé"),
]

VALID_THEME_MODES = frozenset(k for k, _ in THEME_MODES)

UI_SCALE_CHOICES: list[tuple[float, str]] = [
    (0.9, "90 % (Compact)"),
    (1.0, "100 % (Standard)"),
    (1.15, "115 % (Grand)"),
    (1.3, "130 % (Très grand)"),
]

TOAST_DURATION_CHOICES: list[tuple[float, str]] = [
    (1.0, "Standard"),
    (1.75, "Étendue (1,75×)"),
    (2.5, "Longue (2,5×)"),
]


def _parse_hex(hex_color: str) -> tuple[float, float, float]:
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        raise ValueError(f"Couleur hexadécimale invalide : {hex_color!r}")
    r = int(raw[0:2], 16) / 255.0
    g = int(raw[2:4], 16) / 255.0
    b = int(raw[4:6], 16) / 255.0
    return (r, g, b)


def _linearize(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """Calcule la luminance relative WCAG 2.1 d'une couleur hexadécimale."""
    r, g, b = _parse_hex(hex_color)
    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Calcule le ratio de contraste WCAG 2.1 (de 1.0 à 21.0)."""
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


@dataclass(frozen=True)
class ThemePalette:
    """Palette de tokens sémantiques pour l'interface CustomTkinter et Tkinter."""

    name: str
    is_light: bool
    border_width: int

    window_bg: str
    sidebar_bg: str
    surface: str
    surface_alt: str
    surface_hover: str
    input_bg: str
    border: str
    border_strong: str

    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_accent: str

    accent: str
    accent_hover: str
    accent_subtle: str
    accent_text: str

    btn_secondary_bg: str
    btn_secondary_hover: str
    btn_secondary_text: str

    nav_active_bg: str
    nav_active_text: str
    nav_inactive_text: str
    nav_hover_bg: str

    success_text: str
    success_bg: str
    warning_text: str
    warning_bg: str
    danger_text: str
    danger_bg: str

    danger_btn_bg: str
    danger_btn_hover: str
    danger_btn_text: str

    diff_del_bg: str
    diff_del_fg: str
    diff_ins_bg: str
    diff_ins_fg: str
    diff_eq_fg: str

    badge_cloud_bg: str
    badge_cloud_fg: str
    badge_local_bg: str
    badge_local_fg: str
    badge_classic_bg: str
    badge_classic_fg: str
    badge_offline_bg: str
    badge_offline_fg: str

    focus_ring: str
    toast_styles: dict[str, tuple[str, str, str, str]]  # kind -> (accent, bg, border, fg)


LIGHT_PALETTE = ThemePalette(
    name="light",
    is_light=True,
    border_width=1,
    window_bg="#F4F5F7",
    sidebar_bg="#EAECEF",
    surface="#FFFFFF",
    surface_alt="#F8F9FB",
    surface_hover="#E2E8F0",
    input_bg="#FFFFFF",
    border="#CBD5E1",
    border_strong="#94A3B8",
    text_primary="#111827",
    text_secondary="#334155",
    text_muted="#475569",
    text_on_accent="#FFFFFF",
    accent="#1D4ED8",
    accent_hover="#1E40AF",
    accent_subtle="#DBEAFE",
    accent_text="#1D4ED8",
    btn_secondary_bg="#E2E8F0",
    btn_secondary_hover="#CBD5E1",
    btn_secondary_text="#0F172A",
    nav_active_bg="#DBEAFE",
    nav_active_text="#1E3A8A",
    nav_inactive_text="#334155",
    nav_hover_bg="#DCE1E8",
    success_text="#15803D",
    success_bg="#DCFCE7",
    warning_text="#92400E",
    warning_bg="#FEF3C7",
    danger_text="#B91C1C",
    danger_bg="#FEE2E2",
    danger_btn_bg="#B91C1C",
    danger_btn_hover="#991B1B",
    danger_btn_text="#FFFFFF",
    diff_del_bg="#FEE2E2",
    diff_del_fg="#991B1B",
    diff_ins_bg="#DCFCE7",
    diff_ins_fg="#166534",
    diff_eq_fg="#111827",
    badge_cloud_bg="#DBEAFE",
    badge_cloud_fg="#1E3A8A",
    badge_local_bg="#DCFCE7",
    badge_local_fg="#14532D",
    badge_classic_bg="#FEF3C7",
    badge_classic_fg="#78350F",
    badge_offline_bg="#E2E8F0",
    badge_offline_fg="#1E293B",
    focus_ring="#1D4ED8",
    toast_styles={
        "working": ("#1D4ED8", "#EFF6FF", "#93C5FD", "#1E3A8A"),
        "success": ("#15803D", "#F0FDF4", "#86EFAC", "#14532D"),
        "info": ("#334155", "#FFFFFF", "#94A3B8", "#0F172A"),
        "warning": ("#92400E", "#FFFBEB", "#FCD34D", "#78350F"),
        "error": ("#B91C1C", "#FEF2F2", "#FCA5A5", "#7F1D1D"),
    },
)

DARK_PALETTE = ThemePalette(
    name="dark",
    is_light=False,
    border_width=1,
    window_bg="#121417",
    sidebar_bg="#171A1F",
    surface="#1C2026",
    surface_alt="#15181D",
    surface_hover="#262C36",
    input_bg="#111418",
    border="#2C323C",
    border_strong="#475569",
    text_primary="#F1F5F9",
    text_secondary="#CBD5E1",
    text_muted="#94A3B8",
    text_on_accent="#FFFFFF",
    accent="#2563EB",
    accent_hover="#1D4ED8",
    accent_subtle="#172554",
    accent_text="#93C5FD",
    btn_secondary_bg="#262C36",
    btn_secondary_hover="#343C4A",
    btn_secondary_text="#F1F5F9",
    nav_active_bg="#1E3A5F",
    nav_active_text="#F1F5F9",
    nav_inactive_text="#CBD5E1",
    nav_hover_bg="#222730",
    success_text="#4ADE80",
    success_bg="#0F291A",
    warning_text="#FCD34D",
    warning_bg="#332205",
    danger_text="#FCA5A5",
    danger_bg="#3A1216",
    danger_btn_bg="#B91C1C",
    danger_btn_hover="#991B1B",
    danger_btn_text="#FFFFFF",
    diff_del_bg="#451218",
    diff_del_fg="#FECACA",
    diff_ins_bg="#0E3220",
    diff_ins_fg="#BBF7D0",
    diff_eq_fg="#F1F5F9",
    badge_cloud_bg="#172554",
    badge_cloud_fg="#BFDBFE",
    badge_local_bg="#0F291A",
    badge_local_fg="#86EFAC",
    badge_classic_bg="#332205",
    badge_classic_fg="#FDE68A",
    badge_offline_bg="#262C36",
    badge_offline_fg="#E2E8F0",
    focus_ring="#60A5FA",
    toast_styles={
        "working": ("#93C5FD", "#172554", "#3B82F6", "#EFF6FF"),
        "success": ("#4ADE80", "#0F291A", "#22C55E", "#F0FDF4"),
        "info": ("#CBD5E1", "#1C2026", "#475569", "#F1F5F9"),
        "warning": ("#FCD34D", "#332205", "#D97706", "#FEF3C7"),
        "error": ("#FCA5A5", "#3A1216", "#DC2626", "#FEE2E2"),
    },
)

HIGH_CONTRAST_PALETTE = ThemePalette(
    name="high_contrast",
    is_light=False,
    border_width=2,
    window_bg="#000000",
    sidebar_bg="#0A0A0A",
    surface="#0F0F0F",
    surface_alt="#000000",
    surface_hover="#1F1F23",
    input_bg="#000000",
    border="#E4E4E7",
    border_strong="#FFFFFF",
    text_primary="#FFFFFF",
    text_secondary="#F4F4F5",
    text_muted="#D4D4D8",
    text_on_accent="#000000",
    accent="#93C5FD",
    accent_hover="#BFDBFE",
    accent_subtle="#172554",
    accent_text="#93C5FD",
    btn_secondary_bg="#1F1F23",
    btn_secondary_hover="#32323A",
    btn_secondary_text="#FFFFFF",
    nav_active_bg="#172554",
    nav_active_text="#FFFFFF",
    nav_inactive_text="#F4F4F5",
    nav_hover_bg="#1F1F23",
    success_text="#86EFAC",
    success_bg="#052E16",
    warning_text="#FDE047",
    warning_bg="#422006",
    danger_text="#FCA5A5",
    danger_bg="#450A0A",
    danger_btn_bg="#FCA5A5",
    danger_btn_hover="#FECACA",
    danger_btn_text="#000000",
    diff_del_bg="#5C0B0B",
    diff_del_fg="#FFFFFF",
    diff_ins_bg="#064E29",
    diff_ins_fg="#FFFFFF",
    diff_eq_fg="#FFFFFF",
    badge_cloud_bg="#0A193A",
    badge_cloud_fg="#FFFFFF",
    badge_local_bg="#052E16",
    badge_local_fg="#FFFFFF",
    badge_classic_bg="#422006",
    badge_classic_fg="#FFFFFF",
    badge_offline_bg="#1F1F23",
    badge_offline_fg="#FFFFFF",
    focus_ring="#FDE047",
    toast_styles={
        "working": ("#93C5FD", "#0A0A0A", "#93C5FD", "#FFFFFF"),
        "success": ("#86EFAC", "#052E16", "#86EFAC", "#FFFFFF"),
        "info": ("#FFFFFF", "#0A0A0A", "#FFFFFF", "#FFFFFF"),
        "warning": ("#FDE047", "#422006", "#FDE047", "#FFFFFF"),
        "error": ("#FCA5A5", "#450A0A", "#FCA5A5", "#FFFFFF"),
    },
)

ALL_PALETTES: dict[str, ThemePalette] = {
    "light": LIGHT_PALETTE,
    "dark": DARK_PALETTE,
    "high_contrast": HIGH_CONTRAST_PALETTE,
}


def normalize_theme_mode(theme_mode: str) -> str:
    raw = (theme_mode or "").strip().lower()
    if raw in VALID_THEME_MODES:
        return raw
    return "system"


def resolve_theme_palette(theme_mode: str = "system") -> ThemePalette:
    """Résout le mode de thème (incluant `system` via darkdetect) en ThemePalette."""
    mode = normalize_theme_mode(theme_mode)
    if mode == "light":
        return LIGHT_PALETTE
    if mode == "dark":
        return DARK_PALETTE
    if mode == "high_contrast":
        return HIGH_CONTRAST_PALETTE

    # mode == "system"
    try:
        if darkdetect is not None:
            is_dark = darkdetect.isDark()
            if is_dark is False:
                return LIGHT_PALETTE
    except Exception:
        pass
    return DARK_PALETTE
