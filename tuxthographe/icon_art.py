"""Génération programmatique du logo « Tux Professeur » (fond transparent, lunettes noires, volume doux façon Tux classique et baguette de professeur)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

DOT_COLORS: dict[str, tuple[int, int, int, int]] = {
    "ready": (34, 197, 94, 255),     # Vert émeraude
    "busy": (56, 189, 248, 255),     # Cyan
    "paused": (148, 163, 184, 255),  # Gris ardoise
    "error": (239, 68, 68, 255),     # Rouge
}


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


def _poly_mask(size: tuple[int, int], pts: list[tuple[float, float]]) -> Image.Image:
    """Crée un masque alpha lissé à partir d'un polygone."""
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    return mask


def _ellipse_mask(size: tuple[int, int], box: list[float]) -> Image.Image:
    """Crée un masque alpha à partir d'une ellipse."""
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    return mask


def _composite_masked_blur(
    base: Image.Image,
    clip_mask: Image.Image,
    color: tuple[int, int, int, int],
    shape_fn,
    blur_radius: float,
) -> None:
    """Dessine une forme floutée (reflet ou ombre douce) découpée par clip_mask."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    shape_fn(od, color)
    if blur_radius > 0:
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    # Découpe proprement par le masque de la forme parente
    r, g, b, a = overlay.split()
    clipped_a = ImageChops.darker(a, clip_mask)
    overlay = Image.merge("RGBA", (r, g, b, clipped_a))
    base.alpha_composite(overlay)


def _alpha_ellipse(base: Image.Image, box: list[float], fill: tuple[int, int, int, int]) -> None:
    """Compose une ellipse semi-transparente proprement."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).ellipse(box, fill=fill)
    base.alpha_composite(overlay)


# ── Géométrie Tux classique (repère 256×256, fond transparent) ───────────────

def _tux_body_points() -> list[tuple[float, float]]:
    segs = [
        ((106, 20), (140, 20), (156, 44), (155, 78)),
        ((155, 78), (154, 98), (172, 122), (172, 158)),
        ((172, 158), (172, 196), (146, 218), (106, 218)),
        ((106, 218), (66, 218), (40, 196), (40, 158)),
        ((40, 158), (40, 122), (58, 98), (57, 78)),
        ((57, 78), (56, 44), (72, 20), (106, 20)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=22))
    return pts


def _tux_belly_points() -> list[tuple[float, float]]:
    segs = [
        ((106, 98), (138, 98), (155, 126), (155, 160)),
        ((155, 160), (155, 192), (134, 210), (106, 210)),
        ((106, 210), (78, 210), (57, 192), (57, 160)),
        ((57, 160), (57, 126), (74, 98), (106, 98)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=20))
    return pts


def _left_flipper_points() -> list[tuple[float, float]]:
    segs = [
        ((54, 110), (32, 126), (14, 156), (22, 178)),
        ((22, 178), (27, 188), (40, 178), (48, 154)),
        ((48, 154), (53, 138), (56, 122), (54, 110)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=18))
    return pts


def _right_flipper_points() -> list[tuple[float, float]]:
    segs = [
        ((156, 112), (176, 108), (198, 112), (202, 123)),
        ((202, 123), (205, 133), (192, 141), (162, 144)),
        ((162, 144), (156, 132), (154, 122), (156, 112)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=18))
    return pts


def _beak_points() -> list[tuple[float, float]]:
    segs = [
        ((106, 84), (118, 84), (130, 91), (130, 97)),
        ((130, 97), (130, 103), (116, 116), (106, 116)),
        ((106, 116), (96, 116), (82, 103), (82, 97)),
        ((82, 97), (82, 91), (94, 84), (106, 84)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=16))
    return pts


def _foot_points(cx: float, cy: float) -> list[tuple[float, float]]:
    segs = [
        ((cx, cy - 15), (cx + 22, cy - 15), (cx + 32, cy - 3), (cx + 30, cy + 10)),
        ((cx + 30, cy + 10), (cx + 28, cy + 17), (cx + 12, cy + 18), (cx, cy + 18)),
        ((cx, cy + 18), (cx - 12, cy + 18), (cx - 28, cy + 17), (cx - 30, cy + 10)),
        ((cx - 30, cy + 10), (cx - 32, cy - 3), (cx - 22, cy - 15), (cx, cy - 15)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=14))
    return pts


def create_tux_icon(
    state: str = "ready",
    size: int = 64,
    show_status_dot: bool = True,
) -> Image.Image:
    """Génère l'icône Tux Professeur sur fond transparent avec lunettes noires et rendu doux."""
    scale = 4
    s = max(64, size * scale)
    k = s / 256.0
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # ── 1. Ombre douce au sol sous les pattes ───────────────────────────────
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        [24 * k, 218 * k, 188 * k, 242 * k],
        fill=(15, 23, 42, 52),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=5.5 * k))
    img.alpha_composite(shadow)

    # ── 2. Aile gauche + Corps continu avec volume doux ─────────────────────
    d = ImageDraw.Draw(img)
    l_flip_pts = _scale_pts(_left_flipper_points(), s)
    d.polygon(l_flip_pts, fill=(11, 15, 25, 255))
    _composite_masked_blur(
        img,
        _poly_mask((s, s), l_flip_pts),
        (255, 255, 255, 48),
        lambda od, c: od.ellipse([18 * k, 128 * k, 44 * k, 174 * k], fill=c),
        blur_radius=3.5 * k,
    )

    body_pts = _scale_pts(_tux_body_points(), s)
    d = ImageDraw.Draw(img)
    d.polygon(body_pts, fill=(11, 15, 25, 255))
    body_mask = _poly_mask((s, s), body_pts)
    # Reflet doux sur le sommet du crâne (façon Tux classique, plus discret)
    _composite_masked_blur(
        img,
        body_mask,
        (255, 255, 255, 58),
        lambda od, c: od.ellipse([70 * k, 24 * k, 142 * k, 56 * k], fill=c),
        blur_radius=6.0 * k,
    )
    # Léger reflet latéral sur les flancs
    _composite_masked_blur(
        img,
        body_mask,
        (148, 163, 184, 34),
        lambda od, c: od.ellipse([40 * k, 130 * k, 64 * k, 196 * k], fill=c),
        blur_radius=4.5 * k,
    )

    # ── 3. Ventre blanc avec ombrage doux de volume ─────────────────────────
    belly_pts = _scale_pts(_tux_belly_points(), s)
    d = ImageDraw.Draw(img)
    d.polygon(belly_pts, fill=(248, 250, 252, 255))
    belly_mask = _poly_mask((s, s), belly_pts)
    # Ombre douce sur le bas et le pourtour du ventre pour le relief 3D
    _composite_masked_blur(
        img,
        belly_mask,
        (148, 163, 184, 45),
        lambda od, c: od.ellipse([54 * k, 168 * k, 158 * k, 224 * k], fill=c),
        blur_radius=8.0 * k,
    )
    _composite_masked_blur(
        img,
        belly_mask,
        (255, 255, 255, 220),
        lambda od, c: od.ellipse([72 * k, 112 * k, 140 * k, 186 * k], fill=c),
        blur_radius=7.0 * k,
    )

    # ── 4. Pattes ambre-or avec relief doux ─────────────────────────────────
    for fx in (72.0, 140.0):
        f_pts = _scale_pts(_foot_points(fx, 214.0), s)
        d = ImageDraw.Draw(img)
        d.polygon(f_pts, fill=(234, 150, 12, 255))
        f_mask = _poly_mask((s, s), f_pts)
        # Ombre douce en bas de la patte
        _composite_masked_blur(
            img,
            f_mask,
            (161, 98, 7, 110),
            lambda od, c, x=fx: od.ellipse([(x - 32) * k, 218 * k, (x + 32) * k, 236 * k], fill=c),
            blur_radius=3.5 * k,
        )
        # Reflet doux sur le dessus de la patte
        _composite_masked_blur(
            img,
            f_mask,
            (254, 240, 138, 125),
            lambda od, c, x=fx: od.ellipse([(x - 20) * k, 200 * k, (x + 18) * k, 216 * k], fill=c),
            blur_radius=3.0 * k,
        )

    # ── 5. Baguette de professeur (bois réaliste doux, pointant haut-droite) ─
    d = ImageDraw.Draw(img)
    grip_poly = _scale_pts([(174, 148), (181, 152), (195, 125), (188, 121)], s)
    shaft_poly = _scale_pts([(188, 121), (195, 125), (235, 48), (231, 46)], s)
    shaft_hi = _scale_pts([(189, 121), (191, 122), (232, 47), (231, 46)], s)
    tip_poly = _scale_pts([(231, 46), (235, 48), (238, 41), (235, 39)], s)
    d.polygon(grip_poly, fill=(58, 28, 12, 255))
    d.polygon(shaft_poly, fill=(168, 82, 18, 255))
    d.polygon(shaft_hi, fill=(217, 119, 6, 255))
    d.polygon(tip_poly, fill=(241, 245, 249, 255))

    # ── 6. Aile droite tendue tenant la baguette ────────────────────────────
    r_flip_pts = _scale_pts(_right_flipper_points(), s)
    d.polygon(r_flip_pts, fill=(11, 15, 25, 255))
    _composite_masked_blur(
        img,
        _poly_mask((s, s), r_flip_pts),
        (255, 255, 255, 46),
        lambda od, c: od.ellipse([162 * k, 110 * k, 198 * k, 126 * k], fill=c),
        blur_radius=3.0 * k,
    )

    # ── 7. Yeux expressifs façon Tux classique ──────────────────────────────
    d = ImageDraw.Draw(img)
    l_eye = [75 * k, 49 * k, 104 * k, 82 * k]
    r_eye = [109 * k, 51 * k, 137 * k, 82 * k]
    d.ellipse(l_eye, fill=(255, 255, 255, 255))
    d.ellipse(r_eye, fill=(255, 255, 255, 255))

    # Ombre douce sur le bas des yeux pour le relief
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), l_eye),
        (148, 163, 184, 95),
        lambda od, c: od.ellipse([73 * k, 74 * k, 107 * k, 92 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), r_eye),
        (148, 163, 184, 95),
        lambda od, c: od.ellipse([105 * k, 74 * k, 138 * k, 92 * k], fill=c),
        blur_radius=2.5 * k,
    )

    # Pupilles noires brillantes légèrement tournées vers la baguette
    d = ImageDraw.Draw(img)
    d.ellipse([90 * k, 63 * k, 101 * k, 78 * k], fill=(10, 14, 22, 255))
    d.ellipse([119 * k, 64 * k, 129 * k, 78 * k], fill=(10, 14, 22, 255))
    d.ellipse([92.5 * k, 65.5 * k, 96.5 * k, 70 * k], fill=(255, 255, 255, 255))
    d.ellipse([121.5 * k, 66.5 * k, 125.5 * k, 71 * k], fill=(255, 255, 255, 255))

    # ── 8. Lunettes noires minimalistes (avec léger liseré pour rester nettes) ─
    l_glass = [69 * k, 46 * k, 106 * k, 83 * k]
    r_glass = [108 * k, 48 * k, 143 * k, 83 * k]
    _alpha_ellipse(img, l_glass, (56, 189, 248, 22))
    _alpha_ellipse(img, r_glass, (56, 189, 248, 22))

    # Reflet oblique discret sur chaque verre
    glare = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glare)
    gd.line([(77 * k, 54 * k), (84 * k, 61 * k)], fill=(255, 255, 255, 115), width=max(1, int(2.6 * k)))
    gd.line([(116 * k, 56 * k), (123 * k, 63 * k)], fill=(255, 255, 255, 115), width=max(1, int(2.6 * k)))
    img.alpha_composite(glare)

    d = ImageDraw.Draw(img)
    rim_w = max(2, int(4.6 * k))
    # Fin liseré gris acier sous-jacent pour détacher la monture noire sur la tête noire
    edge_color = (71, 85, 105, 220)
    black_frame = (8, 10, 15, 255)
    d.ellipse(l_glass, outline=edge_color, width=max(3, int(6.2 * k)))
    d.ellipse(r_glass, outline=edge_color, width=max(3, int(6.2 * k)))
    d.ellipse(l_glass, outline=black_frame, width=rim_w)
    d.ellipse(r_glass, outline=black_frame, width=rim_w)

    # Pont + branches noires
    d.line([(105 * k, 65 * k), (109 * k, 65 * k)], fill=edge_color, width=max(3, int(6.0 * k)))
    d.line([(105 * k, 65 * k), (109 * k, 65 * k)], fill=black_frame, width=rim_w)
    d.line([(56 * k, 62 * k), (69 * k, 65 * k)], fill=edge_color, width=max(2, int(4.6 * k)))
    d.line([(56 * k, 62 * k), (69 * k, 65 * k)], fill=black_frame, width=max(2, int(3.2 * k)))
    d.line([(143 * k, 65 * k), (155 * k, 62 * k)], fill=edge_color, width=max(2, int(4.6 * k)))
    d.line([(143 * k, 65 * k), (155 * k, 62 * k)], fill=black_frame, width=max(2, int(3.2 * k)))

    # ── 9. Bec ambre-orange arrondi avec volume doux ────────────────────────
    beak_pts = _scale_pts(_beak_points(), s)
    d.polygon(beak_pts, fill=(245, 130, 15, 255))
    beak_mask = _poly_mask((s, s), beak_pts)
    _composite_masked_blur(
        img,
        beak_mask,
        (254, 240, 138, 130),
        lambda od, c: od.ellipse([90 * k, 83 * k, 122 * k, 96 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        beak_mask,
        (194, 65, 12, 100),
        lambda od, c: od.ellipse([84 * k, 102 * k, 128 * k, 120 * k], fill=c),
        blur_radius=3.0 * k,
    )

    # ── 10. Pastille d'état en bas à droite ─────────────────────────────────
    if show_status_dot:
        dot_color = DOT_COLORS.get(state, DOT_COLORS["ready"])
        r = 28 * k
        cx, cy = 208 * k, 208 * k
        d = ImageDraw.Draw(img)
        d.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            fill=dot_color,
            outline=(255, 255, 255, 240),
            width=max(3, int(7 * k)),
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_tux_svg() -> str:
    """Retourne le logo vectoriel SVG « Tux Professeur » sur fond transparent avec lunettes noires."""
    return """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Tuxthographe — Tux Professeur">
  <title>Tuxthographe — Tux Professeur</title>
  <defs>
    <radialGradient id="headSheen" cx="50%" cy="22%" r="45%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="bellyShade" cx="50%" cy="42%" r="58%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="78%" stop-color="#F8FAFC"/>
      <stop offset="100%" stop-color="#CBD5E1"/>
    </radialGradient>
    <linearGradient id="amberGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24"/>
      <stop offset="55%" stop-color="#F59E0B"/>
      <stop offset="100%" stop-color="#B45309"/>
    </linearGradient>
    <linearGradient id="beakGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FBBF24"/>
      <stop offset="50%" stop-color="#F97316"/>
      <stop offset="100%" stop-color="#C2410C"/>
    </linearGradient>
    <radialGradient id="shadowGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#0F172A" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#0F172A" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- Ombre douce au sol -->
  <ellipse cx="106" cy="230" rx="82" ry="13" fill="url(#shadowGrad)"/>

  <!-- Aile gauche -->
  <path d="M 54 110 C 32 126 14 156 22 178 C 27 188 40 178 48 154 C 53 138 56 122 54 110 Z" fill="#0B0F19"/>

  <!-- Silhouette continue du corps & tête -->
  <path d="M 106 20 C 140 20 156 44 155 78 C 154 98 172 122 172 158 C 172 196 146 218 106 218 C 66 218 40 196 40 158 C 40 122 58 98 57 78 C 56 44 72 20 106 20 Z" fill="#0B0F19"/>
  <path d="M 106 20 C 140 20 156 44 155 78 C 154 98 172 122 172 158 C 172 196 146 218 106 218 C 66 218 40 196 40 158 C 40 122 58 98 57 78 C 56 44 72 20 106 20 Z" fill="url(#headSheen)"/>

  <!-- Ventre blanc avec volume doux -->
  <path d="M 106 98 C 138 98 155 126 155 160 C 155 192 134 210 106 210 C 78 210 57 192 57 160 C 57 126 74 98 106 98 Z" fill="url(#bellyShade)"/>

  <!-- Pattes ambre-or -->
  <path d="M 72 199 C 94 199 104 211 102 224 C 100 231 84 232 72 232 C 60 232 44 231 42 224 C 40 211 50 199 72 199 Z" fill="url(#amberGrad)"/>
  <path d="M 140 199 C 162 199 172 211 170 224 C 168 231 152 232 140 232 C 128 232 112 231 110 224 C 118 211 118 199 140 199 Z" fill="url(#amberGrad)"/>

  <!-- Baguette de professeur (bois effilé, pointant vers un tableau imaginaire) -->
  <polygon points="174,148 181,152 195,125 188,121" fill="#3A1C0C"/>
  <polygon points="188,121 195,125 235,48 231,46" fill="#A85212"/>
  <polygon points="189,121 191,122 232,47 231,46" fill="#D97706"/>
  <polygon points="231,46 235,48 238,41 235,39" fill="#F1F5F9"/>

  <!-- Aile droite tendue tenant la baguette -->
  <path d="M 156 112 C 176 108 198 112 202 123 C 205 133 192 141 162 144 C 156 132 154 122 156 112 Z" fill="#0B0F19"/>

  <!-- Yeux expressifs façon Tux classique -->
  <ellipse cx="89.5" cy="65.5" rx="14.5" ry="16.5" fill="#FFFFFF"/>
  <ellipse cx="123" cy="66.5" rx="14" ry="15.5" fill="#FFFFFF"/>
  <ellipse cx="95.5" cy="70.5" rx="5.5" ry="7.5" fill="#0A0E16"/>
  <ellipse cx="124" cy="71" rx="5" ry="7" fill="#0A0E16"/>
  <circle cx="94.5" cy="67.5" r="2" fill="#FFFFFF"/>
  <circle cx="123.5" cy="68.5" r="2" fill="#FFFFFF"/>

  <!-- Lunettes noires minimalistes (avec fin liseré gris acier) -->
  <circle cx="87.5" cy="64.5" r="18.5" fill="#38BDF8" fill-opacity="0.09" stroke="#475569" stroke-width="6.2"/>
  <circle cx="125.5" cy="65.5" r="17.5" fill="#38BDF8" fill-opacity="0.09" stroke="#475569" stroke-width="6.2"/>
  <circle cx="87.5" cy="64.5" r="18.5" fill="none" stroke="#080A0F" stroke-width="4.6"/>
  <circle cx="125.5" cy="65.5" r="17.5" fill="none" stroke="#080A0F" stroke-width="4.6"/>
  <line x1="77" y1="54" x2="84" y2="61" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="2.6" stroke-linecap="round"/>
  <line x1="116" y1="56" x2="123" y2="63" stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="2.6" stroke-linecap="round"/>
  <line x1="105" y1="65" x2="109" y2="65" stroke="#475569" stroke-width="6.0" stroke-linecap="round"/>
  <line x1="105" y1="65" x2="109" y2="65" stroke="#080A0F" stroke-width="4.6" stroke-linecap="round"/>
  <line x1="56" y1="62" x2="69" y2="65" stroke="#475569" stroke-width="4.6" stroke-linecap="round"/>
  <line x1="56" y1="62" x2="69" y2="65" stroke="#080A0F" stroke-width="3.2" stroke-linecap="round"/>
  <line x1="143" y1="65" x2="155" y2="62" stroke="#475569" stroke-width="4.6" stroke-linecap="round"/>
  <line x1="143" y1="65" x2="155" y2="62" stroke="#080A0F" stroke-width="3.2" stroke-linecap="round"/>

  <!-- Bec orange arrondi avec volume doux -->
  <path d="M 106 84 C 118 84 130 91 130 97 C 130 103 116 116 106 116 C 96 116 82 103 82 97 C 82 91 94 84 106 84 Z" fill="url(#beakGrad)"/>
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
