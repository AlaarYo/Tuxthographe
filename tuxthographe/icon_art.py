"""Génération programmatique du logo minimaliste « Tux Professeur » (silhouette Tux classique épurée, lunettes et baguette de professeur)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

DOT_COLORS: dict[str, tuple[int, int, int, int]] = {
    "ready": (34, 197, 94, 255),     # Vert émeraude
    "busy": (56, 189, 248, 255),     # Cyan
    "paused": (148, 163, 184, 255),  # Gris ardoise
    "error": (239, 68, 68, 255),     # Rouge
}

# Palette minimaliste sans dégradés lourds
BADGE_BG = (238, 242, 246, 255)      # #EEF2F6 — fond clair épuré pour contraster sur thèmes clairs & sombres
BADGE_BORDER = (51, 65, 85, 255)     # #334155
TUX_BLACK = (17, 24, 39, 255)        # #111827
TUX_WHITE = (255, 255, 255, 255)     # #FFFFFF
TUX_AMBER = (245, 158, 11, 255)      # #F59E0B (pattes)
TUX_BEAK = (249, 115, 22, 255)       # #F97316 (bec)
GLASS_TINT = (56, 189, 248, 30)      # Légère teinte translucide des verres
GLASS_FRAME = (148, 163, 184, 255)   # #94A3B8 — monture fine gris acier
POINTER_WOOD = (180, 83, 9, 255)     # #B45309 — baguette en bois
POINTER_GRIP = (69, 26, 3, 255)      # #451A03 — poignée sombre
POINTER_TIP = (248, 250, 252, 255)   # #F8FAFC — embout clair


def _cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    steps: int = 24,
) -> list[tuple[float, float]]:
    """Échantillonne une courbe de Bézier cubique en liste de points."""
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
        y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _scale_pts(pts: list[tuple[float, float]], s: int) -> list[tuple[float, float]]:
    """Met à l'échelle des coordonnées définies dans un repère 256×256."""
    k = s / 256.0
    return [(x * k, y * k) for x, y in pts]


def _alpha_circle(base: Image.Image, box: list[float], fill: tuple[int, int, int, int]) -> None:
    """Compose un cercle semi-transparent proprement via alpha_composite."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse(box, fill=fill)
    base.alpha_composite(overlay)


def _tux_body_points() -> list[tuple[float, float]]:
    """Silhouette continue en poire du Tux classique (repère 256×256)."""
    segs = [
        ((108, 36), (138, 36), (153, 58), (152, 86)),
        ((152, 86), (151, 102), (166, 122), (166, 152)),
        ((166, 152), (166, 186), (144, 206), (108, 206)),
        ((108, 206), (72, 206), (50, 186), (50, 152)),
        ((50, 152), (50, 122), (65, 102), (64, 86)),
        ((64, 86), (63, 58), (78, 36), (108, 36)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=20))
    return pts


def _tux_belly_points() -> list[tuple[float, float]]:
    """Ventre blanc en forme de poire douce (repère 256×256)."""
    segs = [
        ((108, 106), (134, 106), (150, 130), (150, 158)),
        ((150, 158), (150, 186), (132, 200), (108, 200)),
        ((108, 200), (84, 200), (66, 186), (66, 158)),
        ((66, 158), (66, 130), (82, 106), (108, 106)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=18))
    return pts


def _left_flipper_points() -> list[tuple[float, float]]:
    """Aile gauche courbée naturellement le long du corps (repère 256×256)."""
    segs = [
        ((62, 112), (44, 124), (32, 148), (38, 168)),
        ((38, 168), (42, 176), (52, 168), (58, 148)),
        ((58, 148), (62, 134), (64, 122), (62, 112)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=16))
    return pts


def _right_flipper_points() -> list[tuple[float, float]]:
    """Aile droite tendue vers la droite tenant la baguette (repère 256×256)."""
    segs = [
        ((152, 112), (170, 110), (186, 114), (190, 124)),
        ((190, 124), (193, 132), (182, 138), (156, 140)),
        ((156, 140), (152, 130), (150, 120), (152, 112)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=16))
    return pts


def _beak_points() -> list[tuple[float, float]]:
    """Bec en losange arrondi façon Tux classique (repère 256×256)."""
    segs = [
        ((108, 92), (118, 92), (128, 97), (128, 102)),
        ((128, 102), (128, 107), (116, 118), (108, 118)),
        ((108, 118), (100, 118), (88, 107), (88, 102)),
        ((88, 102), (88, 97), (98, 92), (108, 92)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=14))
    return pts


def _foot_points(cx: float, cy: float) -> list[tuple[float, float]]:
    """Patte arrondie minimaliste (repère 256×256)."""
    segs = [
        ((cx, cy - 12), (cx + 18, cy - 12), (cx + 26, cy - 2), (cx + 24, cy + 8)),
        ((cx + 24, cy + 8), (cx + 22, cy + 14), (cx + 10, cy + 14), (cx, cy + 14)),
        ((cx, cy + 14), (cx - 10, cy + 14), (cx - 22, cy + 14), (cx - 24, cy + 8)),
        ((cx - 24, cy + 8), (cx - 26, cy - 2), (cx - 18, cy - 12), (cx, cy - 12)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=12))
    return pts


def create_tux_icon(
    state: str = "ready",
    size: int = 64,
    show_status_dot: bool = True,
) -> Image.Image:
    """Génère l'icône Tux Professeur minimaliste en suréchantillonnage 4x."""
    scale = 4
    s = max(64, size * scale)
    k = s / 256.0
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # ── 1. Badge circulaire clair minimaliste ───────────────────────────────
    pad = 10 * k
    d.ellipse(
        [pad, pad, s - pad, s - pad],
        fill=BADGE_BG,
        outline=BADGE_BORDER,
        width=max(2, int(6 * k)),
    )

    # ── 2. Pattes ambre-orange ──────────────────────────────────────────────
    d.polygon(_scale_pts(_foot_points(78, 204), s), fill=TUX_AMBER)
    d.polygon(_scale_pts(_foot_points(138, 204), s), fill=TUX_AMBER)

    # ── 3. Aile gauche + Corps continu + Ventre blanc ───────────────────────
    d.polygon(_scale_pts(_left_flipper_points(), s), fill=TUX_BLACK)
    d.polygon(_scale_pts(_tux_body_points(), s), fill=TUX_BLACK)
    d.polygon(_scale_pts(_tux_belly_points(), s), fill=TUX_WHITE)

    # ── 4. Baguette de professeur (en bois, effilée, bien dans le badge) ───
    # Poignée sombre qui dépasse légèrement sous l'aile -> tige bois -> embout clair
    grip_poly = _scale_pts([(164, 144), (170, 147), (183, 124), (177, 121)], s)
    shaft_poly = _scale_pts([(177, 121), (183, 124), (205, 72), (202, 70)], s)
    tip_poly = _scale_pts([(202, 70), (205, 72), (208, 64), (205, 62)], s)
    d.polygon(grip_poly, fill=POINTER_GRIP)
    d.polygon(shaft_poly, fill=POINTER_WOOD)
    d.polygon(tip_poly, fill=POINTER_TIP)

    # ── 5. Aile droite tendue tenant la baguette ────────────────────────────
    d.polygon(_scale_pts(_right_flipper_points(), s), fill=TUX_BLACK)

    # ── 6. Yeux expressifs façon Tux classique ──────────────────────────────
    l_eye = [80 * k, 64 * k, 105 * k, 94 * k]
    r_eye = [111 * k, 66 * k, 134 * k, 94 * k]
    d.ellipse(l_eye, fill=TUX_WHITE)
    d.ellipse(r_eye, fill=TUX_WHITE)

    # Pupilles sombres légèrement tournées vers la droite (vers le tableau)
    d.ellipse([91 * k, 74 * k, 101 * k, 87 * k], fill=TUX_BLACK)
    d.ellipse([121 * k, 75 * k, 130 * k, 87 * k], fill=TUX_BLACK)
    # Petits reflets blancs nets dans les pupilles
    d.ellipse([93.5 * k, 76.5 * k, 96.5 * k, 79.5 * k], fill=TUX_WHITE)
    d.ellipse([123.5 * k, 77.5 * k, 126.5 * k, 80.5 * k], fill=TUX_WHITE)

    # ── 7. Lunettes minimalistes de professeur ──────────────────────────────
    l_glass = [73 * k, 60 * k, 107 * k, 94 * k]
    r_glass = [109 * k, 62 * k, 141 * k, 94 * k]
    _alpha_circle(img, l_glass, GLASS_TINT)
    _alpha_circle(img, r_glass, GLASS_TINT)

    d = ImageDraw.Draw(img)
    frame_w = max(2, int(4.2 * k))
    d.ellipse(l_glass, outline=GLASS_FRAME, width=frame_w)
    d.ellipse(r_glass, outline=GLASS_FRAME, width=frame_w)
    # Pont + branches fines
    d.line([(106 * k, 77 * k), (110 * k, 77 * k)], fill=GLASS_FRAME, width=frame_w)
    d.line([(65 * k, 75 * k), (73 * k, 77 * k)], fill=GLASS_FRAME, width=max(2, int(3.0 * k)))
    d.line([(141 * k, 77 * k), (149 * k, 75 * k)], fill=GLASS_FRAME, width=max(2, int(3.0 * k)))

    # ── 8. Bec orange arrondi ───────────────────────────────────────────────
    d.polygon(_scale_pts(_beak_points(), s), fill=TUX_BEAK)

    # ── 9. Pastille d'état en bas à droite ──────────────────────────────────
    if show_status_dot:
        dot_color = DOT_COLORS.get(state, DOT_COLORS["ready"])
        r = 28 * k
        cx, cy = 204 * k, 204 * k
        d.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            fill=dot_color,
            outline=BADGE_BG,
            width=max(3, int(8 * k)),
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_tux_svg() -> str:
    """Retourne le logo vectoriel SVG minimaliste « Tux Professeur »."""
    return """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Tuxthographe — Tux Professeur">
  <title>Tuxthographe — Tux Professeur</title>
  <!-- Badge circulaire clair minimaliste -->
  <circle cx="128" cy="128" r="118" fill="#EEF2F6" stroke="#334155" stroke-width="6"/>

  <!-- Pattes ambre-orange -->
  <path d="M 78 192 C 96 192 104 202 102 212 C 100 218 88 218 78 218 C 68 218 56 218 54 212 C 52 202 60 192 78 192 Z" fill="#F59E0B"/>
  <path d="M 138 192 C 156 192 164 202 162 212 C 160 218 148 218 138 218 C 128 218 116 218 114 212 C 112 202 120 192 138 192 Z" fill="#F59E0B"/>

  <!-- Aile gauche -->
  <path d="M 62 112 C 44 124 32 148 38 168 C 42 176 52 168 58 148 C 62 134 64 122 62 112 Z" fill="#111827"/>

  <!-- Silhouette continue du corps & tête -->
  <path d="M 108 36 C 138 36 153 58 152 86 C 151 102 166 122 166 152 C 166 186 144 206 108 206 C 72 206 50 186 50 152 C 50 122 65 102 64 86 C 63 58 78 36 108 36 Z" fill="#111827"/>

  <!-- Ventre blanc -->
  <path d="M 108 106 C 134 106 150 130 150 158 C 150 186 132 200 108 200 C 84 200 66 186 66 158 C 66 130 82 106 108 106 Z" fill="#FFFFFF"/>

  <!-- Baguette de professeur (en bois, effilée, pointant vers un tableau imaginaire) -->
  <polygon points="164,144 170,147 183,124 177,121" fill="#451A03"/>
  <polygon points="177,121 183,124 205,72 202,70" fill="#B45309"/>
  <polygon points="202,70 205,72 208,64 205,62" fill="#F8FAFC"/>

  <!-- Aile droite tendue tenant la baguette -->
  <path d="M 152 112 C 170 110 186 114 190 124 C 193 132 182 138 156 140 C 152 130 150 120 152 112 Z" fill="#111827"/>

  <!-- Yeux expressifs façon Tux classique -->
  <ellipse cx="92.5" cy="79" rx="12.5" ry="15" fill="#FFFFFF"/>
  <ellipse cx="122.5" cy="80" rx="11.5" ry="14" fill="#FFFFFF"/>
  <ellipse cx="96" cy="80.5" rx="5" ry="6.5" fill="#111827"/>
  <ellipse cx="125.5" cy="81" rx="4.5" ry="6" fill="#111827"/>
  <circle cx="95" cy="78" r="1.5" fill="#FFFFFF"/>
  <circle cx="125" cy="79" r="1.5" fill="#FFFFFF"/>

  <!-- Lunettes minimalistes -->
  <circle cx="90" cy="77" r="17" fill="#38BDF8" fill-opacity="0.12" stroke="#94A3B8" stroke-width="4.2"/>
  <circle cx="125" cy="78" r="16" fill="#38BDF8" fill-opacity="0.12" stroke="#94A3B8" stroke-width="4.2"/>
  <line x1="106" y1="77" x2="110" y2="77" stroke="#94A3B8" stroke-width="4.2" stroke-linecap="round"/>
  <line x1="65" y1="75" x2="73" y2="77" stroke="#94A3B8" stroke-width="3.0" stroke-linecap="round"/>
  <line x1="141" y1="77" x2="149" y2="75" stroke="#94A3B8" stroke-width="3.0" stroke-linecap="round"/>

  <!-- Bec orange arrondi -->
  <path d="M 108 92 C 118 92 128 97 128 102 C 128 107 116 118 108 118 C 100 118 88 107 88 102 C 88 97 98 92 108 92 Z" fill="#F97316"/>
</svg>
"""


def save_tux_ico(path: Path) -> Path:
    """Exporte une icône multi-résolutions `.ico` (sans pastille d'état) pour Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    base = create_tux_icon(state="ready", size=256, show_status_dot=False)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)]
    base.save(path, format="ICO", sizes=sizes)
    return path


def export_brand_assets(assets_dir: Path | None = None) -> dict[str, Path]:
    """Génère les fichiers SVG, PNG (256 & 64) et ICO du logo Tux Professeur."""
    target = assets_dir or (Path(__file__).resolve().parent.parent / "assets")
    target.mkdir(parents=True, exist_ok=True)

    svg_path = target / "tux_professor.svg"
    png_path = target / "tux_professor.png"
    tray_path = target / "tux_professor_tray64.png"
    ico_path = target / "tux_professor.ico"

    svg_path.write_text(render_tux_svg(), encoding="utf-8")
    create_tux_icon(state="ready", size=256, show_status_dot=False).save(png_path, format="PNG")
    create_tux_icon(state="ready", size=64, show_status_dot=True).save(tray_path, format="PNG")
    save_tux_ico(ico_path)

    return {
        "svg": svg_path,
        "png": png_path,
        "tray64": tray_path,
        "ico": ico_path,
    }
