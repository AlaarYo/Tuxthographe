"""Génération programmatique du logo « Tux Professeur » (fond transparent, silhouette dynamique inspirée de TuxGuitar, lunettes dorées très lisibles en petit et baguette de professeur)."""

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
    """Crée un masque alpha à partir d'un polygone."""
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
    r, g, b, a = overlay.split()
    clipped_a = ImageChops.darker(a, clip_mask)
    overlay = Image.merge("RGBA", (r, g, b, clipped_a))
    base.alpha_composite(overlay)


def _alpha_ellipse(base: Image.Image, box: list[float], fill: tuple[int, int, int, int]) -> None:
    """Compose une ellipse semi-transparente proprement."""
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).ellipse(box, fill=fill)
    base.alpha_composite(overlay)


# ── Géométrie Tux dynamique & expressive (repère 256×256, fond transparent) ─

def _tux_body_points() -> list[tuple[float, float]]:
    """Silhouette large et dynamique (tête généreuse pour la lisibilité en petit)."""
    segs = [
        ((104, 14), (144, 14), (162, 42), (160, 78)),
        ((160, 78), (159, 98), (178, 124), (176, 162)),
        ((176, 162), (174, 202), (146, 224), (104, 224)),
        ((104, 224), (62, 224), (34, 202), (32, 162)),
        ((32, 162), (30, 124), (49, 98), (48, 78)),
        ((48, 78), (46, 42), (64, 14), (104, 14)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=22))
    return pts


def _tux_belly_points() -> list[tuple[float, float]]:
    segs = [
        ((105, 102), (140, 102), (158, 130), (157, 164)),
        ((157, 164), (156, 198), (134, 215), (104, 215)),
        ((104, 215), (74, 215), (52, 198), (51, 164)),
        ((51, 164), (50, 130), (68, 102), (105, 102)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=20))
    return pts


def _left_flipper_points() -> list[tuple[float, float]]:
    """Aile gauche dynamique écartée façon mascotte."""
    segs = [
        ((46, 112), (24, 126), (6, 154), (14, 176)),
        ((14, 176), (20, 188), (34, 178), (42, 154)),
        ((42, 154), (46, 138), (48, 124), (46, 112)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=18))
    return pts


def _right_flipper_points() -> list[tuple[float, float]]:
    """Aile droite tendue avec entrain tenant la baguette."""
    segs = [
        ((158, 114), (182, 106), (206, 110), (210, 123)),
        ((210, 123), (213, 135), (198, 144), (166, 146)),
        ((166, 146), (160, 134), (156, 124), (158, 114)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=18))
    return pts


def _beak_points() -> list[tuple[float, float]]:
    """Bec large et souriant inspiré de TuxGuitar / Tux classique."""
    segs = [
        ((106, 86), (122, 86), (136, 94), (135, 101)),
        ((135, 101), (134, 109), (118, 122), (106, 122)),
        ((106, 122), (94, 122), (78, 109), (77, 101)),
        ((77, 101), (76, 94), (90, 86), (106, 86)),
    ]
    pts: list[tuple[float, float]] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=16))
    return pts


def _foot_points(cx: float, cy: float) -> list[tuple[float, float]]:
    segs = [
        ((cx, cy - 16), (cx + 24, cy - 16), (cx + 35, cy - 3), (cx + 33, cy + 11)),
        ((cx + 33, cy + 11), (cx + 31, cy + 19), (cx + 13, cy + 20), (cx, cy + 20)),
        ((cx, cy + 20), (cx - 13, cy + 20), (cx - 31, cy + 19), (cx - 33, cy + 11)),
        ((cx - 33, cy + 11), (cx - 35, cy - 3), (cx - 24, cy - 16), (cx, cy - 16)),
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
    """Génère l'icône Tux Professeur sur fond transparent, lisible même en 16×16 / 24×24."""
    scale = 4
    s = max(64, size * scale)
    k = s / 256.0
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # ── 1. Ombre douce au sol ───────────────────────────────────────────────
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        [18 * k, 222 * k, 192 * k, 246 * k],
        fill=(15, 23, 42, 48),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=5.0 * k))
    img.alpha_composite(shadow)

    # ── 2. Aile gauche + Corps continu avec relief doux ─────────────────────
    d = ImageDraw.Draw(img)
    l_flip_pts = _scale_pts(_left_flipper_points(), s)
    d.polygon(l_flip_pts, fill=(13, 18, 30, 255))
    _composite_masked_blur(
        img,
        _poly_mask((s, s), l_flip_pts),
        (255, 255, 255, 45),
        lambda od, c: od.ellipse([12 * k, 126 * k, 38 * k, 174 * k], fill=c),
        blur_radius=3.5 * k,
    )

    body_pts = _scale_pts(_tux_body_points(), s)
    d = ImageDraw.Draw(img)
    d.polygon(body_pts, fill=(13, 18, 30, 255))
    body_mask = _poly_mask((s, s), body_pts)
    _composite_masked_blur(
        img,
        body_mask,
        (255, 255, 255, 55),
        lambda od, c: od.ellipse([64 * k, 18 * k, 144 * k, 52 * k], fill=c),
        blur_radius=6.0 * k,
    )

    # ── 3. Ventre blanc avec ombrage doux ───────────────────────────────────
    belly_pts = _scale_pts(_tux_belly_points(), s)
    d = ImageDraw.Draw(img)
    d.polygon(belly_pts, fill=(248, 250, 252, 255))
    belly_mask = _poly_mask((s, s), belly_pts)
    _composite_masked_blur(
        img,
        belly_mask,
        (148, 163, 184, 42),
        lambda od, c: od.ellipse([48 * k, 174 * k, 160 * k, 228 * k], fill=c),
        blur_radius=7.5 * k,
    )
    _composite_masked_blur(
        img,
        belly_mask,
        (255, 255, 255, 225),
        lambda od, c: od.ellipse([66 * k, 114 * k, 142 * k, 192 * k], fill=c),
        blur_radius=7.0 * k,
    )

    # ── 4. Pattes ambre-or ──────────────────────────────────────────────────
    for fx in (68.0, 140.0):
        f_pts = _scale_pts(_foot_points(fx, 219.0), s)
        d = ImageDraw.Draw(img)
        d.polygon(f_pts, fill=(238, 152, 12, 255))
        f_mask = _poly_mask((s, s), f_pts)
        _composite_masked_blur(
            img,
            f_mask,
            (161, 98, 7, 100),
            lambda od, c, x=fx: od.ellipse([(x - 34) * k, 224 * k, (x + 34) * k, 242 * k], fill=c),
            blur_radius=3.5 * k,
        )
        _composite_masked_blur(
            img,
            f_mask,
            (254, 240, 138, 130),
            lambda od, c, x=fx: od.ellipse([(x - 22) * k, 204 * k, (x + 20) * k, 221 * k], fill=c),
            blur_radius=3.0 * k,
        )

    # ── 5. Baguette de professeur (plus épaisse & lisible en petit) ─────────
    d = ImageDraw.Draw(img)
    grip_poly = _scale_pts([(178, 152), (187, 157), (202, 126), (193, 121)], s)
    shaft_poly = _scale_pts([(193, 121), (202, 126), (244, 42), (238, 39)], s)
    shaft_hi = _scale_pts([(194, 121), (197, 123), (240, 40), (238, 39)], s)
    tip_poly = _scale_pts([(238, 39), (244, 42), (248, 33), (243, 30)], s)
    d.polygon(grip_poly, fill=(66, 32, 12, 255))
    d.polygon(shaft_poly, fill=(180, 83, 9, 255))
    d.polygon(shaft_hi, fill=(245, 158, 11, 255))
    d.polygon(tip_poly, fill=(248, 250, 252, 255))

    # ── 6. Aile droite tendue tenant la baguette ────────────────────────────
    r_flip_pts = _scale_pts(_right_flipper_points(), s)
    d.polygon(r_flip_pts, fill=(13, 18, 30, 255))
    _composite_masked_blur(
        img,
        _poly_mask((s, s), r_flip_pts),
        (255, 255, 255, 46),
        lambda od, c: od.ellipse([166 * k, 110 * k, 206 * k, 128 * k], fill=c),
        blur_radius=3.0 * k,
    )

    # ── 7. Yeux expressifs ──────────────────────────────────────────────────
    d = ImageDraw.Draw(img)
    l_eye = [70 * k, 46 * k, 102 * k, 82 * k]
    r_eye = [110 * k, 48 * k, 141 * k, 82 * k]
    d.ellipse(l_eye, fill=(255, 255, 255, 255))
    d.ellipse(r_eye, fill=(255, 255, 255, 255))

    # Ombre douce sur le bas des yeux
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), l_eye),
        (148, 163, 184, 80),
        lambda od, c: od.ellipse([68 * k, 70 * k, 104 * k, 88 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), r_eye),
        (148, 163, 184, 80),
        lambda od, c: od.ellipse([108 * k, 70 * k, 143 * k, 88 * k], fill=c),
        blur_radius=2.5 * k,
    )

    # Pupilles sombres tournées vers la baguette
    d = ImageDraw.Draw(img)
    d.ellipse([86 * k, 60 * k, 98 * k, 75 * k], fill=(10, 14, 22, 255))
    d.ellipse([123 * k, 61 * k, 134 * k, 75 * k], fill=(10, 14, 22, 255))
    d.ellipse([89 * k, 62.5 * k, 93 * k, 67 * k], fill=(255, 255, 255, 255))
    d.ellipse([126 * k, 63.5 * k, 130 * k, 68 * k], fill=(255, 255, 255, 255))

    # ── 8. Lunettes dorées très visuelles (contrastent sur noir & blanc) ────
    l_glass = [64 * k, 42 * k, 104 * k, 82 * k]
    r_glass = [108 * k, 44 * k, 146 * k, 82 * k]
    _alpha_ellipse(img, l_glass, (56, 189, 248, 34))
    _alpha_ellipse(img, r_glass, (56, 189, 248, 34))

    # Reflet oblique discret sur les verres
    glare = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glare)
    gd.line([(73 * k, 51 * k), (81 * k, 59 * k)], fill=(255, 255, 255, 135), width=max(1, int(3.0 * k)))
    gd.line([(117 * k, 53 * k), (125 * k, 61 * k)], fill=(255, 255, 255, 135), width=max(1, int(3.0 * k)))
    img.alpha_composite(glare)

    d = ImageDraw.Draw(img)
    # Monture or/ambre vif (#FBBF24) avec fin contour ambre foncé pour ressortir aussi sur le blanc
    gold_outer = (180, 83, 9, 255)
    gold_frame = (251, 191, 36, 255)
    outer_w = max(3, int(7.6 * k))
    inner_w = max(2, int(5.4 * k))

    d.ellipse(l_glass, outline=gold_outer, width=outer_w)
    d.ellipse(r_glass, outline=gold_outer, width=outer_w)
    d.ellipse(l_glass, outline=gold_frame, width=inner_w)
    d.ellipse(r_glass, outline=gold_frame, width=inner_w)

    # Pont + branches dorées
    d.line([(103 * k, 62 * k), (109 * k, 62 * k)], fill=gold_outer, width=outer_w)
    d.line([(103 * k, 62 * k), (109 * k, 62 * k)], fill=gold_frame, width=inner_w)
    d.line([(50 * k, 59 * k), (65 * k, 62 * k)], fill=gold_outer, width=max(2, int(5.4 * k)))
    d.line([(50 * k, 59 * k), (65 * k, 62 * k)], fill=gold_frame, width=max(2, int(3.8 * k)))
    d.line([(146 * k, 62 * k), (159 * k, 59 * k)], fill=gold_outer, width=max(2, int(5.4 * k)))
    d.line([(146 * k, 62 * k), (159 * k, 59 * k)], fill=gold_frame, width=max(2, int(3.8 * k)))

    # ── 9. Bec orange arrondi ───────────────────────────────────────────────
    beak_pts = _scale_pts(_beak_points(), s)
    d.polygon(beak_pts, fill=(249, 115, 22, 255))
    beak_mask = _poly_mask((s, s), beak_pts)
    _composite_masked_blur(
        img,
        beak_mask,
        (254, 240, 138, 130),
        lambda od, c: od.ellipse([86 * k, 85 * k, 126 * k, 99 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        beak_mask,
        (194, 65, 12, 100),
        lambda od, c: od.ellipse([80 * k, 106 * k, 132 * k, 126 * k], fill=c),
        blur_radius=3.0 * k,
    )

    # ── 10. Pastille d'état en bas à droite ─────────────────────────────────
    if show_status_dot:
        dot_color = DOT_COLORS.get(state, DOT_COLORS["ready"])
        r = 30 * k
        cx, cy = 212 * k, 212 * k
        d = ImageDraw.Draw(img)
        d.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            fill=dot_color,
            outline=(255, 255, 255, 245),
            width=max(3, int(7 * k)),
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_tux_svg() -> str:
    """Retourne le logo vectoriel SVG « Tux Professeur » (fond transparent, lunettes dorées)."""
    return """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Tuxthographe — Tux Professeur">
  <title>Tuxthographe — Tux Professeur</title>
  <defs>
    <radialGradient id="headSheen" cx="50%" cy="18%" r="42%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="bellyShade" cx="50%" cy="42%" r="58%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="80%" stop-color="#F8FAFC"/>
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
      <stop offset="0%" stop-color="#0F172A" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#0F172A" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- Ombre douce au sol -->
  <ellipse cx="105" cy="234" rx="87" ry="12" fill="url(#shadowGrad)"/>

  <!-- Aile gauche -->
  <path d="M 46 112 C 24 126 6 154 14 176 C 20 188 34 178 42 154 C 46 138 48 124 46 112 Z" fill="#0D121E"/>

  <!-- Silhouette continue du corps & tête -->
  <path d="M 104 14 C 144 14 162 42 160 78 C 159 98 178 124 176 162 C 174 202 146 224 104 224 C 62 224 34 202 32 162 C 30 124 49 98 48 78 C 46 42 64 14 104 14 Z" fill="#0D121E"/>
  <path d="M 104 14 C 144 14 162 42 160 78 C 159 98 178 124 176 162 C 174 202 146 224 104 224 C 62 224 34 202 32 162 C 30 124 49 98 48 78 C 46 42 64 14 104 14 Z" fill="url(#headSheen)"/>

  <!-- Ventre blanc -->
  <path d="M 105 102 C 140 102 158 130 157 164 C 156 198 134 215 104 215 C 74 215 52 198 51 164 C 50 130 68 102 105 102 Z" fill="url(#bellyShade)"/>

  <!-- Pattes ambre-or -->
  <path d="M 68 203 C 92 203 103 216 101 230 C 99 238 81 239 68 239 C 55 239 37 238 35 230 C 33 216 44 203 68 203 Z" fill="url(#amberGrad)"/>
  <path d="M 140 203 C 164 203 175 216 173 230 C 171 238 153 239 140 239 C 127 239 109 238 107 230 C 105 216 116 203 140 203 Z" fill="url(#amberGrad)"/>

  <!-- Baguette de professeur (bois effilé, bien lisible en petit) -->
  <polygon points="178,152 187,157 202,126 193,121" fill="#42200C"/>
  <polygon points="193,121 202,126 244,42 238,39" fill="#B45309"/>
  <polygon points="194,121 197,123 240,40 238,39" fill="#F59E0B"/>
  <polygon points="238,39 244,42 248,33 243,30" fill="#F8FAFC"/>

  <!-- Aile droite tendue tenant la baguette -->
  <path d="M 158 114 C 182 106 206 110 210 123 C 213 135 198 144 166 146 C 160 134 156 124 158 114 Z" fill="#0D121E"/>

  <!-- Yeux expressifs -->
  <ellipse cx="86" cy="64" rx="16" ry="18" fill="#FFFFFF"/>
  <ellipse cx="125.5" cy="65" rx="15.5" ry="17" fill="#FFFFFF"/>
  <ellipse cx="92" cy="67.5" rx="6" ry="7.5" fill="#0A0E16"/>
  <ellipse cx="128.5" cy="68" rx="5.5" ry="7" fill="#0A0E16"/>
  <circle cx="91" cy="64.5" r="2" fill="#FFFFFF"/>
  <circle cx="128" cy="65.5" r="2" fill="#FFFFFF"/>

  <!-- Lunettes dorées très lisibles en petit -->
  <circle cx="84" cy="62" r="20" fill="#38BDF8" fill-opacity="0.13" stroke="#B45309" stroke-width="7.6"/>
  <circle cx="127" cy="63" r="19" fill="#38BDF8" fill-opacity="0.13" stroke="#B45309" stroke-width="7.6"/>
  <circle cx="84" cy="62" r="20" fill="none" stroke="#FBBF24" stroke-width="5.4"/>
  <circle cx="127" cy="63" r="19" fill="none" stroke="#FBBF24" stroke-width="5.4"/>
  <line x1="73" y1="51" x2="81" y2="59" stroke="#FFFFFF" stroke-opacity="0.52" stroke-width="3.0" stroke-linecap="round"/>
  <line x1="117" y1="53" x2="125" y2="61" stroke="#FFFFFF" stroke-opacity="0.52" stroke-width="3.0" stroke-linecap="round"/>
  <line x1="103" y1="62" x2="109" y2="62" stroke="#B45309" stroke-width="7.6" stroke-linecap="round"/>
  <line x1="103" y1="62" x2="109" y2="62" stroke="#FBBF24" stroke-width="5.4" stroke-linecap="round"/>
  <line x1="50" y1="59" x2="65" y2="62" stroke="#B45309" stroke-width="5.4" stroke-linecap="round"/>
  <line x1="50" y1="59" x2="65" y2="62" stroke="#FBBF24" stroke-width="3.8" stroke-linecap="round"/>
  <line x1="146" y1="62" x2="159" y2="59" stroke="#B45309" stroke-width="5.4" stroke-linecap="round"/>
  <line x1="146" y1="62" x2="159" y2="59" stroke="#FBBF24" stroke-width="3.8" stroke-linecap="round"/>

  <!-- Bec orange arrondi -->
  <path d="M 106 86 C 122 86 136 94 135 101 C 134 109 118 122 106 122 C 94 122 78 109 77 101 C 76 94 90 86 106 86 Z" fill="url(#beakGrad)"/>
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
