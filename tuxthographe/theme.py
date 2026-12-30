"""Système de thèmes sobre, professionnel et conforme WCAG 2.1 (Clair, Sombre, Contraste élevé)."""

from __future__ import annotations

from dataclasses import dataclass

try:
    import darkdetect  # type: ignore
except Exception:  # pragma: no cover - dépend de l'environnement
    darkdetect = None  # type: ignore[assignment]

THEME_MODES: list[tuple[str, str]] = [
    ("light", "Clair (2000s)"),
    ("system", "Système (auto)"),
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
    window_bg="#E3E1DB",
    sidebar_bg="#ECEAE4",
    surface="#ECEAE4",
    surface_alt="#E3E1DB",
    surface_hover="#DDD9D0",
    input_bg="#FFFFFF",
    border="#85837C",
    border_strong="#4A4843",
    text_primary="#111111",
    text_secondary="#33322E",
    text_muted="#4E4D48",
    text_on_accent="#FFFFFF",
    accent="#1F4E9E",
    accent_hover="#163B78",
    accent_subtle="#DCE6F7",
    accent_text="#1F4E9E",
    btn_secondary_bg="#E8E6E0",
    btn_secondary_hover="#DCD9D0",
    btn_secondary_text="#111111",
    nav_active_bg="#DCE6F7",
    nav_active_text="#123166",
    nav_inactive_text="#2B2A27",
    nav_hover_bg="#DFDDD6",
    success_text="#166534",
    success_bg="#DCFCE7",
    warning_text="#92400E",
    warning_bg="#FEF3C7",
    danger_text="#A62639",
    danger_bg="#FEE2E2",
    danger_btn_bg="#A62639",
    danger_btn_hover="#881D2D",
    danger_btn_text="#FFFFFF",
    diff_del_bg="#FEE2E2",
    diff_del_fg="#991B1B",
    diff_ins_bg="#DCFCE7",
    diff_ins_fg="#14532D",
    diff_eq_fg="#111111",
    badge_cloud_bg="#DCE6F7",
    badge_cloud_fg="#123166",
    badge_local_bg="#DCFCE7",
    badge_local_fg="#14532D",
    badge_classic_bg="#FEF3C7",
    badge_classic_fg="#78350F",
    badge_offline_bg="#DCD9D0",
    badge_offline_fg="#1E293B",
    focus_ring="#1F4E9E",
    toast_styles={
        "working": ("#1F4E9E", "#EFF6FF", "#93C5FD", "#123166"),
        "success": ("#166534", "#F0FDF4", "#86EFAC", "#14532D"),
        "info": ("#33322E", "#FCFBF7", "#85837C", "#111111"),
        "warning": ("#92400E", "#FFFBEB", "#FCD34D", "#78350F"),
        "error": ("#A62639", "#FEF2F2", "#FCA5A5", "#7F1D1D"),
    },
)

DARK_PALETTE = ThemePalette(
    name="dark",
    is_light=False,
    border_width=1,
    window_bg="#16171A",
    sidebar_bg="#1C1E22",
    surface="#23262B",
    surface_alt="#18191C",
    surface_hover="#2A2E35",
    input_bg="#101114",
    border="#343842",
    border_strong="#454A57",
    text_primary="#F3F4F6",
    text_secondary="#C6CAD4",
    text_muted="#969BA8",
    text_on_accent="#FFFFFF",
    accent="#2E67CE",
    accent_hover="#2658B3",
    accent_subtle="#192742",
    accent_text="#7FAEF8",
    btn_secondary_bg="#2A2E35",
    btn_secondary_hover="#363B45",
    btn_secondary_text="#F3F4F6",
    nav_active_bg="#192742",
    nav_active_text="#F3F4F6",
    nav_inactive_text="#C6CAD4",
    nav_hover_bg="#23262B",
    success_text="#34D399",
    success_bg="#0F291E",
    warning_text="#FBBF24",
    warning_bg="#2D210B",
    danger_text="#FDA4AF",
    danger_bg="#3A161C",
    danger_btn_bg="#B91C1C",
    danger_btn_hover="#991B1B",
    danger_btn_text="#FFFFFF",
    diff_del_bg="#3A161C",
    diff_del_fg="#FDA4AF",
    diff_ins_bg="#102E20",
    diff_ins_fg="#86EFAC",
    diff_eq_fg="#F3F4F6",
    badge_cloud_bg="#192742",
    badge_cloud_fg="#BFDBFE",
    badge_local_bg="#0F291E",
    badge_local_fg="#86EFAC",
    badge_classic_bg="#2D210B",
    badge_classic_fg="#FDE68A",
    badge_offline_bg="#2A2E35",
    badge_offline_fg="#E5E7EB",
    focus_ring="#7FAEF8",
    toast_styles={
        "working": ("#7FAEF8", "#192742", "#2E67CE", "#EFF6FF"),
        "success": ("#34D399", "#0F291E", "#22C55E", "#F0FDF4"),
        "info": ("#C6CAD4", "#23262B", "#454A57", "#F3F4F6"),
        "warning": ("#FBBF24", "#2D210B", "#D97706", "#FEF3C7"),
        "error": ("#FDA4AF", "#3A161C", "#DC2626", "#FEE2E2"),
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
    return "light"


def resolve_theme_palette(theme_mode: str = "light") -> ThemePalette:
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
            if is_dark is True:
                return DARK_PALETTE
    except Exception:
        pass
    return LIGHT_PALETTE
