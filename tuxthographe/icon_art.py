"""Génération programmatique du logo « Tux Professeur » (inspiré de TuxGuitar : posture dynamique, béret ajusté, livre ouvert tenu, stylo-plume rouge/or symétrique et ombres portées unifiées)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

DOT_COLORS: dict[str, tuple[int, int, int, int]] = {
    "ready": (34, 197, 94, 255),     # Vert émeraude
    "busy": (56, 189, 248, 255),     # Cyan
    "paused": (148, 163, 184, 255),  # Gris ardoise
    "error": (239, 68, 68, 255),     # Rouge
}

_Point = tuple[float, float]
_BezierSeg = tuple[_Point, _Point, _Point, _Point]
_CX = 113.0


def _cubic_bezier(p0: _Point, p1: _Point, p2: _Point, p3: _Point, steps: int = 24) -> list[_Point]:
    """Échantillonne une courbe de Bézier cubique en liste de points."""
    pts: list[_Point] = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
        y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def _bezier_loop(segs: list[_BezierSeg], steps: int = 20) -> list[_Point]:
    """Échantillonne une boucle fermée de segments de Bézier cubiques."""
    pts: list[_Point] = []
    for p0, p1, p2, p3 in segs:
        pts.extend(_cubic_bezier(p0, p1, p2, p3, steps=steps))
    return pts


def _segs_to_svg_path(segs: list[_BezierSeg]) -> str:
    """Convertit une liste de segments de Bézier cubiques en attribut `d` SVG."""
    if not segs:
        return ""
    parts = [f"M {segs[0][0][0]:.2f} {segs[0][0][1]:.2f}"]
    for _p0, p1, p2, p3 in segs:
        parts.append(
            f"C {p1[0]:.2f} {p1[1]:.2f} {p2[0]:.2f} {p2[1]:.2f} {p3[0]:.2f} {p3[1]:.2f}"
        )
    parts.append("Z")
    return " ".join(parts)


def _pts_to_svg_poly(pts: list[_Point]) -> str:
    """Formate une liste de sommets en chaîne `points` SVG."""
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)


def _scale_pts(pts: list[_Point], k: float) -> list[_Point]:
    """Met à l'échelle des coordonnées définies dans un repère 256×256."""
    return [(x * k, y * k) for x, y in pts]


def _rotate_pts(pts: list[_Point], cx: float, cy: float, angle_deg: float) -> list[_Point]:
    """Fait pivoter des points autour de `(cx, cy)`."""
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    return [
        (cx + (x - cx) * ca - (y - cy) * sa, cy + (x - cx) * sa + (y - cy) * ca)
        for x, y in pts
    ]


def _rotate_segs(segs: list[_BezierSeg], cx: float, cy: float, angle_deg: float) -> list[_BezierSeg]:
    """Fait pivoter tous les points de contrôle d'une liste de segments Bézier."""
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)

    def rot(pt: _Point) -> _Point:
        dx, dy = pt[0] - cx, pt[1] - cy
        return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)

    return [(rot(p0), rot(p1), rot(p2), rot(p3)) for p0, p1, p2, p3 in segs]


def _poly_mask(size: tuple[int, int], pts: list[_Point]) -> Image.Image:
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


def _draw_outlined_poly(
    base: Image.Image,
    pts: list[_Point],
    fill: tuple[int, int, int, int],
    outline: tuple[int, int, int, int] | None = None,
    outline_w: float = 0.0,
) -> None:
    """Remplit un polygone avec contour lissé optionnel."""
    d = ImageDraw.Draw(base)
    d.polygon(pts, fill=fill)
    if outline and outline_w > 0:
        closed = list(pts) + [pts[0]]
        d.line(closed, fill=outline, width=max(1, int(round(outline_w))), joint="curve")


# ── Géométrie symétrique partagée PNG / SVG (repère 256×256, axe _CX = 113) ──

_BODY_SEGS: list[_BezierSeg] = [
    ((113, 34), (148, 34), (164, 56), (162, 86)),
    ((162, 86), (161, 103), (182, 126), (182, 162)),
    ((182, 162), (182, 200), (153, 222), (113, 222)),
    ((113, 222), (73, 222), (44, 200), (44, 162)),
    ((44, 162), (44, 126), (65, 103), (64, 86)),
    ((64, 86), (62, 56), (78, 34), (113, 34)),
]

_BELLY_SEGS: list[_BezierSeg] = [
    ((113, 110), (145, 110), (164, 134), (163, 166)),
    ((163, 166), (162, 198), (141, 214), (113, 214)),
    ((113, 214), (85, 214), (64, 198), (63, 166)),
    ((63, 166), (62, 134), (81, 110), (113, 110)),
]

_LEFT_WING_SEGS: list[_BezierSeg] = [
    ((60, 112), (32, 118), (12, 146), (18, 174)),
    ((18, 174), (24, 188), (42, 184), (54, 164)),
    ((54, 164), (58, 146), (64, 126), (60, 112)),
]

_LEFT_GRIP_SEGS: list[_BezierSeg] = [
    ((11, 158), (19, 152), (31, 157), (32, 167)),
    ((32, 167), (33, 176), (22, 182), (14, 176)),
    ((14, 176), (9, 171), (8, 163), (11, 158)),
]

_RIGHT_WING_SEGS: list[_BezierSeg] = [
    ((168, 118), (192, 106), (218, 105), (222, 119)),
    ((222, 119), (225, 133), (204, 146), (174, 144)),
    ((174, 144), (167, 136), (164, 126), (168, 118)),
]

_BEAK_SEGS: list[_BezierSeg] = [
    ((113, 87), (130, 87), (146, 95), (145, 104)),
    ((145, 104), (144, 116), (126, 128), (113, 128)),
    ((113, 128), (100, 128), (82, 116), (81, 104)),
    ((81, 104), (80, 95), (96, 87), (113, 87)),
]

_BERET_SEGS: list[_BezierSeg] = _rotate_segs(
    [
        ((107, 12), (144, 10), (166, 26), (162, 43)),
        ((162, 43), (160, 48), (156, 49), (150, 49)),
        ((150, 49), (127, 54), (89, 54), (67, 48)),
        ((67, 48), (51, 50), (43, 45), (44, 36)),
        ((44, 36), (45, 21), (69, 13), (107, 12)),
    ],
    112,
    38,
    -5,
)

_BERET_BAND_SEGS: list[_BezierSeg] = _rotate_segs(
    [
        ((65, 44), (89, 49), (133, 49), (160, 43)),
        ((160, 43), (161, 48), (159, 51), (154, 52)),
        ((154, 52), (129, 57), (93, 57), (67, 52)),
        ((67, 52), (63, 50), (63, 46), (65, 44)),
    ],
    112,
    38,
    -5,
)

_BERET_STEM_POLY: list[_Point] = _rotate_pts(
    [(106, 15), (112, 15), (114, 8), (109, 7), (107, 9)],
    112,
    38,
    -5,
)

# Livre ouvert symétrique autour de x=55 dans son repère local avant rotation -7°
_BOOK_COVER_POLY: list[_Point] = _rotate_pts(
    [(11, 137), (99, 125), (105, 190), (17, 202)],
    57,
    163,
    -7,
)

_BOOK_LEFT_PAGE_SEGS: list[_BezierSeg] = _rotate_segs(
    [
        ((18, 141), (31, 133), (45, 133), (55, 138)),
        ((55, 138), (57, 158), (59, 174), (60, 189)),
        ((60, 189), (47, 184), (33, 186), (23, 194)),
        ((23, 194), (21, 175), (19, 157), (18, 141)),
    ],
    57,
    163,
    -7,
)

_BOOK_RIGHT_PAGE_SEGS: list[_BezierSeg] = _rotate_segs(
    [
        ((55, 138), (65, 131), (79, 129), (92, 131)),
        ((92, 131), (94, 150), (96, 166), (97, 184)),
        ((97, 184), (85, 181), (71, 183), (60, 189)),
        ((60, 189), (59, 174), (57, 158), (55, 138)),
    ],
    57,
    163,
    -7,
)

_BOOK_RIBBON_POLY: list[_Point] = _rotate_pts(
    [(56, 188), (65, 187), (68, 207), (62, 202), (57, 208)],
    57,
    163,
    -7,
)

# ── Stylo-plume rigoureusement symétrique autour de son axe central ───────────
_PEN_OX, _PEN_OY = 120.0, 184.0
_PEN_TX, _PEN_TY = 244.0, 26.0
_PEN_LEN = math.hypot(_PEN_TX - _PEN_OX, _PEN_TY - _PEN_OY)
_PEN_UX, _PEN_UY = (_PEN_TX - _PEN_OX) / _PEN_LEN, (_PEN_TY - _PEN_OY) / _PEN_LEN
_PEN_NX, _PEN_NY = -_PEN_UY, _PEN_UX  # Perpendiculaire unitaire


def _pen_pt(t: float, w: float) -> _Point:
    """Calcule un point du stylo-plume dans son repère axial `(longueur t, largeur w)`."""
    return (
        _PEN_OX + t * _PEN_UX + w * _PEN_NX,
        _PEN_OY + t * _PEN_UY + w * _PEN_NY,
    )


_PEN_END_POLY: list[_Point] = [_pen_pt(-9, -8.5), _pen_pt(-9, 8.5), _pen_pt(0, 8.5), _pen_pt(0, -8.5)]
_PEN_BARREL_POLY: list[_Point] = [_pen_pt(0, -9.0), _pen_pt(0, 9.0), _pen_pt(138, 9.0), _pen_pt(138, -9.0)]
_PEN_HIGHLIGHT_POLY: list[_Point] = [_pen_pt(2, -7.2), _pen_pt(2, -3.2), _pen_pt(136, -3.2), _pen_pt(136, -7.2)]
_PEN_LOW_POLY: list[_Point] = [_pen_pt(2, 3.8), _pen_pt(2, 9.0), _pen_pt(136, 9.0), _pen_pt(136, 3.8)]
_PEN_RING_POLY: list[_Point] = [_pen_pt(138, -10.5), _pen_pt(138, 10.5), _pen_pt(149, 10.5), _pen_pt(149, -10.5)]
_PEN_NIB_POLY: list[_Point] = [
    _pen_pt(149, -9.5),
    _pen_pt(161, -13.5),
    _pen_pt(200, 0.0),
    _pen_pt(161, 13.5),
    _pen_pt(149, 9.5),
]
_PEN_NIB_SHADE_POLY: list[_Point] = [
    _pen_pt(149, 0.0),
    _pen_pt(200, 0.0),
    _pen_pt(161, 13.5),
    _pen_pt(149, 9.5),
]
_PEN_SLIT_START: _Point = _pen_pt(166, 0.0)
_PEN_SLIT_END: _Point = _pen_pt(198, 0.0)
_PEN_HOLE_CENTER: _Point = _pen_pt(164, 0.0)
_PEN_SHADOW_POLY: list[_Point] = [_pen_pt(-4, -9.0), _pen_pt(-4, 11.5), _pen_pt(122, 11.5), _pen_pt(122, -9.0)]


def _webbed_foot_segs(cx: float, cy: float, flip: float = 1.0) -> list[_BezierSeg]:
    """Segments Bézier d'une patte palmée symétrique à 3 lobes (taille contenue)."""
    def p(dx: float, dy: float) -> _Point:
        return (cx + dx * flip, cy + dy)

    return [
        (p(0, -13), p(15, -13), p(28, -4), p(30, 8)),
        (p(30, 8), p(31, 16), p(21, 20), p(14, 15)),
        (p(14, 15), p(9, 21), p(1, 21), p(-3, 15)),
        (p(-3, 15), p(-8, 20), p(-18, 20), p(-22, 14)),
        (p(-22, 14), p(-29, 16), p(-32, 9), p(-28, 1)),
        (p(-28, 1), p(-23, -9), p(-12, -13), p(0, -13)),
    ]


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

    # ── 1. Ombre douce au sol (centrée sur _CX = 113) ──────────────────────
    shadow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse(
        [36 * k, 221 * k, 190 * k, 243 * k],
        fill=(15, 23, 42, 65),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=5.0 * k))
    img.alpha_composite(shadow)

    # ── 2. Aile gauche + Corps symétrique ───────────────────────────────────
    lw_pts = _scale_pts(_bezier_loop(_LEFT_WING_SEGS, steps=18), k)
    _draw_outlined_poly(img, lw_pts, fill=(13, 19, 33, 255), outline=(64, 79, 102, 255), outline_w=2.4 * k)
    _composite_masked_blur(
        img,
        _poly_mask((s, s), lw_pts),
        (148, 163, 184, 95),
        lambda od, c: od.ellipse([16 * k, 122 * k, 44 * k, 174 * k], fill=c),
        blur_radius=3.5 * k,
    )

    body_pts = _scale_pts(_bezier_loop(_BODY_SEGS, steps=22), k)
    _draw_outlined_poly(img, body_pts, fill=(13, 19, 33, 255), outline=(64, 79, 102, 255), outline_w=2.4 * k)
    body_mask = _poly_mask((s, s), body_pts)
    _composite_masked_blur(
        img,
        body_mask,
        (255, 255, 255, 78),
        lambda od, c: od.ellipse([73 * k, 34 * k, 153 * k, 68 * k], fill=c),
        blur_radius=6.0 * k,
    )
    _composite_masked_blur(
        img,
        body_mask,
        (148, 163, 184, 62),
        lambda od, c: od.ellipse([44 * k, 120 * k, 70 * k, 196 * k], fill=c),
        blur_radius=5.0 * k,
    )

    # ── 3. Ventre blanc dodu 3D (centré sur _CX = 113) ──────────────────────
    belly_pts = _scale_pts(_bezier_loop(_BELLY_SEGS, steps=20), k)
    d = ImageDraw.Draw(img)
    d.polygon(belly_pts, fill=(248, 250, 252, 255))
    belly_mask = _poly_mask((s, s), belly_pts)
    _composite_masked_blur(
        img,
        belly_mask,
        (148, 163, 184, 95),
        lambda od, c: od.ellipse([56 * k, 168 * k, 170 * k, 222 * k], fill=c),
        blur_radius=8.0 * k,
    )
    _composite_masked_blur(
        img,
        belly_mask,
        (255, 255, 255, 240),
        lambda od, c: od.ellipse([78 * k, 114 * k, 148 * k, 188 * k], fill=c),
        blur_radius=6.5 * k,
    )

    # ── 4. Ombres portées sur le corps/ventre (même plan 3D) ────────────────
    _composite_masked_blur(
        img,
        belly_mask,
        (15, 23, 42, 72),
        lambda od, c: od.ellipse([88 * k, 130 * k, 138 * k, 149 * k], fill=c),
        blur_radius=3.0 * k,
    )
    _composite_masked_blur(
        img,
        body_mask,
        (15, 23, 42, 82),
        lambda od, c: od.polygon(_scale_pts(_PEN_SHADOW_POLY, k), fill=c),
        blur_radius=4.5 * k,
    )
    book_sh_poly = _scale_pts(_rotate_pts([(17, 143), (103, 131), (109, 194), (23, 206)], 57, 163, -7), k)
    _composite_masked_blur(
        img,
        body_mask,
        (15, 23, 42, 85),
        lambda od, c: od.polygon(book_sh_poly, fill=c),
        blur_radius=4.5 * k,
    )

    # ── 5. Pattes palmées symétriques & proportionnées ──────────────────────
    for fx, flip in ((81.0, -1.0), (145.0, 1.0)):
        f_pts = _scale_pts(_bezier_loop(_webbed_foot_segs(fx, 219.0, flip=flip), steps=12), k)
        _draw_outlined_poly(img, f_pts, fill=(245, 158, 11, 255), outline=(154, 52, 18, 255), outline_w=2.3 * k)
        f_mask = _poly_mask((s, s), f_pts)
        _composite_masked_blur(
            img,
            f_mask,
            (254, 240, 138, 190),
            lambda od, c, x=fx: od.ellipse([(x - 20) * k, 207 * k, (x + 20) * k, 223 * k], fill=c),
            blur_radius=2.8 * k,
        )
        _composite_masked_blur(
            img,
            f_mask,
            (194, 65, 12, 135),
            lambda od, c, x=fx: od.ellipse([(x - 30) * k, 226 * k, (x + 30) * k, 241 * k], fill=c),
            blur_radius=2.8 * k,
        )
        d = ImageDraw.Draw(img)
        for dx in (-9, 8):
            d.line(
                [((fx + dx) * k, 224 * k), ((fx + dx * 1.12) * k, 234 * k)],
                fill=(154, 52, 18, 175),
                width=max(1, int(1.9 * k)),
            )

    # ── 6. Nœud papillon bordeaux 3D (strictement symétrique sur _CX = 113) ─
    l_bow = _scale_pts([(113, 134), (93, 125), (91, 143)], k)
    r_bow = _scale_pts([(113, 134), (133, 125), (135, 143)], k)
    _draw_outlined_poly(img, l_bow, fill=(190, 18, 60, 255), outline=(100, 12, 34, 255), outline_w=2.0 * k)
    _draw_outlined_poly(img, r_bow, fill=(190, 18, 60, 255), outline=(100, 12, 34, 255), outline_w=2.0 * k)
    for b_pts, bx in ((l_bow, 99), (r_bow, 127)):
        _composite_masked_blur(
            img,
            _poly_mask((s, s), b_pts),
            (254, 205, 211, 145),
            lambda od, c, x=bx: od.ellipse([(x - 8) * k, 124 * k, (x + 8) * k, 135 * k], fill=c),
            blur_radius=2.0 * k,
        )
    d = ImageDraw.Draw(img)
    d.ellipse(
        [107 * k, 128 * k, 119 * k, 140 * k],
        fill=(225, 29, 72, 255),
        outline=(100, 12, 34, 255),
        width=max(1, int(2.0 * k)),
    )
    d.ellipse([110 * k, 130 * k, 114 * k, 134 * k], fill=(254, 205, 211, 190))

    # ── 7. Livre ouvert de français (modelé 3D + tenu par l'aile gauche) ────
    cover_pts = _scale_pts(_BOOK_COVER_POLY, k)
    cover_mask = _poly_mask((s, s), cover_pts)
    _draw_outlined_poly(img, cover_pts, fill=(136, 19, 55, 255), outline=(76, 5, 25, 255), outline_w=2.6 * k)
    _composite_masked_blur(
        img,
        cover_mask,
        (251, 113, 133, 95),
        lambda od, c: od.ellipse([12 * k, 122 * k, 84 * k, 154 * k], fill=c),
        blur_radius=4.0 * k,
    )

    lp_pts = _scale_pts(_bezier_loop(_BOOK_LEFT_PAGE_SEGS, steps=12), k)
    rp_pts = _scale_pts(_bezier_loop(_BOOK_RIGHT_PAGE_SEGS, steps=12), k)
    _draw_outlined_poly(img, lp_pts, fill=(254, 243, 199, 255), outline=(146, 64, 14, 225), outline_w=1.8 * k)
    _draw_outlined_poly(img, rp_pts, fill=(255, 251, 235, 255), outline=(146, 64, 14, 225), outline_w=1.8 * k)

    sp1, sp2 = _rotate_pts([(55, 138), (60, 189)], 57, 163, -7)
    _composite_masked_blur(
        img,
        _poly_mask((s, s), lp_pts),
        (180, 83, 9, 85),
        lambda od, c: od.line(_scale_pts([sp1, sp2], k), fill=c, width=max(2, int(8 * k))),
        blur_radius=3.0 * k,
    )
    _composite_masked_blur(
        img,
        _poly_mask((s, s), rp_pts),
        (180, 83, 9, 65),
        lambda od, c: od.line(_scale_pts([sp1, sp2], k), fill=c, width=max(2, int(7 * k))),
        blur_radius=3.0 * k,
    )

    d = ImageDraw.Draw(img)
    d.line(_scale_pts([sp1, sp2], k), fill=(180, 83, 9, 200), width=max(1, int(2.0 * k)))
    for idx, yy in enumerate((148, 158, 168, 177)):
        p1, p2 = _rotate_pts([(26, yy + 1), (49, yy - 1)], 57, 163, -7)
        d.line(_scale_pts([p1, p2], k), fill=(100, 116, 139, 215), width=max(1, int(2.6 * k)))
        p3, p4 = _rotate_pts([(64, yy - 3), (87, yy - 5)], 57, 163, -7)
        col = (220, 38, 38, 255) if idx == 1 else (100, 116, 139, 215)
        d.line(_scale_pts([p3, p4], k), fill=col, width=max(1, int((4.0 if idx == 1 else 2.6) * k)))

    _draw_outlined_poly(
        img,
        _scale_pts(_BOOK_RIBBON_POLY, k),
        fill=(220, 38, 38, 255),
        outline=(127, 29, 29, 255),
        outline_w=1.8 * k,
    )

    _composite_masked_blur(
        img,
        cover_mask,
        (15, 23, 42, 95),
        lambda od, c: od.polygon(_scale_pts([(12, 161), (34, 160), (35, 178), (14, 181)], k), fill=c),
        blur_radius=2.5 * k,
    )
    lg_pts = _scale_pts(_bezier_loop(_LEFT_GRIP_SEGS, steps=14), k)
    _draw_outlined_poly(img, lg_pts, fill=(13, 19, 33, 255), outline=(64, 79, 102, 255), outline_w=2.2 * k)
    _composite_masked_blur(
        img,
        _poly_mask((s, s), lg_pts),
        (148, 163, 184, 115),
        lambda od, c: od.ellipse([10 * k, 155 * k, 29 * k, 170 * k], fill=c),
        blur_radius=2.0 * k,
    )

    # ── 8. Gros stylo-plume rouge laqué 3D & or (strictement symétrique) ─────
    _draw_outlined_poly(img, _scale_pts(_PEN_END_POLY, k), fill=(245, 158, 11, 255), outline=(120, 53, 15, 255), outline_w=2.2 * k)
    barrel_pts = _scale_pts(_PEN_BARREL_POLY, k)
    barrel_mask = _poly_mask((s, s), barrel_pts)
    _draw_outlined_poly(img, barrel_pts, fill=(220, 38, 38, 255), outline=(127, 29, 29, 255), outline_w=2.6 * k)
    _composite_masked_blur(
        img,
        barrel_mask,
        (254, 202, 202, 205),
        lambda od, c: od.polygon(_scale_pts(_PEN_HIGHLIGHT_POLY, k), fill=c),
        blur_radius=1.6 * k,
    )
    _composite_masked_blur(
        img,
        barrel_mask,
        (127, 29, 29, 145),
        lambda od, c: od.polygon(_scale_pts(_PEN_LOW_POLY, k), fill=c),
        blur_radius=2.0 * k,
    )
    _composite_masked_blur(
        img,
        barrel_mask,
        (69, 10, 10, 145),
        lambda od, c: od.ellipse([160 * k, 112 * k, 214 * k, 152 * k], fill=c),
        blur_radius=3.5 * k,
    )

    _draw_outlined_poly(img, _scale_pts(_PEN_RING_POLY, k), fill=(251, 191, 36, 255), outline=(120, 53, 15, 255), outline_w=2.2 * k)

    d = ImageDraw.Draw(img)
    d.polygon(_scale_pts(_PEN_NIB_POLY, k), fill=(254, 240, 138, 255))
    d.polygon(_scale_pts(_PEN_NIB_SHADE_POLY, k), fill=(245, 158, 11, 235))
    closed_nib = _scale_pts(_PEN_NIB_POLY + [_PEN_NIB_POLY[0]], k)
    d.line(closed_nib, fill=(120, 53, 15, 255), width=max(1, int(2.4 * k)), joint="curve")
    d.line(_scale_pts([_PEN_SLIT_START, _PEN_SLIT_END], k), fill=(120, 53, 15, 255), width=max(1, int(2.2 * k)))
    hx, hy = _PEN_HOLE_CENTER[0] * k, _PEN_HOLE_CENTER[1] * k
    hr = 3.6 * k
    d.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=(120, 53, 15, 255))

    # ── 9. Aile droite tendue agrippant le stylo-plume ──────────────────────
    rw_pts = _scale_pts(_bezier_loop(_RIGHT_WING_SEGS, steps=18), k)
    _draw_outlined_poly(img, rw_pts, fill=(13, 19, 33, 255), outline=(64, 79, 102, 255), outline_w=2.4 * k)
    _composite_masked_blur(
        img,
        _poly_mask((s, s), rw_pts),
        (148, 163, 184, 105),
        lambda od, c: od.ellipse([176 * k, 107 * k, 218 * k, 127 * k], fill=c),
        blur_radius=3.0 * k,
    )

    # ── 10. Yeux & Lunettes dorées (strictement symétriques autour de _CX=113)
    d = ImageDraw.Draw(img)
    l_eye = [75 * k, 49 * k, 107 * k, 85 * k]
    r_eye = [119 * k, 49 * k, 151 * k, 85 * k]
    d.ellipse(l_eye, fill=(255, 255, 255, 255))
    d.ellipse(r_eye, fill=(255, 255, 255, 255))
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), l_eye),
        (148, 163, 184, 85),
        lambda od, c: od.ellipse([73 * k, 73 * k, 109 * k, 91 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        _ellipse_mask((s, s), r_eye),
        (148, 163, 184, 85),
        lambda od, c: od.ellipse([117 * k, 73 * k, 153 * k, 91 * k], fill=c),
        blur_radius=2.5 * k,
    )
    d = ImageDraw.Draw(img)
    d.ellipse([90 * k, 62 * k, 102 * k, 77 * k], fill=(10, 14, 22, 255))
    d.ellipse([134 * k, 62 * k, 146 * k, 77 * k], fill=(10, 14, 22, 255))
    d.ellipse([93 * k, 64 * k, 97.5 * k, 69 * k], fill=(255, 255, 255, 255))
    d.ellipse([137 * k, 64 * k, 141.5 * k, 69 * k], fill=(255, 255, 255, 255))

    l_gl = [71 * k, 46.5 * k, 110 * k, 85.5 * k]
    r_gl = [116 * k, 46.5 * k, 155 * k, 85.5 * k]
    gl_sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gsd = ImageDraw.Draw(gl_sh)
    gsd.ellipse([71 * k, 48.5 * k, 110 * k, 87.5 * k], outline=(15, 23, 42, 60), width=max(3, int(8.6 * k)))
    gsd.ellipse([116 * k, 48.5 * k, 155 * k, 87.5 * k], outline=(15, 23, 42, 60), width=max(3, int(8.6 * k)))
    gl_sh = gl_sh.filter(ImageFilter.GaussianBlur(radius=2.0 * k))
    img.alpha_composite(gl_sh)

    glare = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glare)
    gd.ellipse(l_gl, fill=(56, 189, 248, 36))
    gd.ellipse(r_gl, fill=(56, 189, 248, 36))
    gd.line([(80 * k, 55 * k), (88 * k, 63 * k)], fill=(255, 255, 255, 150), width=max(1, int(3.0 * k)))
    gd.line([(125 * k, 55 * k), (133 * k, 63 * k)], fill=(255, 255, 255, 150), width=max(1, int(3.0 * k)))
    img.alpha_composite(glare)

    d = ImageDraw.Draw(img)
    gold_out = (146, 64, 14, 255)
    gold_in = (251, 191, 36, 255)
    ow, iw = max(3, int(8.6 * k)), max(2, int(5.6 * k))
    d.ellipse(l_gl, outline=gold_out, width=ow)
    d.ellipse(r_gl, outline=gold_out, width=ow)
    d.ellipse(l_gl, outline=gold_in, width=iw)
    d.ellipse(r_gl, outline=gold_in, width=iw)
    d.line([(110 * k, 66 * k), (116 * k, 66 * k)], fill=gold_out, width=ow)
    d.line([(110 * k, 66 * k), (116 * k, 66 * k)], fill=gold_in, width=iw)
    d.line([(58 * k, 62 * k), (71 * k, 66 * k)], fill=gold_out, width=max(2, int(5.8 * k)))
    d.line([(58 * k, 62 * k), (71 * k, 66 * k)], fill=gold_in, width=max(2, int(3.8 * k)))
    d.line([(155 * k, 66 * k), (168 * k, 62 * k)], fill=gold_out, width=max(2, int(5.8 * k)))
    d.line([(155 * k, 66 * k), (168 * k, 62 * k)], fill=gold_in, width=max(2, int(3.8 * k)))

    # ── 11. Bec orange glossy + sourire symétrique ──────────────────────────
    beak_pts = _scale_pts(_bezier_loop(_BEAK_SEGS, steps=16), k)
    _draw_outlined_poly(img, beak_pts, fill=(249, 115, 22, 255), outline=(154, 52, 18, 255), outline_w=2.4 * k)
    beak_mask = _poly_mask((s, s), beak_pts)
    _composite_masked_blur(
        img,
        beak_mask,
        (254, 240, 138, 190),
        lambda od, c: od.ellipse([92 * k, 86 * k, 134 * k, 102 * k], fill=c),
        blur_radius=2.5 * k,
    )
    _composite_masked_blur(
        img,
        beak_mask,
        (194, 65, 12, 135),
        lambda od, c: od.ellipse([84 * k, 108 * k, 142 * k, 130 * k], fill=c),
        blur_radius=3.0 * k,
    )
    d = ImageDraw.Draw(img)
    d.arc([90 * k, 96 * k, 136 * k, 118 * k], start=18, end=162, fill=(124, 45, 18, 235), width=max(1, int(2.4 * k)))

    # ── 12. Ombre du béret sur la tête + Béret français bleu roi ────────────
    _composite_masked_blur(
        img,
        body_mask,
        (3, 7, 18, 170),
        lambda od, c: od.polygon(
            _scale_pts(_rotate_pts([(62, 47), (160, 46), (158, 60), (64, 60)], 112, 38, -5), k),
            fill=c,
        ),
        blur_radius=2.8 * k,
    )
    _draw_outlined_poly(
        img,
        _scale_pts(_BERET_STEM_POLY, k),
        fill=(30, 58, 138, 255),
        outline=(23, 37, 84, 255),
        outline_w=2.0 * k,
    )
    beret_pts = _scale_pts(_bezier_loop(_BERET_SEGS, steps=20), k)
    _draw_outlined_poly(img, beret_pts, fill=(37, 99, 235, 255), outline=(30, 58, 138, 255), outline_w=2.6 * k)
    beret_mask = _poly_mask((s, s), beret_pts)
    _composite_masked_blur(
        img,
        beret_mask,
        (191, 219, 254, 185),
        lambda od, c: od.ellipse([66 * k, 15 * k, 142 * k, 36 * k], fill=c),
        blur_radius=4.5 * k,
    )
    _composite_masked_blur(
        img,
        beret_mask,
        (30, 58, 138, 155),
        lambda od, c: od.ellipse([48 * k, 38 * k, 162 * k, 58 * k], fill=c),
        blur_radius=3.5 * k,
    )
    _draw_outlined_poly(
        img,
        _scale_pts(_bezier_loop(_BERET_BAND_SEGS, steps=16), k),
        fill=(30, 64, 175, 255),
        outline=(23, 37, 84, 255),
        outline_w=2.0 * k,
    )

    # ── 13. Pastille d'état en bas à droite ─────────────────────────────────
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
    """Retourne le logo vectoriel SVG « Tux Professeur » (fond transparent, inspiré TuxGuitar)."""
    body_d = _segs_to_svg_path(_BODY_SEGS)
    belly_d = _segs_to_svg_path(_BELLY_SEGS)
    lwing_d = _segs_to_svg_path(_LEFT_WING_SEGS)
    lgrip_d = _segs_to_svg_path(_LEFT_GRIP_SEGS)
    rwing_d = _segs_to_svg_path(_RIGHT_WING_SEGS)
    lfoot_d = _segs_to_svg_path(_webbed_foot_segs(81.0, 219.0, flip=-1.0))
    rfoot_d = _segs_to_svg_path(_webbed_foot_segs(145.0, 219.0, flip=1.0))
    beak_d = _segs_to_svg_path(_BEAK_SEGS)
    beret_d = _segs_to_svg_path(_BERET_SEGS)
    beret_band_d = _segs_to_svg_path(_BERET_BAND_SEGS)
    book_left_d = _segs_to_svg_path(_BOOK_LEFT_PAGE_SEGS)
    book_right_d = _segs_to_svg_path(_BOOK_RIGHT_PAGE_SEGS)

    book_lines: list[str] = []
    sp1, sp2 = _rotate_pts([(55, 138), (60, 189)], 57, 163, -7)
    book_lines.append(
        f'  <line x1="{sp1[0]:.2f}" y1="{sp1[1]:.2f}" x2="{sp2[0]:.2f}" y2="{sp2[1]:.2f}" stroke="#B45309" stroke-opacity="0.78" stroke-width="2.2" stroke-linecap="round"/>'
    )
    for idx, yy in enumerate((148, 158, 168, 177)):
        p1, p2 = _rotate_pts([(26, yy + 1), (49, yy - 1)], 57, 163, -7)
        book_lines.append(
            f'  <line x1="{p1[0]:.2f}" y1="{p1[1]:.2f}" x2="{p2[0]:.2f}" y2="{p2[1]:.2f}" stroke="#64748B" stroke-opacity="0.85" stroke-width="2.6" stroke-linecap="round"/>'
        )
        p3, p4 = _rotate_pts([(64, yy - 3), (87, yy - 5)], 57, 163, -7)
        col = "#DC2626" if idx == 1 else "#64748B"
        op = "1.0" if idx == 1 else "0.85"
        sw = "4.0" if idx == 1 else "2.6"
        book_lines.append(
            f'  <line x1="{p3[0]:.2f}" y1="{p3[1]:.2f}" x2="{p4[0]:.2f}" y2="{p4[1]:.2f}" stroke="{col}" stroke-opacity="{op}" stroke-width="{sw}" stroke-linecap="round"/>'
        )
    book_lines_svg = "\n".join(book_lines)
    pen_sh_poly = _pts_to_svg_poly(_PEN_SHADOW_POLY)
    book_sh_poly = _pts_to_svg_poly(_rotate_pts([(17, 143), (103, 131), (109, 194), (23, 206)], 57, 163, -7))

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256" role="img" aria-label="Tuxthographe — Tux Professeur">
  <title>Tuxthographe — Tux Professeur</title>
  <defs>
    <radialGradient id="headSheen" cx="50%" cy="22%" r="45%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="bellyShade" cx="50%" cy="40%" r="58%">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="76%" stop-color="#F8FAFC"/>
      <stop offset="100%" stop-color="#CBD5E1"/>
    </radialGradient>
    <linearGradient id="amberGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FDE047"/>
      <stop offset="45%" stop-color="#F59E0B"/>
      <stop offset="100%" stop-color="#C2410C"/>
    </linearGradient>
    <linearGradient id="beakGrad" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#FDE047"/>
      <stop offset="48%" stop-color="#F97316"/>
      <stop offset="100%" stop-color="#C2410C"/>
    </linearGradient>
    <linearGradient id="beretGrad" x1="20%" y1="0%" x2="60%" y2="100%">
      <stop offset="0%" stop-color="#93C5FD"/>
      <stop offset="35%" stop-color="#2563EB"/>
      <stop offset="100%" stop-color="#1E3A8A"/>
    </linearGradient>
    <linearGradient id="penRedGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#F87171"/>
      <stop offset="45%" stop-color="#DC2626"/>
      <stop offset="100%" stop-color="#7F1D1D"/>
    </linearGradient>
    <linearGradient id="goldNibGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FEF08A"/>
      <stop offset="55%" stop-color="#FBBF24"/>
      <stop offset="100%" stop-color="#D97706"/>
    </linearGradient>
    <radialGradient id="shadowGrad" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#0F172A" stop-opacity="0.24"/>
      <stop offset="100%" stop-color="#0F172A" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="bodyClip">
      <path d="{body_d}"/>
    </clipPath>
  </defs>

  <!-- Ombre douce au sol -->
  <ellipse cx="113" cy="232" rx="77" ry="11" fill="url(#shadowGrad)"/>

  <!-- Aile gauche -->
  <path d="{lwing_d}" fill="#0D1321" stroke="#404F66" stroke-width="2.4" stroke-linejoin="round"/>

  <!-- Silhouette corps & tête -->
  <path d="{body_d}" fill="#0D1321" stroke="#404F66" stroke-width="2.4" stroke-linejoin="round"/>
  <path d="{body_d}" fill="url(#headSheen)"/>

  <!-- Ventre blanc 3D -->
  <path d="{belly_d}" fill="url(#bellyShade)"/>

  <!-- Ombres portées sur le corps/ventre -->
  <g clip-path="url(#bodyClip)">
    <ellipse cx="113" cy="140" rx="25" ry="9" fill="#0F172A" fill-opacity="0.22"/>
    <polygon points="{pen_sh_poly}" fill="#0F172A" fill-opacity="0.25"/>
    <polygon points="{book_sh_poly}" fill="#0F172A" fill-opacity="0.26"/>
  </g>

  <!-- Pattes palmées ambre-or symétriques -->
  <path d="{lfoot_d}" fill="url(#amberGrad)" stroke="#9A3412" stroke-width="2.3" stroke-linejoin="round"/>
  <line x1="72" y1="224" x2="70.92" y2="234" stroke="#9A3412" stroke-opacity="0.68" stroke-width="1.9" stroke-linecap="round"/>
  <line x1="89" y1="224" x2="89.96" y2="234" stroke="#9A3412" stroke-opacity="0.68" stroke-width="1.9" stroke-linecap="round"/>
  <path d="{rfoot_d}" fill="url(#amberGrad)" stroke="#9A3412" stroke-width="2.3" stroke-linejoin="round"/>
  <line x1="136" y1="224" x2="134.92" y2="234" stroke="#9A3412" stroke-opacity="0.68" stroke-width="1.9" stroke-linecap="round"/>
  <line x1="153" y1="224" x2="153.96" y2="234" stroke="#9A3412" stroke-opacity="0.68" stroke-width="1.9" stroke-linecap="round"/>

  <!-- Nœud papillon bordeaux symétrique -->
  <polygon points="113,134 93,125 91,143" fill="#BE123C" stroke="#640C22" stroke-width="2.0" stroke-linejoin="round"/>
  <polygon points="113,134 133,125 135,143" fill="#BE123C" stroke="#640C22" stroke-width="2.0" stroke-linejoin="round"/>
  <circle cx="113" cy="134" r="6" fill="#E11D48" stroke="#640C22" stroke-width="2.0"/>

  <!-- Livre ouvert de français tenu par l'aile gauche -->
  <polygon points="{_pts_to_svg_poly(_BOOK_COVER_POLY)}" fill="#881337" stroke="#4C0519" stroke-width="2.6" stroke-linejoin="round"/>
  <path d="{book_left_d}" fill="#FEF3C7" stroke="#92400E" stroke-width="1.8" stroke-linejoin="round"/>
  <path d="{book_right_d}" fill="#FFFBEB" stroke="#92400E" stroke-width="1.8" stroke-linejoin="round"/>
{book_lines_svg}
  <polygon points="{_pts_to_svg_poly(_BOOK_RIBBON_POLY)}" fill="#DC2626" stroke="#7F1D1D" stroke-width="1.8" stroke-linejoin="round"/>
  <path d="{lgrip_d}" fill="#0D1321" stroke="#404F66" stroke-width="2.2" stroke-linejoin="round"/>

  <!-- Gros stylo-plume rouge laqué & or symétrique -->
  <polygon points="{_pts_to_svg_poly(_PEN_END_POLY)}" fill="#F59E0B" stroke="#78350F" stroke-width="2.2" stroke-linejoin="round"/>
  <polygon points="{_pts_to_svg_poly(_PEN_BARREL_POLY)}" fill="url(#penRedGrad)" stroke="#7F1D1D" stroke-width="2.6" stroke-linejoin="round"/>
  <polygon points="{_pts_to_svg_poly(_PEN_HIGHLIGHT_POLY)}" fill="#FECACA" fill-opacity="0.82"/>
  <ellipse cx="187" cy="132" rx="22" ry="16" fill="#450A0A" fill-opacity="0.45"/>
  <polygon points="{_pts_to_svg_poly(_PEN_RING_POLY)}" fill="#FBBF24" stroke="#78350F" stroke-width="2.2" stroke-linejoin="round"/>
  <polygon points="{_pts_to_svg_poly(_PEN_NIB_POLY)}" fill="url(#goldNibGrad)" stroke="#78350F" stroke-width="2.4" stroke-linejoin="round"/>
  <line x1="{_PEN_SLIT_START[0]:.2f}" y1="{_PEN_SLIT_START[1]:.2f}" x2="{_PEN_SLIT_END[0]:.2f}" y2="{_PEN_SLIT_END[1]:.2f}" stroke="#78350F" stroke-width="2.2" stroke-linecap="round"/>
  <circle cx="{_PEN_HOLE_CENTER[0]:.2f}" cy="{_PEN_HOLE_CENTER[1]:.2f}" r="3.6" fill="#78350F"/>

  <!-- Aile droite tendue agrippant le stylo -->
  <path d="{rwing_d}" fill="#0D1321" stroke="#404F66" stroke-width="2.4" stroke-linejoin="round"/>

  <!-- Yeux expressifs symétriques -->
  <ellipse cx="91" cy="67" rx="16" ry="18" fill="#FFFFFF"/>
  <ellipse cx="135" cy="67" rx="16" ry="18" fill="#FFFFFF"/>
  <ellipse cx="96" cy="69.5" rx="6" ry="7.5" fill="#0A0E16"/>
  <ellipse cx="140" cy="69.5" rx="6" ry="7.5" fill="#0A0E16"/>
  <circle cx="95.2" cy="66.5" r="2.3" fill="#FFFFFF"/>
  <circle cx="139.2" cy="66.5" r="2.3" fill="#FFFFFF"/>

  <!-- Lunettes dorées symétriques -->
  <circle cx="90.5" cy="66" r="19.5" fill="#38BDF8" fill-opacity="0.14" stroke="#92400E" stroke-width="8.6"/>
  <circle cx="135.5" cy="66" r="19.5" fill="#38BDF8" fill-opacity="0.14" stroke="#92400E" stroke-width="8.6"/>
  <circle cx="90.5" cy="66" r="19.5" fill="none" stroke="#FBBF24" stroke-width="5.6"/>
  <circle cx="135.5" cy="66" r="19.5" fill="none" stroke="#FBBF24" stroke-width="5.6"/>
  <line x1="80" y1="55" x2="88" y2="63" stroke="#FFFFFF" stroke-opacity="0.58" stroke-width="3.0" stroke-linecap="round"/>
  <line x1="125" y1="55" x2="133" y2="63" stroke="#FFFFFF" stroke-opacity="0.58" stroke-width="3.0" stroke-linecap="round"/>
  <line x1="110" y1="66" x2="116" y2="66" stroke="#92400E" stroke-width="8.6" stroke-linecap="round"/>
  <line x1="110" y1="66" x2="116" y2="66" stroke="#FBBF24" stroke-width="5.6" stroke-linecap="round"/>
  <line x1="58" y1="62" x2="71" y2="66" stroke="#92400E" stroke-width="5.8" stroke-linecap="round"/>
  <line x1="58" y1="62" x2="71" y2="66" stroke="#FBBF24" stroke-width="3.8" stroke-linecap="round"/>
  <line x1="155" y1="66" x2="168" y2="62" stroke="#92400E" stroke-width="5.8" stroke-linecap="round"/>
  <line x1="155" y1="66" x2="168" y2="62" stroke="#FBBF24" stroke-width="3.8" stroke-linecap="round"/>

  <!-- Bec orange glossy symétrique -->
  <path d="{beak_d}" fill="url(#beakGrad)" stroke="#9A3412" stroke-width="2.4" stroke-linejoin="round"/>
  <path d="M 92 108 Q 113 121 134 108" fill="none" stroke="#7C2D12" stroke-opacity="0.9" stroke-width="2.4" stroke-linecap="round"/>

  <!-- Béret français bleu roi -->
  <polygon points="{_pts_to_svg_poly(_BERET_STEM_POLY)}" fill="#1E3A8A" stroke="#172554" stroke-width="2.0" stroke-linejoin="round"/>
  <path d="{beret_d}" fill="url(#beretGrad)" stroke="#1E3A8A" stroke-width="2.6" stroke-linejoin="round"/>
  <path d="{beret_band_d}" fill="#1E40AF" stroke="#172554" stroke-width="2.0" stroke-linejoin="round"/>
</svg>
"""


def render_tux_android_vector_xml() -> str:
    """Retourne le VectorDrawable Android `ic_tux_professor.xml` aligné sur le SVG."""
    body_d = _segs_to_svg_path(_BODY_SEGS)
    belly_d = _segs_to_svg_path(_BELLY_SEGS)
    lwing_d = _segs_to_svg_path(_LEFT_WING_SEGS)
    lgrip_d = _segs_to_svg_path(_LEFT_GRIP_SEGS)
    rwing_d = _segs_to_svg_path(_RIGHT_WING_SEGS)
    lfoot_d = _segs_to_svg_path(_webbed_foot_segs(81.0, 219.0, flip=-1.0))
    rfoot_d = _segs_to_svg_path(_webbed_foot_segs(145.0, 219.0, flip=1.0))
    beak_d = _segs_to_svg_path(_BEAK_SEGS)
    beret_d = _segs_to_svg_path(_BERET_SEGS)
    beret_band_d = _segs_to_svg_path(_BERET_BAND_SEGS)
    book_left_d = _segs_to_svg_path(_BOOK_LEFT_PAGE_SEGS)
    book_right_d = _segs_to_svg_path(_BOOK_RIGHT_PAGE_SEGS)

    def _poly_d(pts: list[_Point]) -> str:
        return "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"

    book_lines: list[str] = []
    sp1, sp2 = _rotate_pts([(55, 138), (60, 189)], 57, 163, -7)
    book_lines.append(
        f'    <path\n        android:pathData="M{sp1[0]:.2f},{sp1[1]:.2f} L{sp2[0]:.2f},{sp2[1]:.2f}"\n        android:strokeWidth="2.2"\n        android:strokeColor="#B45309"\n        android:strokeLineCap="round" />'
    )
    for idx, yy in enumerate((148, 158, 168, 177)):
        p1, p2 = _rotate_pts([(26, yy + 1), (49, yy - 1)], 57, 163, -7)
        book_lines.append(
            f'    <path\n        android:pathData="M{p1[0]:.2f},{p1[1]:.2f} L{p2[0]:.2f},{p2[1]:.2f}"\n        android:strokeWidth="2.6"\n        android:strokeColor="#64748B"\n        android:strokeLineCap="round" />'
        )
        p3, p4 = _rotate_pts([(64, yy - 3), (87, yy - 5)], 57, 163, -7)
        col = "#DC2626" if idx == 1 else "#64748B"
        sw = "4.0" if idx == 1 else "2.6"
        book_lines.append(
            f'    <path\n        android:pathData="M{p3[0]:.2f},{p3[1]:.2f} L{p4[0]:.2f},{p4[1]:.2f}"\n        android:strokeWidth="{sw}"\n        android:strokeColor="{col}"\n        android:strokeLineCap="round" />'
        )
    book_lines_xml = "\n".join(book_lines)
    pen_sh_d = _poly_d(_PEN_SHADOW_POLY)
    book_sh_d = _poly_d(_rotate_pts([(17, 143), (103, 131), (109, 194), (23, 206)], 57, 163, -7))
    hx, hy = _PEN_HOLE_CENTER

    return f"""<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="256dp"
    android:height="256dp"
    android:viewportWidth="256"
    android:viewportHeight="256">

    <!-- Ombre douce au sol -->
    <path
        android:fillAlpha="0.20"
        android:fillColor="#0F172A"
        android:pathData="M36,232 a77,11 0 1,0 154,0 a77,11 0 1,0 -154,0" />

    <!-- Aile gauche -->
    <path
        android:fillColor="#0D1321"
        android:strokeWidth="2.4"
        android:strokeColor="#404F66"
        android:strokeLineJoin="round"
        android:pathData="{lwing_d}" />

    <!-- Corps & tête -->
    <path
        android:fillColor="#0D1321"
        android:strokeWidth="2.4"
        android:strokeColor="#404F66"
        android:strokeLineJoin="round"
        android:pathData="{body_d}" />

    <!-- Ventre blanc -->
    <path
        android:fillColor="#F8FAFC"
        android:pathData="{belly_d}" />

    <!-- Ombres portées sur le ventre -->
    <path
        android:fillAlpha="0.22"
        android:fillColor="#0F172A"
        android:pathData="M88,140 a25,9 0 1,0 50,0 a25,9 0 1,0 -50,0" />
    <path
        android:fillAlpha="0.24"
        android:fillColor="#0F172A"
        android:pathData="{pen_sh_d}" />
    <path
        android:fillAlpha="0.24"
        android:fillColor="#0F172A"
        android:pathData="{book_sh_d}" />

    <!-- Pattes palmées ambre-or symétriques -->
    <path
        android:fillColor="#F59E0B"
        android:strokeWidth="2.3"
        android:strokeColor="#9A3412"
        android:strokeLineJoin="round"
        android:pathData="{lfoot_d}" />
    <path
        android:fillColor="#F59E0B"
        android:strokeWidth="2.3"
        android:strokeColor="#9A3412"
        android:strokeLineJoin="round"
        android:pathData="{rfoot_d}" />

    <!-- Nœud papillon bordeaux symétrique -->
    <path
        android:fillColor="#BE123C"
        android:strokeWidth="2.0"
        android:strokeColor="#640C22"
        android:strokeLineJoin="round"
        android:pathData="M113,134 L93,125 L91,143 Z" />
    <path
        android:fillColor="#BE123C"
        android:strokeWidth="2.0"
        android:strokeColor="#640C22"
        android:strokeLineJoin="round"
        android:pathData="M113,134 L133,125 L135,143 Z" />
    <path
        android:fillColor="#E11D48"
        android:strokeWidth="2.0"
        android:strokeColor="#640C22"
        android:pathData="M107,134 a6,6 0 1,0 12,0 a6,6 0 1,0 -12,0" />

    <!-- Livre ouvert de français tenu par l'aile gauche -->
    <path
        android:fillColor="#881337"
        android:strokeWidth="2.6"
        android:strokeColor="#4C0519"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_BOOK_COVER_POLY)}" />
    <path
        android:fillColor="#FEF3C7"
        android:strokeWidth="1.8"
        android:strokeColor="#92400E"
        android:strokeLineJoin="round"
        android:pathData="{book_left_d}" />
    <path
        android:fillColor="#FFFBEB"
        android:strokeWidth="1.8"
        android:strokeColor="#92400E"
        android:strokeLineJoin="round"
        android:pathData="{book_right_d}" />
{book_lines_xml}
    <path
        android:fillColor="#DC2626"
        android:strokeWidth="1.8"
        android:strokeColor="#7F1D1D"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_BOOK_RIBBON_POLY)}" />
    <path
        android:fillColor="#0D1321"
        android:strokeWidth="2.2"
        android:strokeColor="#404F66"
        android:strokeLineJoin="round"
        android:pathData="{lgrip_d}" />

    <!-- Gros stylo-plume rouge & or symétrique -->
    <path
        android:fillColor="#F59E0B"
        android:strokeWidth="2.2"
        android:strokeColor="#78350F"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_PEN_END_POLY)}" />
    <path
        android:fillColor="#DC2626"
        android:strokeWidth="2.6"
        android:strokeColor="#7F1D1D"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_PEN_BARREL_POLY)}" />
    <path
        android:fillAlpha="0.82"
        android:fillColor="#FECACA"
        android:pathData="{_poly_d(_PEN_HIGHLIGHT_POLY)}" />
    <path
        android:fillColor="#FBBF24"
        android:strokeWidth="2.2"
        android:strokeColor="#78350F"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_PEN_RING_POLY)}" />
    <path
        android:fillColor="#FDE047"
        android:strokeWidth="2.4"
        android:strokeColor="#78350F"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_PEN_NIB_POLY)}" />
    <path
        android:fillColor="#F59E0B"
        android:pathData="{_poly_d(_PEN_NIB_SHADE_POLY)}" />
    <path
        android:pathData="M{_PEN_SLIT_START[0]:.2f},{_PEN_SLIT_START[1]:.2f} L{_PEN_SLIT_END[0]:.2f},{_PEN_SLIT_END[1]:.2f}"
        android:strokeWidth="2.2"
        android:strokeColor="#78350F"
        android:strokeLineCap="round" />
    <path
        android:fillColor="#78350F"
        android:pathData="M{hx - 3.6:.2f},{hy:.2f} a3.6,3.6 0 1,0 7.2,0 a3.6,3.6 0 1,0 -7.2,0" />

    <!-- Aile droite tendue -->
    <path
        android:fillColor="#0D1321"
        android:strokeWidth="2.4"
        android:strokeColor="#404F66"
        android:strokeLineJoin="round"
        android:pathData="{rwing_d}" />

    <!-- Yeux expressifs symétriques -->
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M75,67 a16,18 0 1,0 32,0 a16,18 0 1,0 -32,0" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M119,67 a16,18 0 1,0 32,0 a16,18 0 1,0 -32,0" />
    <path
        android:fillColor="#0A0E16"
        android:pathData="M90,69.5 a6,7.5 0 1,0 12,0 a6,7.5 0 1,0 -12,0" />
    <path
        android:fillColor="#0A0E16"
        android:pathData="M134,69.5 a6,7.5 0 1,0 12,0 a6,7.5 0 1,0 -12,0" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M93,66.5 a2.3,2.3 0 1,0 4.6,0 a2.3,2.3 0 1,0 -4.6,0" />
    <path
        android:fillColor="#FFFFFF"
        android:pathData="M137,66.5 a2.3,2.3 0 1,0 4.6,0 a2.3,2.3 0 1,0 -4.6,0" />

    <!-- Lunettes dorées symétriques -->
    <path
        android:fillAlpha="0.14"
        android:fillColor="#38BDF8"
        android:pathData="M71,66 a19.5,19.5 0 1,0 39,0 a19.5,19.5 0 1,0 -39,0"
        android:strokeWidth="8.6"
        android:strokeColor="#92400E" />
    <path
        android:fillAlpha="0.14"
        android:fillColor="#38BDF8"
        android:pathData="M116,66 a19.5,19.5 0 1,0 39,0 a19.5,19.5 0 1,0 -39,0"
        android:strokeWidth="8.6"
        android:strokeColor="#92400E" />
    <path
        android:pathData="M71,66 a19.5,19.5 0 1,0 39,0 a19.5,19.5 0 1,0 -39,0"
        android:strokeWidth="5.6"
        android:strokeColor="#FBBF24" />
    <path
        android:pathData="M116,66 a19.5,19.5 0 1,0 39,0 a19.5,19.5 0 1,0 -39,0"
        android:strokeWidth="5.6"
        android:strokeColor="#FBBF24" />
    <path
        android:pathData="M110,66 L116,66"
        android:strokeWidth="8.6"
        android:strokeColor="#92400E"
        android:strokeLineCap="round" />
    <path
        android:pathData="M110,66 L116,66"
        android:strokeWidth="5.6"
        android:strokeColor="#FBBF24"
        android:strokeLineCap="round" />
    <path
        android:pathData="M58,62 L71,66"
        android:strokeWidth="5.8"
        android:strokeColor="#92400E"
        android:strokeLineCap="round" />
    <path
        android:pathData="M58,62 L71,66"
        android:strokeWidth="3.8"
        android:strokeColor="#FBBF24"
        android:strokeLineCap="round" />
    <path
        android:pathData="M155,66 L168,62"
        android:strokeWidth="5.8"
        android:strokeColor="#92400E"
        android:strokeLineCap="round" />
    <path
        android:pathData="M155,66 L168,62"
        android:strokeWidth="3.8"
        android:strokeColor="#FBBF24"
        android:strokeLineCap="round" />

    <!-- Bec orange souriant symétrique -->
    <path
        android:fillColor="#F97316"
        android:strokeWidth="2.4"
        android:strokeColor="#9A3412"
        android:strokeLineJoin="round"
        android:pathData="{beak_d}" />
    <path
        android:pathData="M92,108 Q113,121 134,108"
        android:strokeWidth="2.4"
        android:strokeColor="#7C2D12"
        android:strokeLineCap="round" />

    <!-- Béret français bleu roi -->
    <path
        android:fillColor="#1E3A8A"
        android:strokeWidth="2.0"
        android:strokeColor="#172554"
        android:strokeLineJoin="round"
        android:pathData="{_poly_d(_BERET_STEM_POLY)}" />
    <path
        android:fillColor="#2563EB"
        android:strokeWidth="2.6"
        android:strokeColor="#1E3A8A"
        android:strokeLineJoin="round"
        android:pathData="{beret_d}" />
    <path
        android:fillColor="#1E40AF"
        android:strokeWidth="2.0"
        android:strokeColor="#172554"
        android:strokeLineJoin="round"
        android:pathData="{beret_band_d}" />
</vector>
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
