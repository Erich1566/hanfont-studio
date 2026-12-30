"""Parametric Chinese stroke geometry engine (v1.0).

Generates low-node, publication-grade cubic Bézier contours in top-down 1000x1000
design coordinates and converts them into Font UPM (Y-up) or SVG path strings.

Key v1.0 improvements:
- Structure field (face_ratio, aspect_ratio, center_tightness, center_of_gravity,
  slant_deg) is applied to skeleton control points *before* stroking so stroke
  weights stay 100% faithful.
- Unified spine + terminal builder: Songti/Diaoban/Fangsong/Kaishu terminals and
  tilt_deg work seamlessly with h_arch/v_bow and custom c0 nodes.
- Analytical low-node cubic Bézier ribbon fitting (cuts control points by ~75%
  compared to polyline-with-fillets).
- Single-contour corners (hengzhe, shuzhe, hengzhegou, shuwangou) with exact
  outward shoulder geometry and smooth inner corner rounding.
- Optional per-stroke width_profile override from extracted image style templates.
- Automatic per-glyph density compensation for uniform visual gray value.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from hanfont.styles import FontStyle

Point = Tuple[float, float]
Command = Tuple[str, List[Point]]
Contour = List[Command]

_KAPPA = 0.5522847498  # Exact cubic Bézier quarter-circle handle factor


# ---------------------------------------------------------------------------
# Basic vector & curve math
# ---------------------------------------------------------------------------

def _vec(p0: Point, p1: Point) -> Tuple[float, float, float]:
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return 1.0, 0.0, 0.0
    return dx / length, dy / length, length


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_pt(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _norm(dx: float, dy: float) -> Point:
    ln = math.hypot(dx, dy)
    if ln < 1e-6:
        return (1.0, 0.0)
    return (dx / ln, dy / ln)


def _quad_pt(p0: Point, p1: Point, p2: Point, t: float) -> Point:
    u = 1.0 - t
    return (
        u * u * p0[0] + 2.0 * u * t * p1[0] + t * t * p2[0],
        u * u * p0[1] + 2.0 * u * t * p1[1] + t * t * p2[1],
    )


def _cubic_pt(p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Point:
    u = 1.0 - t
    return (
        u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
        u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1],
    )


def _sample_profile(profile: Optional[Sequence[float]], t: float) -> float:
    """Linearly interpolate a normalized width profile array at t in [0, 1]."""
    if not profile:
        return 1.0
    n = len(profile)
    if n == 1:
        return float(profile[0])
    tt = max(0.0, min(1.0, t)) * (n - 1)
    idx = min(n - 2, int(tt))
    frac = tt - idx
    return float(profile[idx]) * (1.0 - frac) + float(profile[idx + 1]) * frac


def _template_profile(style_template: Optional[Dict[str, Any]], stroke_type: str) -> Optional[List[float]]:
    if not isinstance(style_template, dict):
        return None
    profiles = style_template.get("width_profiles")
    if not isinstance(profiles, dict):
        return None
    prof = profiles.get(stroke_type)
    if isinstance(prof, list) and len(prof) >= 2:
        return [float(x) for x in prof]
    return None


# ---------------------------------------------------------------------------
# Low-node cubic Bézier fitting for smooth stroke edges
# ---------------------------------------------------------------------------

def _fit_single_cubic_pts(pts: Sequence[Point]) -> Tuple[Point, Point, Point]:
    """Fit one cubic Bézier (c1, c2, end) to a polyline pts[0..n-1] using
    chord-length parameterization and least-squares handle estimation."""
    n = len(pts)
    p0 = pts[0]
    p3 = pts[-1]
    if n <= 2:
        return (_lerp_pt(p0, p3, 1.0 / 3.0), _lerp_pt(p0, p3, 2.0 / 3.0), p3)

    # Chord-length parameters
    dists = [0.0]
    for i in range(1, n):
        dists.append(dists[-1] + _dist(pts[i - 1], pts[i]))
    total = dists[-1]
    if total < 1e-5:
        return (p0, p3, p3)
    ts = [d / total for d in dists]

    # Least-squares solve for C1, C2 directly (2x2 linear system, same for X and Y)
    a11 = a12 = a22 = 0.0
    bx1 = by1 = bx2 = by2 = 0.0
    for i in range(1, n - 1):
        t = ts[i]
        u = 1.0 - t
        b0 = u * u * u
        b1 = 3.0 * u * u * t
        b2 = 3.0 * u * t * t
        b3 = t * t * t
        rx = pts[i][0] - b0 * p0[0] - b3 * p3[0]
        ry = pts[i][1] - b0 * p0[1] - b3 * p3[1]
        a11 += b1 * b1
        a12 += b1 * b2
        a22 += b2 * b2
        bx1 += b1 * rx
        by1 += b1 * ry
        bx2 += b2 * rx
        by2 += b2 * ry

    det = a11 * a22 - a12 * a12
    if abs(det) < 1e-8:
        return (_lerp_pt(p0, p3, 1.0 / 3.0), _lerp_pt(p0, p3, 2.0 / 3.0), p3)

    c1 = ((a22 * bx1 - a12 * bx2) / det, (a22 * by1 - a12 * by2) / det)
    c2 = ((-a12 * bx1 + a11 * bx2) / det, (-a12 * by1 + a11 * by2) / det)

    # Sanity clamp: prevent wild overshoot if points are nearly collinear
    chord = _dist(p0, p3)
    limit = max(chord * 1.4, total * 1.2, 40.0)
    if _dist(p0, c1) > limit or _dist(p3, c2) > limit:
        return (_lerp_pt(p0, p3, 1.0 / 3.0), _lerp_pt(p0, p3, 2.0 / 3.0), p3)
    return (c1, c2, p3)


def _max_cubic_error(pts: Sequence[Point], c1: Point, c2: Point) -> Tuple[float, int]:
    p0, p3 = pts[0], pts[-1]
    n = len(pts)
    dists = [0.0]
    for i in range(1, n):
        dists.append(dists[-1] + _dist(pts[i - 1], pts[i]))
    total = dists[-1] or 1.0
    max_err = 0.0
    max_idx = n // 2
    for i in range(1, n - 1):
        t = dists[i] / total
        q = _cubic_pt(p0, c1, c2, p3, t)
        err = _dist(pts[i], q)
        if err > max_err:
            max_err = err
            max_idx = i
    return max_err, max_idx


def _append_smooth_edge(cmds: Contour, pts: Sequence[Point], tol: float = 2.8, max_depth: int = 2) -> None:
    """Append a polyline as 1–3 clean cubic Bézier or line commands (never exploding nodes)."""
    if len(pts) < 2:
        return
    p0, p3 = pts[0], pts[-1]
    if _dist(p0, p3) < 0.8:
        return
    if len(pts) == 2:
        cmds.append(("L", [p3]))
        return

    # Check if nearly straight
    ux, uy, length = _vec(p0, p3)
    max_dev = 0.0
    for p in pts[1:-1]:
        dev = abs((p[0] - p0[0]) * (-uy) + (p[1] - p0[1]) * ux)
        if dev > max_dev:
            max_dev = dev
    if max_dev < 1.2:
        cmds.append(("L", [p3]))
        return

    c1, c2, end = _fit_single_cubic_pts(pts)
    if max_depth <= 0 or len(pts) <= 4:
        cmds.append(("C", [c1, c2, end]))
        return
    err, split_i = _max_cubic_error(pts, c1, c2)
    if err <= tol or split_i <= 1 or split_i >= len(pts) - 2:
        cmds.append(("C", [c1, c2, end]))
    else:
        _append_smooth_edge(cmds, pts[: split_i + 1], tol=tol, max_depth=max_depth - 1)
        _append_smooth_edge(cmds, pts[split_i:], tol=tol, max_depth=max_depth - 1)


def _append_semicircle_cap(
    cmds: Contour,
    p_start: Point,
    p_end: Point,
    out_dir: Point,
) -> None:
    """Append a true 2-cubic semicircular endcap from p_start to p_end bulging along out_dir."""
    mid = ((p_start[0] + p_end[0]) * 0.5, (p_start[1] + p_end[1]) * 0.5)
    r = _dist(p_start, p_end) * 0.5
    if r < 1.0:
        cmds.append(("L", [p_end]))
        return
    ox, oy = _norm(out_dir[0], out_dir[1])
    apex = (mid[0] + ox * r, mid[1] + oy * r)
    # Unit tangent from mid toward p_start and p_end
    sx, sy = _norm(p_start[0] - mid[0], p_start[1] - mid[1])
    ex, ey = _norm(p_end[0] - mid[0], p_end[1] - mid[1])
    k = r * _KAPPA
    # First quarter-circle: p_start -> apex
    c1 = (p_start[0] + ox * k, p_start[1] + oy * k)
    c2 = (apex[0] + sx * k, apex[1] + sy * k)
    cmds.append(("C", [c1, c2, apex]))
    # Second quarter-circle: apex -> p_end
    c3 = (apex[0] + ex * k, apex[1] + ey * k)
    c4 = (p_end[0] + ox * k, p_end[1] + oy * k)
    cmds.append(("C", [c3, c4, p_end]))


def _append_soft_cap(
    cmds: Contour,
    p_start: Point,
    p_end: Point,
    out_dir: Point,
    bulge: float = 0.28,
) -> None:
    """Append a single gentle cubic cap between p_start and p_end bulging along out_dir."""
    r = _dist(p_start, p_end) * 0.5
    if r < 1.0 or bulge <= 0.02:
        cmds.append(("L", [p_end]))
        return
    ox, oy = _norm(out_dir[0], out_dir[1])
    b = r * bulge
    c1 = (p_start[0] + ox * b, p_start[1] + oy * b)
    c2 = (p_end[0] + ox * b, p_end[1] + oy * b)
    cmds.append(("C", [c1, c2, p_end]))


def _poly_to_contour(points: Sequence[Point], corner_radius: float = 0.0) -> Contour:
    """Convert a small polygon into a closed contour with optional selective corner rounding."""
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 3:
        return []

    cleaned: List[Point] = []
    for p in pts:
        if not cleaned or _dist(p, cleaned[-1]) > 0.6:
            cleaned.append(p)
    if len(cleaned) >= 2 and _dist(cleaned[0], cleaned[-1]) <= 0.6:
        cleaned.pop()
    if len(cleaned) < 3:
        return []

    if corner_radius <= 0.03:
        cmds: Contour = [("M", [cleaned[0]])]
        for p in cleaned[1:]:
            cmds.append(("L", [p]))
        cmds.append(("Z", []))
        return cmds

    r_frac = min(0.42, max(0.0, corner_radius * 0.42))
    m = len(cleaned)
    starts: List[Point] = []
    ends: List[Point] = []
    rounded: List[bool] = []
    for i in range(m):
        prev_p = cleaned[(i - 1) % m]
        curr_p = cleaned[i]
        next_p = cleaned[(i + 1) % m]
        v1x, v1y, d1 = _vec(prev_p, curr_p)
        v2x, v2y, d2 = _vec(curr_p, next_p)
        dot = max(-1.0, min(1.0, v1x * v2x + v1y * v2y))
        # Only round actual corners (turning angle > ~22 deg) so smooth chains never explode!
        if dot > 0.92 or min(d1, d2) < 6.0:
            starts.append(curr_p)
            ends.append(curr_p)
            rounded.append(False)
            continue
        rad = min(min(d1, d2) * r_frac, 34.0)
        p_in = _lerp_pt(curr_p, prev_p, rad / d1)
        p_out = _lerp_pt(curr_p, next_p, rad / d2)
        starts.append(p_in)
        ends.append(p_out)
        rounded.append(True)

    cmds = [("M", [ends[-1]])]
    for i in range(m):
        if _dist(cmds[-1][1][-1], starts[i]) > 0.6:
            cmds.append(("L", [starts[i]]))
        if rounded[i]:
            c = cleaned[i]
            p_in, p_out = starts[i], ends[i]
            c1 = (p_in[0] + (2.0 / 3.0) * (c[0] - p_in[0]), p_in[1] + (2.0 / 3.0) * (c[1] - p_in[1]))
            c2 = (p_out[0] + (2.0 / 3.0) * (c[0] - p_out[0]), p_out[1] + (2.0 / 3.0) * (c[1] - p_out[1]))
            cmds.append(("C", [c1, c2, p_out]))
    cmds.append(("Z", []))
    return cmds


def _ribbon_edges(
    spine: Sequence[Point],
    left_hw: Sequence[float],
    right_hw: Sequence[float],
) -> Tuple[List[Point], List[Point], Point, Point]:
    """Compute smooth top/left and bottom/right offset polylines along a 2D spine.
    In Y-down screen coords, for u=(ux,uy), `top_n = (uy, -ux)` (up for rightward heng,
    right for downward shu) and `bot_n = (-uy, ux)` (down for heng, left for shu).
    """
    n = len(spine)
    top_pts: List[Point] = []
    bot_pts: List[Point] = []
    u_start = (1.0, 0.0)
    u_end = (1.0, 0.0)
    for i in range(n):
        if i == 0:
            tx, ty, _ = _vec(spine[0], spine[1])
            u_start = (tx, ty)
        elif i == n - 1:
            tx, ty, _ = _vec(spine[-2], spine[-1])
            u_end = (tx, ty)
        else:
            tx1, ty1, _ = _vec(spine[i - 1], spine[i])
            tx2, ty2, _ = _vec(spine[i], spine[i + 1])
            tx, ty = _norm(tx1 + tx2, ty1 + ty2)
        # top_n = (ty, -tx), bot_n = (-ty, tx)
        top_pts.append((spine[i][0] + ty * left_hw[i], spine[i][1] - tx * left_hw[i]))
        bot_pts.append((spine[i][0] - ty * right_hw[i], spine[i][1] + tx * right_hw[i]))
    return top_pts, bot_pts, u_start, u_end


def _build_ribbon_contour(
    top_pts: Sequence[Point],
    bot_pts: Sequence[Point],
    u_start: Point,
    u_end: Point,
    start_cap: str = "flat",
    end_cap: str = "flat",
    tol: float = 2.6,
) -> Contour:
    """Assemble a clean low-node closed contour from top and bottom offset edges + end caps."""
    if len(top_pts) < 2 or len(bot_pts) < 2:
        return []
    cmds: Contour = [("M", [top_pts[0]])]
    _append_smooth_edge(cmds, top_pts, tol=tol)

    # End cap: top_pts[-1] -> bot_pts[-1]
    if end_cap == "semicircle":
        _append_semicircle_cap(cmds, top_pts[-1], bot_pts[-1], u_end)
    elif end_cap == "soft":
        _append_soft_cap(cmds, top_pts[-1], bot_pts[-1], u_end, bulge=0.45)
    elif end_cap == "pointed":
        tip = _lerp_pt(top_pts[-1], bot_pts[-1], 0.5)
        if _dist(top_pts[-1], tip) > 0.6:
            cmds.append(("L", [tip]))
        if _dist(tip, bot_pts[-1]) > 0.6:
            cmds.append(("L", [bot_pts[-1]]))
    else:
        if _dist(top_pts[-1], bot_pts[-1]) > 0.6:
            cmds.append(("L", [bot_pts[-1]]))

    # Bottom edge reversed: bot_pts[-1] -> bot_pts[0]
    _append_smooth_edge(cmds, list(reversed(bot_pts)), tol=tol)

    # Start cap: bot_pts[0] -> top_pts[0]
    neg_start = (-u_start[0], -u_start[1])
    if start_cap == "semicircle":
        _append_semicircle_cap(cmds, bot_pts[0], top_pts[0], neg_start)
    elif start_cap == "soft":
        _append_soft_cap(cmds, bot_pts[0], top_pts[0], neg_start, bulge=0.45)
    else:
        if _dist(bot_pts[0], top_pts[0]) > 0.6:
            cmds.append(("L", [top_pts[0]]))

    cmds.append(("Z", []))
    return cmds


# ---------------------------------------------------------------------------
# Structure field (pre-applied to skeletons before stroking)
# ---------------------------------------------------------------------------

def transform_point_design(pt: Point, style: FontStyle, advance_width: float = 1000.0) -> Point:
    """Apply face_ratio, aspect_ratio, center_tightness, nonlinear center_of_gravity,
    and slant in 1000x1000 top-down coordinates."""
    cx = advance_width * 0.5
    cy = 500.0
    dx = pt[0] - cx
    dy = pt[1] - cy

    # 1. 中宫收紧 (center_tightness): smooth nonlinear radial compression/expansion
    #    Strongest in the middle band (r ~ 0.35..0.75), gentle near the very edge so
    #    outer frame stays balanced while inner strokes breathe or tighten.
    ct = getattr(style, "center_tightness", 0.0)
    if abs(ct) > 1e-4:
        r_norm = min(1.0, math.hypot(dx / max(1.0, cx), dy / 500.0))
        # Pull factor peaks around mid-radius
        pull = 1.0 - ct * 0.38 * (1.0 - 0.55 * r_norm * r_norm)
        dx *= pull
        dy *= pull

    # 2. Aspect ratio (字形高宽比: >1.0 = taller/slender, <1.0 = wider/squat)
    ar = max(0.75, min(1.30, getattr(style, "aspect_ratio", 1.0)))
    sx = style.face_ratio / math.sqrt(ar)
    sy = style.face_ratio * math.sqrt(ar)
    x = cx + dx * sx
    y = cy + dy * sy

    # 3. Nonlinear center_of_gravity (重心偏移): shifts interior upward/downward while
    #    preserving top/bottom frame anchors so baseline does not drift away.
    cog = style.center_of_gravity
    if abs(cog) > 1e-4:
        y_norm = max(-1.0, min(1.0, (y - cy) / 420.0))
        envelope = max(0.25, 1.0 - 0.65 * y_norm * y_norm)
        y -= cog * 1000.0 * envelope

    # 4. Slant (斜体)
    if abs(style.slant_deg) > 1e-4:
        shear = math.tan(math.radians(style.slant_deg))
        x += (cy - y) * shear

    return (x, y)


def _transform_stroke_skeleton(
    stroke: Dict[str, Any],
    style: FontStyle,
    advance_width: float = 1000.0,
) -> Dict[str, Any]:
    """Return a shallow copy of stroke with all 2D skeleton points transformed by the
    structure field BEFORE stroking, preserving true h_weight/v_weight."""
    out = dict(stroke)
    for k in ("p0", "p1", "p2", "c0", "c1", "c2", "hook", "foot"):
        v = out.get(k)
        if isinstance(v, (list, tuple)) and len(v) == 2:
            tx, ty = transform_point_design((float(v[0]), float(v[1])), style, advance_width=advance_width)
            out[k] = [tx, ty]
    return out


# ---------------------------------------------------------------------------
# Individual stroke generators (unified spine + authentic terminals)
# ---------------------------------------------------------------------------

def _gen_heng(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Horizontal stroke (横) with unified arch + tilt + terminal_family."""
    x0, y0 = float(stroke["p0"][0]), float(stroke["p0"][1])
    x1, y1 = float(stroke["p1"][0]), float(stroke["p1"][1])
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    use_serif = bool(stroke.get("serif", True))
    c0_raw = stroke.get("c0")

    # Apply natural upward tilt on nearly horizontal strokes (even when arch is active!)
    if abs(y1 - y0) < 35.0 and abs(style.tilt_deg) > 1e-3:
        span = x1 - x0
        delta = math.tan(math.radians(style.tilt_deg)) * span * 0.45
        y0 += delta * 0.5
        y1 -= delta * 0.5

    ux, uy, length = _vec((x0, y0), (x1, y1))
    if length < 4.0:
        return []
    top_nx, top_ny = uy, -ux  # UP in Y-down coords

    w = max(12.0, style.h_weight * w_scale)
    hw = w * 0.5
    tf = style.terminal_family

    # Compute spine control point: explicit c0 (if user dragged) OR style.h_arch
    c0: Optional[Point] = None
    if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2:
        c0 = (float(c0_raw[0]), float(c0_raw[1]))
    elif style.h_arch > 0.01 and length > 180.0:
        arch_lift = min(22.0, length * 0.042 * style.h_arch)
        c0 = ((x0 + x1) * 0.5 + top_nx * arch_lift, (y0 + y1) * 0.5 + top_ny * arch_lift)

    n_steps = 10 if c0 is not None else 6
    if c0 is not None:
        spine = [_quad_pt((x0, y0), c0, (x1, y1), i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_lerp_pt((x0, y0), (x1, y1), i / n_steps) for i in range(n_steps + 1)]

    prof = _template_profile(style_template, "heng")
    waist = style.waist_thinning
    press = style.stroke_press

    left_hw: List[float] = []
    right_hw: List[float] = []
    for i in range(n_steps + 1):
        t = i / n_steps
        # Mid-stroke waist thinning (handwriting/brush feel)
        waist_mod = 1.0 - waist * math.sin(math.pi * t) ** 1.3
        # Slight start press / flare
        start_mod = 1.0
        if tf == "heiti_flare":
            start_mod = 1.0 + 0.14 * ((1.0 - t) ** 3 + t ** 3)
        elif tf == "kaishu_brush":
            start_mod = 1.0 + 0.24 * press * ((1.0 - t) ** 2.6) + 0.18 * press * (t ** 2.6)
        elif tf in ("songti_tri", "diaoban_knife", "fangsong_bevel"):
            start_mod = 1.0 + 0.10 * press * ((1.0 - t) ** 3)
        tpl_mod = _sample_profile(prof, t)
        cur_hw = max(5.0, hw * waist_mod * start_mod * tpl_mod)
        left_hw.append(cur_hw)
        right_hw.append(cur_hw)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, left_hw, right_hw)

    # --- Terminal family shaping ---
    serif_amt = style.serif_size * w_scale if use_serif else 0.0

    # 1. Yuanti: true semicircle caps on both ends
    if tf == "yuanti_cap":
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]

    # 2. Heiti flat / flare: crisp geometric ends
    if tf in ("heiti_flat", "heiti_flare") or (serif_amt <= 6.0 and tf not in ("kaishu_brush", "fangsong_bevel")):
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="flat", end_cap="flat")]

    # 3. Kaishu brush: organic diagonal start press + rounded bulbous finish
    if tf == "kaishu_brush":
        # Start bevel slightly down-left, finish slight upward-right顿笔
        ex, ey = u_end
        enx, eny = ey, -ex  # up normal at end
        bump_h = min(hw * 1.15 + serif_amt * 0.48, length * 0.28)
        bump_w = min(hw * 1.6 + serif_amt * 0.55, length * 0.26)
        if use_serif and length > 70.0:
            # Replace last top point with soft shoulder -> peak -> rounded tip
            p_sh = (spine[-1][0] - ex * bump_w + enx * left_hw[-1], spine[-1][1] - ey * bump_w + eny * left_hw[-1])
            p_pk = (spine[-1][0] - ex * (bump_w * 0.22) + enx * (left_hw[-1] + bump_h), spine[-1][1] - ey * (bump_w * 0.22) + eny * (left_hw[-1] + bump_h))
            p_tip = (spine[-1][0] + ex * (bump_w * 0.28) + enx * (left_hw[-1] * 0.15), spine[-1][1] + ey * (bump_w * 0.28) + eny * (left_hw[-1] * 0.15))
            p_br = (spine[-1][0] + ex * (bump_w * 0.05) - enx * (right_hw[-1] * 1.06), spine[-1][1] + ey * (bump_w * 0.05) - eny * (right_hw[-1] * 1.06))

            cmds: Contour = [("M", [top_pts[0]])]
            _append_smooth_edge(cmds, top_pts[:-1] + [p_sh], tol=2.4)
            # Soft calligraphic hill
            cmds.append(("C", [_lerp_pt(p_sh, p_pk, 0.55), _lerp_pt(p_pk, p_tip, 0.25), p_tip]))
            cmds.append(("C", [_lerp_pt(p_tip, p_br, 0.45), _lerp_pt(p_tip, p_br, 0.85), p_br]))
            _append_smooth_edge(cmds, [p_br] + list(reversed(bot_pts[:-1])), tol=2.4)
            _append_soft_cap(cmds, bot_pts[0], top_pts[0], (-u_start[0], -u_start[1]), bulge=0.55)
            cmds.append(("Z", []))
            return [cmds]
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="soft", end_cap="soft")]

    # 4. Songti / Diaoban / Fangsong triangular / knife / bevel serifs
    if use_serif and serif_amt > 6.0 and length > 65.0:
        ex, ey = u_end
        enx, eny = ey, -ex  # UP normal at right end
        if tf == "diaoban_knife":
            serif_h = min(serif_amt * 0.96, length * 0.42, hw * 3.6)
            serif_w = min(serif_amt * 1.05, length * 0.36)
            tip_ext = serif_w * 0.32
        elif tf == "fangsong_bevel":
            serif_h = min(serif_amt * 0.72, length * 0.30, hw * 2.2)
            serif_w = min(serif_amt * 0.78, length * 0.26)
            tip_ext = serif_w * 0.22
        else:  # songti_tri
            serif_h = min(serif_amt * 0.85, length * 0.38, hw * 3.1)
            serif_w = min(serif_amt * 0.88, length * 0.32)
            tip_ext = serif_w * 0.26

        # Truncate top_pts before the serif shoulder so the serif sits cleanly on the spine
        cutoff_x = spine[-1][0] - ex * serif_w
        trimmed_top = [p for p in top_pts if (p[0] - spine[0][0]) * ex + (p[1] - spine[0][1]) * ey < length - serif_w * 0.95]
        if not trimmed_top:
            trimmed_top = [top_pts[0]]
        p_sh = (spine[-1][0] - ex * serif_w + enx * left_hw[-1], spine[-1][1] - ey * serif_w + eny * left_hw[-1])
        p_pk = (spine[-1][0] - ex * (serif_w * 0.30) + enx * (left_hw[-1] + serif_h), spine[-1][1] - ey * (serif_w * 0.30) + eny * (left_hw[-1] + serif_h))
        p_tr = (spine[-1][0] + ex * tip_ext - enx * (right_hw[-1] * 0.12), spine[-1][1] + ey * tip_ext - eny * (right_hw[-1] * 0.12))
        p_br = (spine[-1][0] - enx * (right_hw[-1] * 1.04), spine[-1][1] - eny * (right_hw[-1] * 1.04))

        # Slight start press bevel on left end for Songti/Diaoban/Fangsong
        sx, sy = u_start
        snx, sny = sy, -sx
        p_start_top = (top_pts[0][0] + snx * (press * hw * 0.28), top_pts[0][1] + sny * (press * hw * 0.28))

        cmds = [("M", [p_start_top])]
        _append_smooth_edge(cmds, [p_start_top] + trimmed_top[1:] + [p_sh], tol=2.4)
        # Concave sweep up to triangular serif peak (authentic Mincho/Songti silhouette!)
        c_up1 = _lerp_pt(p_sh, p_pk, 0.45)
        c_up2 = (p_pk[0] - ex * serif_w * 0.14, p_pk[1] - ey * serif_w * 0.14)
        cmds.append(("C", [c_up1, c_up2, p_pk]))
        cmds.append(("L", [p_tr]))
        cmds.append(("L", [p_br]))
        _append_smooth_edge(cmds, [p_br] + list(reversed(bot_pts[:-1])), tol=2.4)
        cmds.append(("L", [p_start_top]))
        cmds.append(("Z", []))
        return [cmds]

    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="flat", end_cap="flat")]


def _gen_shu(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Vertical stroke (竖): 垂露竖 or 悬针竖 with unified bow + terminal_family."""
    x0, y0 = float(stroke["p0"][0]), float(stroke["p0"][1])
    x1, y1 = float(stroke["p1"][0]), float(stroke["p1"][1])
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    end_style = str(stroke.get("end", "chuilu"))
    if not style.xuanzhen_enabled:
        end_style = "chuilu"
    c0_raw = stroke.get("c0")

    ux, uy, length = _vec((x0, y0), (x1, y1))
    if length < 4.0:
        return []
    r_nx, r_ny = uy, -ux  # RIGHT normal for downward vertical

    w = max(16.0, style.v_weight * w_scale)
    hw = w * 0.5
    tf = style.terminal_family

    # Spine bow (only when user dragged c0 OR style.v_bow > 0)
    c0: Optional[Point] = None
    if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2:
        c0 = (float(c0_raw[0]), float(c0_raw[1]))
    elif style.v_bow > 0.01 and length > 240.0:
        bow_dir = 1.0 if end_style == "chuilu" else -0.6
        bow_amt = min(16.0, length * 0.028 * style.v_bow) * bow_dir
        c0 = ((x0 + x1) * 0.5 + r_nx * bow_amt, (y0 + y1) * 0.5 + r_ny * bow_amt)

    n_steps = 10 if (c0 is not None or end_style == "xuanzhen") else 6
    if c0 is not None:
        spine = [_quad_pt((x0, y0), c0, (x1, y1), i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_lerp_pt((x0, y0), (x1, y1), i / n_steps) for i in range(n_steps + 1)]

    prof = _template_profile(style_template, "shu")
    waist = style.waist_thinning
    press = style.stroke_press

    right_hw: List[float] = []
    left_hw: List[float] = []
    for i in range(n_steps + 1):
        t = i / n_steps
        if end_style == "xuanzhen":
            # Graceful calligraphic taper only in bottom 42% (not thin from the top!)
            if t < 0.55:
                base_mod = 1.0 - waist * 0.6 * math.sin(math.pi * t)
            else:
                tt = (t - 0.55) / 0.45
                base_mod = max(0.06, (1.0 - waist * 0.3) * (1.0 - tt ** 1.75 * 0.92))
        else:
            base_mod = 1.0 - waist * math.sin(math.pi * t) ** 1.3
            if tf == "heiti_flare":
                base_mod += 0.12 * ((1.0 - t) ** 3 + t ** 3)
            elif tf == "kaishu_brush":
                base_mod += 0.16 * press * ((1.0 - t) ** 2.6 + t ** 2.6)
        tpl_mod = _sample_profile(prof, t)
        cur_hw = max(3.0 if end_style == "xuanzhen" else 6.0, hw * base_mod * tpl_mod)
        right_hw.append(cur_hw)
        left_hw.append(cur_hw)

    right_pts, left_pts, u_start, u_end = _ribbon_edges(spine, right_hw, left_hw)

    # Yuanti: true semicircle caps
    if tf == "yuanti_cap":
        return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]

    # Heiti: clean flat caps
    if tf in ("heiti_flat", "heiti_flare"):
        return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap="flat", end_cap="flat")]

    # Songti / Diaoban / Fangsong / Kaishu: calligraphic top-left entry bevel + bottom chuilu/xuanzhen
    serif = style.serif_size * 0.42 * w_scale
    sx, sy = u_start
    snx, sny = sy, -sx  # right normal at start

    if serif > 5.0 or tf == "kaishu_brush":
        # Top-left starts slightly higher & wider, top-right slopes slightly down (classic 起笔斜切)
        bevel_drop = min(hw * 0.62, max(serif * 0.42, hw * 0.32))
        flare_l = press * hw * (0.28 if tf != "diaoban_knife" else 0.38)
        flare_r = press * hw * 0.22
        p_tl = (spine[0][0] - snx * (left_hw[0] + flare_l) - sx * (bevel_drop * 0.35),
                spine[0][1] - sny * (left_hw[0] + flare_l) - sy * (bevel_drop * 0.35))
        p_tr = (spine[0][0] + snx * (right_hw[0] + flare_r) + sx * (bevel_drop * 0.65),
                spine[0][1] + sny * (right_hw[0] + flare_r) + sy * (bevel_drop * 0.65))
        right_pts[0] = p_tr
        left_pts[0] = p_tl

    end_cap = "pointed" if end_style == "xuanzhen" else ("soft" if tf in ("kaishu_brush", "songti_tri", "fangsong_bevel") else "flat")
    start_cap = "soft" if tf == "kaishu_brush" else "flat"

    # For chuilu in Songti/Diaoban, add subtle rounded/beveled drop at bottom
    if end_style != "xuanzhen" and tf in ("songti_tri", "diaoban_knife"):
        ex, ey = u_end
        enx, eny = ey, -ex
        drop = hw * (0.35 if tf == "songti_tri" else 0.28)
        right_pts[-1] = (right_pts[-1][0] - ex * drop * 0.35, right_pts[-1][1] - ey * drop * 0.35)
        left_pts[-1] = (left_pts[-1][0] + ex * drop * 0.45, left_pts[-1][1] + ey * drop * 0.45)

    return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap=start_cap, end_cap=end_cap)]


def _gen_pie(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Sweeping left-downward stroke (撇) with low-node smooth cubic edges."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    c1_raw = stroke.get("c1")
    c2_raw = stroke.get("c2")
    w_scale = float(stroke.get("weight", 1.0)) * density_scale

    if c1_raw is None:
        c1 = (_lerp(p0[0], p1[0], 0.35), _lerp(p0[1], p1[1], 0.65))
    else:
        c1 = (float(c1_raw[0]), float(c1_raw[1]))

    n_steps = 12
    if c2_raw is not None:
        c2 = (float(c2_raw[0]), float(c2_raw[1]))
        spine = [_cubic_pt(p0, c1, c2, p1, i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_quad_pt(p0, c1, p1, i / n_steps) for i in range(n_steps + 1)]

    w0 = max(14.0, style.v_weight * style.diag_weight_ratio * w_scale)
    tf = style.terminal_family
    taper = style.contrast_taper
    prof = _template_profile(style_template, "pie")

    # Heiti & Yuanti keep fuller tips instead of razor needles
    if tf in ("heiti_flat", "heiti_flare"):
        min_ratio = max(0.32, 1.0 - taper * 0.9)
    elif tf == "yuanti_cap":
        min_ratio = max(0.45, 1.0 - taper * 0.8)
    else:
        min_ratio = max(0.06, 1.0 - taper * 0.94)

    right_hw: List[float] = []
    left_hw: List[float] = []
    for i in range(n_steps + 1):
        t = i / n_steps
        w = w0 * (1.0 - (1.0 - min_ratio) * (t ** 1.55)) * _sample_profile(prof, t)
        hw = max(3.0, w * 0.5)
        right_hw.append(hw)
        left_hw.append(hw)

    right_pts, left_pts, u_start, u_end = _ribbon_edges(spine, right_hw, left_hw)

    if tf == "yuanti_cap":
        return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]
    if tf in ("heiti_flat", "heiti_flare"):
        return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap="flat", end_cap="flat")]

    # Calligraphic start bevel for Song/Fangsong/Kai/Diaoban
    sx, sy = u_start
    snx, sny = sy, -sx
    bevel = right_hw[0] * 0.35
    left_pts[0] = (left_pts[0][0] - sx * bevel * 0.4, left_pts[0][1] - sy * bevel * 0.4)
    right_pts[0] = (right_pts[0][0] + sx * bevel * 0.5, right_pts[0][1] + sy * bevel * 0.5)
    start_cap = "soft" if tf == "kaishu_brush" else "flat"
    return [_build_ribbon_contour(right_pts, left_pts, u_start, u_end, start_cap=start_cap, end_cap="pointed")]


def _gen_na(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Sweeping right-downward stroke (捺) with controlled peak width & authentic foot."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    c1_raw = stroke.get("c1")
    c2_raw = stroke.get("c2")
    foot_raw = stroke.get("foot")
    w_scale = float(stroke.get("weight", 1.0)) * density_scale

    if c1_raw is None:
        c1 = (_lerp(p0[0], p1[0], 0.45), _lerp(p0[1], p1[1], 0.72))
    else:
        c1 = (float(c1_raw[0]), float(c1_raw[1]))

    n_steps = 12
    if c2_raw is not None:
        c2 = (float(c2_raw[0]), float(c2_raw[1]))
        spine = [_cubic_pt(p0, c1, c2, p1, i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_quad_pt(p0, c1, p1, i / n_steps) for i in range(n_steps + 1)]

    tf = style.terminal_family
    if foot_raw is not None and tf not in ("heiti_flat", "heiti_flare", "yuanti_cap"):
        foot = (float(foot_raw[0]), float(foot_raw[1]))
        spine.append(_lerp_pt(p1, foot, 0.5))
        spine.append(foot)

    w_start = max(12.0, style.h_weight * 0.92 * w_scale)
    w_peak = max(18.0, style.v_weight * style.na_peak_ratio * w_scale)
    prof = _template_profile(style_template, "na")

    m = len(spine)
    top_hw: List[float] = []
    bot_hw: List[float] = []
    for i in range(m):
        t = i / (m - 1)
        if tf in ("heiti_flat", "heiti_flare", "yuanti_cap"):
            # Even modern sans/round width (gently widening toward foot)
            w = _lerp(style.h_weight * 0.95, style.v_weight * style.na_peak_ratio, t ** 1.1) * w_scale
        else:
            # Classic calligraphic na: slender start -> swelling belly at t~0.76 -> sharp exit foot
            if t < 0.76:
                u = t / 0.76
                w = _lerp(w_start, w_peak, u ** 1.25)
            else:
                u = (t - 0.76) / 0.24
                w = _lerp(w_peak, max(6.0, w_start * 0.22), u ** 1.15)
        w *= _sample_profile(prof, t)
        hw = max(3.0, w * 0.5)
        top_hw.append(hw)
        bot_hw.append(hw)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, top_hw, bot_hw)
    if tf == "yuanti_cap":
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]
    if tf in ("heiti_flat", "heiti_flare"):
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="flat", end_cap="flat")]
    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="soft", end_cap="pointed")]


def _gen_dian(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Dot stroke (点): crisp geometric pill/trapezoid for Heiti, round capsule for Yuanti,
    authentic teardrop for Songti/Kaishu/Diaoban/Fangsong."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    c0_raw = stroke.get("c0")
    w_scale = float(stroke.get("weight", 1.0)) * density_scale

    ux, uy, length = _vec(p0, p1)
    if length < 4.0:
        return []
    tf = style.terminal_family
    w_base = max(16.0, style.v_weight * style.diag_weight_ratio * w_scale)

    # Heiti: clean straight angled stroke (NO blobby teardrop!)
    if tf in ("heiti_flat", "heiti_flare"):
        hw0 = w_base * 0.36
        hw1 = w_base * 0.48
        spine = [p0, _lerp_pt(p0, p1, 0.5), p1]
        top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, [hw0, (hw0 + hw1) * 0.5, hw1], [hw0, (hw0 + hw1) * 0.5, hw1])
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="flat", end_cap="flat")]

    # Yuanti: clean rounded capsule
    if tf == "yuanti_cap":
        hw = w_base * 0.44
        spine = [p0, _lerp_pt(p0, p1, 0.5), p1]
        top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, [hw, hw, hw], [hw, hw, hw])
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]

    # Songti / Fangsong / Kaishu / Diaoban: authentic calligraphic teardrop (4 clean cubics!)
    n_steps = 8
    if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2:
        c0 = (float(c0_raw[0]), float(c0_raw[1]))
    else:
        # Subtle outward belly curve
        top_nx, top_ny = uy, -ux
        c0 = ((p0[0] + p1[0]) * 0.5 + top_nx * length * 0.08, (p0[1] + p1[1]) * 0.5 + top_ny * length * 0.08)
    spine = [_quad_pt(p0, c0, p1, i / n_steps) for i in range(n_steps + 1)]
    prof = _template_profile(style_template, "dian")

    top_hw: List[float] = []
    bot_hw: List[float] = []
    for i in range(n_steps + 1):
        t = i / n_steps
        # Slender entry -> full teardrop belly at t=0.78 -> soft rounded base
        w = w_base * (0.24 + 0.92 * math.sin(min(1.0, t * 1.15) * math.pi * 0.65))
        w *= _sample_profile(prof, t)
        hw = max(4.0, w * 0.5)
        top_hw.append(hw)
        bot_hw.append(hw * 0.92)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, top_hw, bot_hw)
    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="pointed", end_cap="semicircle")]


def _gen_ti(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Rising flick stroke (提)."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    c0_raw = stroke.get("c0")
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    ux, uy, length = _vec(p0, p1)
    if length < 4.0:
        return []

    n_steps = 8
    if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2:
        c0 = (float(c0_raw[0]), float(c0_raw[1]))
        spine = [_quad_pt(p0, c0, p1, i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_lerp_pt(p0, p1, i / n_steps) for i in range(n_steps + 1)]

    tf = style.terminal_family
    w0 = max(16.0, style.v_weight * 0.80 * w_scale)
    min_ratio = 0.45 if tf == "yuanti_cap" else (0.35 if tf in ("heiti_flat", "heiti_flare") else 0.14)
    prof = _template_profile(style_template, "ti")

    top_hw: List[float] = []
    bot_hw: List[float] = []
    for i in range(n_steps + 1):
        t = i / n_steps
        w = w0 * _lerp(1.0, min_ratio, t ** 1.35) * _sample_profile(prof, t)
        hw = max(3.5, w * 0.5)
        top_hw.append(hw)
        bot_hw.append(hw)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, top_hw, bot_hw)
    if tf == "yuanti_cap":
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="semicircle", end_cap="semicircle")]
    if tf in ("heiti_flat", "heiti_flare"):
        return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="flat", end_cap="flat")]
    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap="soft", end_cap="pointed")]


# ---------------------------------------------------------------------------
# Single-contour corner strokes (exact outward shoulder + smooth inner bend)
# ---------------------------------------------------------------------------

def _gen_corner_two_seg(
    p0: Point,
    p1: Point,
    p2: Point,
    w1: float,
    w2: float,
    style: FontStyle,
    c0: Optional[Point] = None,
    c2: Optional[Point] = None,
    shoulder_override: Optional[float] = None,
    hook: Optional[Point] = None,
    hook_depth: float = 1.05,
) -> List[Contour]:
    """Build a SINGLE clean closed contour for 2-segment corner strokes
    (横折, 竖折, 横折钩) with exact outward shoulder geometry and zero self-intersections."""
    u1x, u1y, l1 = _vec(p0, p1)
    u2x, u2y, l2 = _vec(p1, p2)
    if l1 < 4.0 and l2 < 4.0:
        return []
    if l1 < 4.0:
        return _gen_shu({"p0": list(p1), "p1": list(p2), "weight": w2 / max(1.0, style.v_weight)}, style)
    if l2 < 4.0:
        return _gen_heng({"p0": list(p0), "p1": list(p1), "weight": w1 / max(1.0, style.h_weight)}, style)

    # Determine outer vs inner side using signed turn cross product in Y-down coords:
    # cross > 0 => CW turn (e.g. hengzhe: right -> down): outer normal is (uy, -ux)
    # cross < 0 => CCW turn (e.g. shuzhe: down -> right): outer normal is (-uy, ux)
    cross = u1x * u2y - u1y * u2x
    sign = 1.0 if cross >= 0.0 else -1.0

    def outer_n(ux: float, uy: float) -> Point:
        return (sign * uy, -sign * ux)

    def inner_n(ux: float, uy: float) -> Point:
        return (-sign * uy, sign * ux)

    n1_out = outer_n(u1x, u1y)
    n1_in = inner_n(u1x, u1y)
    n2_out = outer_n(u2x, u2y)
    n2_in = inner_n(u2x, u2y)

    hw1 = max(6.0, w1 * 0.5)
    hw2 = max(6.0, w2 * 0.5)
    cf = style.corner_family
    tf = style.terminal_family

    # Exact intersection of outer lines and inner lines
    # Outer line 1: p1 + n1_out*hw1 + t*u1; Outer line 2: p1 + n2_out*hw2 + s*u2
    # For perpendicular/near-perpendicular corners:
    # outer_miter = p1 + n1_out*hw1 + n2_out*hw2 (approximate, exact at 90 deg!)
    # Solve exact 2x2 line intersection when |cross| > 0.2
    def _intersect(a0: Point, da: Point, b0: Point, db: Point, fallback: Point) -> Point:
        denom = da[0] * db[1] - da[1] * db[0]
        if abs(denom) < 0.18:
            return fallback
        t = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / denom
        ix, iy = a0[0] + da[0] * t, a0[1] + da[1] * t
        if _dist((ix, iy), p1) > max(hw1, hw2) * 3.5:
            return fallback
        return (ix, iy)

    o1_p1 = (p1[0] + n1_out[0] * hw1, p1[1] + n1_out[1] * hw1)
    o2_p1 = (p1[0] + n2_out[0] * hw2, p1[1] + n2_out[1] * hw2)
    i1_p1 = (p1[0] + n1_in[0] * hw1, p1[1] + n1_in[1] * hw1)
    i2_p1 = (p1[0] + n2_in[0] * hw2, p1[1] + n2_in[1] * hw2)

    outer_miter = _intersect(o1_p1, (u1x, u1y), o2_p1, (u2x, u2y), (p1[0] + n1_out[0] * hw1 + n2_out[0] * hw2, p1[1] + n1_out[1] * hw1 + n2_out[1] * hw2))
    inner_miter = _intersect(i1_p1, (u1x, u1y), i2_p1, (u2x, u2y), (p1[0] + n1_in[0] * hw1 + n2_in[0] * hw2, p1[1] + n1_in[1] * hw1 + n2_in[1] * hw2))

    # Start & end points
    s_out = (p0[0] + n1_out[0] * hw1, p0[1] + n1_out[1] * hw1)
    s_in = (p0[0] + n1_in[0] * hw1, p0[1] + n1_in[1] * hw1)
    e_out = (p2[0] + n2_out[0] * hw2, p2[1] + n2_out[1] * hw2)
    e_in = (p2[0] + n2_in[0] * hw2, p2[1] + n2_in[1] * hw2)

    # Outward bisector: EXACTLY normalize(u1 - u2) -> points strictly OUTWARD!
    bx, by = _norm(u1x - u2x, u1y - u2y)

    # Compute outer shoulder offset based on corner_family
    sh_amt = 0.0
    if cf in ("songti_shoulder", "diaoban_cut", "kaishu_turn"):
        base_sh = style.shoulder_outset * w2
        if shoulder_override is not None and shoulder_override > 0:
            # Blend user-specified shoulder gently with style token
            sh_amt = max(base_sh * 0.5, min(shoulder_override * 0.9, w2 * 0.65))
        else:
            sh_amt = base_sh
        sh_amt = min(sh_amt, l1 * 0.25, l2 * 0.25)

    # Build outer chain: s_out -> [optional arch c0] -> outer corner -> [optional bow c2] -> e_out
    cmds: Contour = [("M", [s_out])]

    # Segment 1 outer edge -> corner entry
    if cf == "yuanti_round":
        r_out = min(hw1 + hw2, l1 * 0.35, l2 * 0.35, 48.0)
        c_in = (outer_miter[0] - u1x * r_out, outer_miter[1] - u1y * r_out)
        c_out = (outer_miter[0] + u2x * r_out, outer_miter[1] + u2y * r_out)
        if c0 is not None:
            mid_out = (c0[0] + n1_out[0] * hw1, c0[1] + n1_out[1] * hw1)
            cmds.append(("C", [_lerp_pt(s_out, mid_out, 0.66), _lerp_pt(c_in, mid_out, 0.66), c_in]))
        else:
            cmds.append(("L", [c_in]))
        cmds.append(("C", [_lerp_pt(c_in, outer_miter, _KAPPA), _lerp_pt(c_out, outer_miter, _KAPPA), c_out]))
    elif sh_amt > 3.0:
        # Authentic Songti / Diaoban / Kaishu outward shoulder (折肩外扩)
        pre_d = min(sh_amt * 1.45, l1 * 0.32)
        post_d = min(sh_amt * 1.35, l2 * 0.32)
        p_pre = (outer_miter[0] - u1x * pre_d, outer_miter[1] - u1y * pre_d)
        p_peak = (outer_miter[0] + bx * sh_amt * 0.85, outer_miter[1] + by * sh_amt * 0.85)
        p_post = (outer_miter[0] + u2x * post_d, outer_miter[1] + u2y * post_d)
        if c0 is not None:
            mid_out = (c0[0] + n1_out[0] * hw1, c0[1] + n1_out[1] * hw1)
            cmds.append(("C", [_lerp_pt(s_out, mid_out, 0.66), _lerp_pt(p_pre, mid_out, 0.66), p_pre]))
        else:
            cmds.append(("L", [p_pre]))
        if cf == "kaishu_turn":
            # Smooth rounded brush turn over shoulder
            cmds.append(("C", [_lerp_pt(p_pre, p_peak, 0.65), _lerp_pt(p_peak, p_post, 0.20), p_peak]))
            cmds.append(("C", [_lerp_pt(p_peak, p_post, 0.60), _lerp_pt(p_peak, p_post, 0.90), p_post]))
        elif cf == "diaoban_cut":
            # Crisp carved knife facet
            cmds.append(("L", [p_peak]))
            cmds.append(("L", [p_post]))
        else:  # songti_shoulder
            cmds.append(("C", [_lerp_pt(p_pre, p_peak, 0.48), _lerp_pt(p_pre, p_peak, 0.88), p_peak]))
            cmds.append(("L", [p_post]))
    else:
        # Heiti sharp 90-degree corner
        if c0 is not None:
            mid_out = (c0[0] + n1_out[0] * hw1, c0[1] + n1_out[1] * hw1)
            cmds.append(("C", [_lerp_pt(s_out, mid_out, 0.66), _lerp_pt(outer_miter, mid_out, 0.66), outer_miter]))
        else:
            cmds.append(("L", [outer_miter]))

    # Segment 2 outer edge -> e_out
    if c2 is not None:
        mid2_out = (c2[0] + n2_out[0] * hw2, c2[1] + n2_out[1] * hw2)
        prev_pt = cmds[-1][1][-1]
        cmds.append(("C", [_lerp_pt(prev_pt, mid2_out, 0.66), _lerp_pt(e_out, mid2_out, 0.66), e_out]))
    else:
        cmds.append(("L", [e_out]))

    # End cap (or integrated hook!)
    if hook is not None:
        hx, hy = hook
        hux, huy, hlen = _vec(p2, hook)
        if hlen > 8.0:
            hs = style.hook_style
            if hs == "yuanti_soft":
                # Smooth rounded pill hook tip (no sharp point in Yuanti!)
                h_r = hw2 * 0.58
                h_tip_out = (hook[0] + u2x * h_r * 0.7, hook[1] + u2y * h_r * 0.7)
                h_tip_in = (hook[0] - u2x * h_r * 0.7, hook[1] - u2y * h_r * 0.7)
                belly = (e_out[0] + u2x * hw2 * 0.6, e_out[1] + u2y * hw2 * 0.6)
                cmds.append(("C", [belly, _lerp_pt(belly, h_tip_out, 0.55), h_tip_out]))
                _append_semicircle_cap(cmds, h_tip_out, h_tip_in, (hux, huy))
                h_back = (p2[0] + n2_in[0] * hw2 - u2x * hw2 * 0.95, p2[1] + n2_in[1] * hw2 - u2y * hw2 * 0.95)
                cmds.append(("C", [_lerp_pt(h_tip_in, h_back, 0.45), _lerp_pt(h_back, e_in, 0.35), h_back]))
            elif hs == "heiti_stub":
                # Crisp geometric Heiti hook (short clean angled cut)
                h_tip = _lerp_pt(p2, hook, 0.82)
                h_out = (e_out[0] + u2x * hw2 * 0.25, e_out[1] + u2y * hw2 * 0.25)
                h_tip_in = (h_tip[0] - u2x * hw2 * 0.62, h_tip[1] - u2y * hw2 * 0.62)
                h_throat = (p2[0] + n2_in[0] * hw2 - u2x * hw2 * 0.85, p2[1] + n2_in[1] * hw2 - u2y * hw2 * 0.85)
                cmds.append(("L", [h_out]))
                cmds.append(("L", [h_tip]))
                cmds.append(("L", [h_tip_in]))
                cmds.append(("L", [h_throat]))
            else:
                # Classic Songti / Kaishu / Diaoban sharp calligraphic hook
                belly = (e_out[0] + u2x * hw2 * 0.35, e_out[1] + u2y * hw2 * 0.35)
                # In units of stem half-width. A fuller throat keeps long
                # pointed hooks readable when the component is condensed.
                depth = hw2 * max(.5, min(hook_depth, 2.5))
                h_throat = (e_in[0] - u2x * depth, e_in[1] - u2y * depth)
                cmds.append(("C", [belly, _lerp_pt(belly, hook, 0.55), hook]))
                cmds.append(("C", [_lerp_pt(hook, h_throat, 0.45), _lerp_pt(h_throat, e_in, 0.35), h_throat]))
        else:
            cmds.append(("L", [e_in]))
    else:
        if tf == "yuanti_cap":
            _append_semicircle_cap(cmds, e_out, e_in, (u2x, u2y))
        elif tf in ("kaishu_brush", "songti_tri", "fangsong_bevel"):
            _append_soft_cap(cmds, e_out, e_in, (u2x, u2y), bulge=0.35)
        else:
            cmds.append(("L", [e_in]))

    # Inner corner (optional smooth fillet)
    ir = style.inner_corner_radius
    if ir > 0.03:
        r_in = min(hw1, hw2, l1 * 0.25, l2 * 0.25) * ir * 1.6
        ic2 = (inner_miter[0] + u2x * r_in, inner_miter[1] + u2y * r_in)
        ic1 = (inner_miter[0] - u1x * r_in, inner_miter[1] - u1y * r_in)
        cmds.append(("L", [ic2]))
        cmds.append(("C", [_lerp_pt(ic2, inner_miter, _KAPPA), _lerp_pt(ic1, inner_miter, _KAPPA), ic1]))
    else:
        cmds.append(("L", [inner_miter]))

    # Segment 1 inner edge -> s_in -> start cap
    if c0 is not None:
        mid_in = (c0[0] + n1_in[0] * hw1, c0[1] + n1_in[1] * hw1)
        prev_pt = cmds[-1][1][-1]
        cmds.append(("C", [_lerp_pt(prev_pt, mid_in, 0.66), _lerp_pt(s_in, mid_in, 0.66), s_in]))
    else:
        cmds.append(("L", [s_in]))

    if tf == "yuanti_cap":
        _append_semicircle_cap(cmds, s_in, s_out, (-u1x, -u1y))
    elif tf == "kaishu_brush":
        _append_soft_cap(cmds, s_in, s_out, (-u1x, -u1y), bulge=0.45)
    else:
        cmds.append(("L", [s_out]))

    cmds.append(("Z", []))
    return [cmds]


def _gen_hengzhe(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    p2 = (float(stroke["p2"][0]), float(stroke["p2"][1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    c0_raw = stroke.get("c0")
    c2_raw = stroke.get("c2")
    sh_raw = stroke.get("shoulder")
    sh_val = float(sh_raw[0]) if isinstance(sh_raw, (list, tuple)) and sh_raw else None
    c0 = (float(c0_raw[0]), float(c0_raw[1])) if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2 else None
    c2 = (float(c2_raw[0]), float(c2_raw[1])) if isinstance(c2_raw, (list, tuple)) and len(c2_raw) == 2 else None
    return _gen_corner_two_seg(
        p0, p1, p2,
        w1=max(12.0, style.h_weight * w_scale),
        w2=max(16.0, style.v_weight * 0.94 * w_scale),
        style=style, c0=c0, c2=c2, shoulder_override=sh_val,
    )


def _gen_shuzhe(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    p2 = (float(stroke["p2"][0]), float(stroke["p2"][1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    c0_raw = stroke.get("c0")
    c2_raw = stroke.get("c2")
    sh_raw = stroke.get("shoulder")
    sh_val = float(sh_raw[0]) if isinstance(sh_raw, (list, tuple)) and sh_raw else None
    c0 = (float(c0_raw[0]), float(c0_raw[1])) if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2 else None
    c2 = (float(c2_raw[0]), float(c2_raw[1])) if isinstance(c2_raw, (list, tuple)) and len(c2_raw) == 2 else None
    return _gen_corner_two_seg(
        p0, p1, p2,
        w1=max(16.0, style.v_weight * 0.92 * w_scale),
        w2=max(12.0, style.h_weight * 1.05 * w_scale),
        style=style, c0=c0, c2=c2, shoulder_override=sh_val,
    )


def _gen_hengzhegou(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    p2 = (float(stroke["p2"][0]), float(stroke["p2"][1]))
    hook_raw = stroke.get("hook", [p2[0] - 90.0, p2[1] - 55.0])
    hook = (float(hook_raw[0]), float(hook_raw[1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    c0_raw = stroke.get("c0")
    c2_raw = stroke.get("c2")
    sh_raw = stroke.get("shoulder")
    sh_val = float(sh_raw[0]) if isinstance(sh_raw, (list, tuple)) and sh_raw else None
    c0 = (float(c0_raw[0]), float(c0_raw[1])) if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2 else None
    c2 = (float(c2_raw[0]), float(c2_raw[1])) if isinstance(c2_raw, (list, tuple)) and len(c2_raw) == 2 else None
    return _gen_corner_two_seg(
        p0, p1, p2,
        w1=max(12.0, style.h_weight * w_scale),
        w2=max(16.0, style.v_weight * 0.96 * w_scale),
        style=style, c0=c0, c2=c2, shoulder_override=sh_val, hook=hook,
        hook_depth=float(stroke.get("hook_depth", 1.05)),
    )


def _gen_shugou(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Vertical stroke with hook (竖钩) as a unified single contour."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    hook_raw = stroke.get("hook", [p1[0] - 95.0, p1[1] - 55.0])
    hook = (float(hook_raw[0]), float(hook_raw[1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    c0_raw = stroke.get("c0")

    ux, uy, length = _vec(p0, p1)
    if length < 4.0:
        return []
    r_nx, r_ny = uy, -ux  # right normal
    w = max(16.0, style.v_weight * w_scale)
    hw = w * 0.5
    tf = style.terminal_family
    hs = style.hook_style

    c0: Optional[Point] = None
    if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2:
        c0 = (float(c0_raw[0]), float(c0_raw[1]))
    elif style.v_bow > 0.01 and length > 220.0:
        bow_amt = min(14.0, length * 0.025 * style.v_bow)
        c0 = ((p0[0] + p1[0]) * 0.5 + r_nx * bow_amt, (p0[1] + p1[1]) * 0.5 + r_ny * bow_amt)

    n_steps = 8 if c0 is not None else 4
    spine = [_quad_pt(p0, c0, p1, i / n_steps) for i in range(n_steps + 1)] if c0 else [_lerp_pt(p0, p1, i / n_steps) for i in range(n_steps + 1)]
    prof = _template_profile(style_template, "shugou")
    waist = style.waist_thinning

    r_hw = [max(6.0, hw * (1.0 - waist * math.sin(math.pi * (i / n_steps)) ** 1.3) * _sample_profile(prof, i / n_steps)) for i in range(n_steps + 1)]
    right_pts, left_pts, u_start, u_end = _ribbon_edges(spine, r_hw, r_hw)

    # Top entry bevel for serifed/brush styles
    if tf in ("songti_tri", "diaoban_knife", "fangsong_bevel", "kaishu_brush"):
        bevel = hw * 0.35
        left_pts[0] = (left_pts[0][0] - u_start[0] * bevel * 0.35, left_pts[0][1] - u_start[1] * bevel * 0.35)
        right_pts[0] = (right_pts[0][0] + u_start[0] * bevel * 0.55, right_pts[0][1] + u_start[1] * bevel * 0.55)

    cmds: Contour = [("M", [right_pts[0]])]
    _append_smooth_edge(cmds, right_pts, tol=2.4)

    # Hook exit at bottom
    ex, ey = u_end
    enx, eny = ey, -ex
    h_throat = (left_pts[-1][0] - ex * hw * 1.15, left_pts[-1][1] - ey * hw * 1.15)
    if hs == "heiti_stub":
        h_tip = _lerp_pt(p1, hook, 0.82)
        h_tip_in = (h_tip[0] - ex * hw * 0.65, h_tip[1] - ey * hw * 0.65)
        cmds.append(("L", [(right_pts[-1][0] + ex * hw * 0.25, right_pts[-1][1] + ey * hw * 0.25)]))
        cmds.append(("L", [h_tip]))
        cmds.append(("L", [h_tip_in]))
        cmds.append(("L", [h_throat]))
    elif hs == "yuanti_soft":
        hux, huy, _ = _vec(p1, hook)
        h_r = hw * 0.58
        h_tip_out = (hook[0] + ex * h_r * 0.7, hook[1] + ey * h_r * 0.7)
        h_tip_in = (hook[0] - ex * h_r * 0.7, hook[1] - ey * h_r * 0.7)
        belly = (right_pts[-1][0] + ex * hw * 0.65, right_pts[-1][1] + ey * hw * 0.65)
        cmds.append(("C", [belly, _lerp_pt(belly, h_tip_out, 0.55), h_tip_out]))
        _append_semicircle_cap(cmds, h_tip_out, h_tip_in, (hux, huy))
        cmds.append(("C", [_lerp_pt(h_tip_in, h_throat, 0.45), _lerp_pt(h_throat, left_pts[-1], 0.3), h_throat]))
    else:
        belly = (right_pts[-1][0] + ex * hw * 0.38, right_pts[-1][1] + ey * hw * 0.38)
        cmds.append(("C", [belly, _lerp_pt(belly, hook, 0.55), hook]))
        cmds.append(("C", [_lerp_pt(hook, h_throat, 0.45), _lerp_pt(h_throat, left_pts[-1], 0.3), h_throat]))

    _append_smooth_edge(cmds, [h_throat] + list(reversed(left_pts[:-1])), tol=2.4)
    if tf == "yuanti_cap":
        _append_semicircle_cap(cmds, left_pts[0], right_pts[0], (-u_start[0], -u_start[1]))
    elif tf == "kaishu_brush":
        _append_soft_cap(cmds, left_pts[0], right_pts[0], (-u_start[0], -u_start[1]), bulge=0.45)
    else:
        cmds.append(("L", [right_pts[0]]))
    cmds.append(("Z", []))
    return [cmds]


def _gen_henggou(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Horizontal stroke with downward hook (横钩) as a single clean contour."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    hook_raw = stroke.get("hook", [p1[0] - 55.0, p1[1] + 95.0])
    hook = (float(hook_raw[0]), float(hook_raw[1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale
    c0_raw = stroke.get("c0")
    c0 = (float(c0_raw[0]), float(c0_raw[1])) if isinstance(c0_raw, (list, tuple)) and len(c0_raw) == 2 else None
    return _gen_corner_two_seg(
        p0, p1, hook,
        w1=max(12.0, style.h_weight * w_scale),
        w2=max(14.0, style.h_weight * 0.92 * w_scale),
        style=style, c0=c0,
    )


def _gen_shuwangou(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Vertical-curve-hook (竖弯钩) as a single smooth rounded-bend ribbon."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    p2 = (float(stroke["p2"][0]), float(stroke["p2"][1]))
    hook_raw = stroke.get("hook", [p2[0] + 5.0, p2[1] - 105.0])
    hook = (float(hook_raw[0]), float(hook_raw[1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale

    # Smooth rounded bend around p1
    u1x, u1y, l1 = _vec(p0, p1)
    u2x, u2y, l2 = _vec(p1, p2)
    bend_r = min(110.0, l1 * 0.45, l2 * 0.35)
    b_in = (p1[0] - u1x * bend_r, p1[1] - u1y * bend_r)
    b_out = (p1[0] + u2x * bend_r, p1[1] + u2y * bend_r)

    spine: List[Point] = [p0]
    if _dist(p0, b_in) > 10.0:
        spine.append(_lerp_pt(p0, b_in, 0.5))
    for i in range(7):
        spine.append(_quad_pt(b_in, p1, b_out, i / 6.0))
    if _dist(b_out, p2) > 10.0:
        spine.append(_lerp_pt(b_out, p2, 0.5))
    spine.append(p2)
    spine.append(_lerp_pt(p2, hook, 0.55))
    spine.append(hook)

    w_v = max(16.0, style.v_weight * 0.92 * w_scale)
    w_h = max(14.0, (style.h_weight + style.v_weight) * 0.46 * w_scale)
    tf = style.terminal_family
    m = len(spine)
    top_hw: List[float] = []
    bot_hw: List[float] = []
    for i in range(m):
        t = i / (m - 1)
        if t < 0.78:
            w = _lerp(w_v, w_h, t / 0.78)
        else:
            u = (t - 0.78) / 0.22
            min_w = w_h * (0.55 if tf in ("heiti_flat", "yuanti_cap") else 0.16)
            w = _lerp(w_h, min_w, u)
        top_hw.append(w * 0.5)
        bot_hw.append(w * 0.5)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, top_hw, bot_hw)
    cap_s = "semicircle" if tf == "yuanti_cap" else ("soft" if tf == "kaishu_brush" else "flat")
    cap_e = "semicircle" if tf == "yuanti_cap" else ("flat" if tf in ("heiti_flat", "heiti_flare") else "pointed")
    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap=cap_s, end_cap=cap_e, tol=3.0)]


def _gen_xiegou(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Slanted curved hook (斜钩 / 戈钩)."""
    p0 = (float(stroke["p0"][0]), float(stroke["p0"][1]))
    p1 = (float(stroke["p1"][0]), float(stroke["p1"][1]))
    c1_raw = stroke.get("c1")
    c2_raw = stroke.get("c2")
    hook_raw = stroke.get("hook", [p1[0] + 15.0, p1[1] - 110.0])
    hook = (float(hook_raw[0]), float(hook_raw[1]))
    w_scale = float(stroke.get("weight", 1.0)) * density_scale

    c1 = (float(c1_raw[0]), float(c1_raw[1])) if c1_raw else (_lerp(p0[0], p1[0], 0.35), _lerp(p0[1], p1[1], 0.65))
    n_steps = 10
    if c2_raw is not None:
        c2 = (float(c2_raw[0]), float(c2_raw[1]))
        spine = [_cubic_pt(p0, c1, c2, p1, i / n_steps) for i in range(n_steps + 1)]
    else:
        spine = [_quad_pt(p0, c1, p1, i / n_steps) for i in range(n_steps + 1)]
    spine.append(_lerp_pt(p1, hook, 0.5))
    spine.append(hook)

    w0 = max(16.0, style.v_weight * 0.90 * w_scale)
    tf = style.terminal_family
    m = len(spine)
    top_hw: List[float] = []
    bot_hw: List[float] = []
    for i in range(m):
        t = i / (m - 1)
        if t < 0.80:
            w = w0 * (1.0 - style.waist_thinning * math.sin(math.pi * (t / 0.80)))
        else:
            u = (t - 0.80) / 0.20
            min_w = w0 * (0.50 if tf in ("heiti_flat", "yuanti_cap") else 0.14)
            w = _lerp(w0 * 0.9, min_w, u)
        top_hw.append(w * 0.5)
        bot_hw.append(w * 0.5)

    top_pts, bot_pts, u_start, u_end = _ribbon_edges(spine, top_hw, bot_hw)
    cap_s = "semicircle" if tf == "yuanti_cap" else ("soft" if tf == "kaishu_brush" else "flat")
    cap_e = "semicircle" if tf == "yuanti_cap" else ("flat" if tf in ("heiti_flat", "heiti_flare") else "pointed")
    return [_build_ribbon_contour(top_pts, bot_pts, u_start, u_end, start_cap=cap_s, end_cap=cap_e, tol=3.0)]


def _gen_polygon(
    stroke: Dict[str, Any],
    style: FontStyle,
    density_scale: float = 1.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    pts_raw = stroke.get("points", [])
    pts = [(float(p[0]), float(p[1])) for p in pts_raw]
    c = _poly_to_contour(pts, corner_radius=style.corner_radius)
    return [c] if c else []


STROKE_DISPATCH = {
    "heng": _gen_heng,
    "shu": _gen_shu,
    "pie": _gen_pie,
    "na": _gen_na,
    "dian": _gen_dian,
    "ti": _gen_ti,
    "hengzhe": _gen_hengzhe,
    "shuzhe": _gen_shuzhe,
    "shugou": _gen_shugou,
    "henggou": _gen_henggou,
    "hengzhegou": _gen_hengzhegou,
    "shuwangou": _gen_shuwangou,
    "xiegou": _gen_xiegou,
    "polygon": _gen_polygon,
}


# ---------------------------------------------------------------------------
# Contour flattening, outline-ring extraction & node auditing
# ---------------------------------------------------------------------------

def flatten_contour(contour: Contour, step: float = 24.0) -> List[Point]:
    """Flatten a contour of M/L/C/Z commands into an ordered polygon ring."""
    pts: List[Point] = []
    curr: Point = (0.0, 0.0)
    for op, cmd_pts in contour:
        if op == "M":
            curr = cmd_pts[0]
            pts.append(curr)
        elif op == "L":
            nxt = cmd_pts[0]
            d = _dist(curr, nxt)
            n = max(1, int(math.ceil(d / max(6.0, step))))
            for k in range(1, n + 1):
                pts.append(_lerp_pt(curr, nxt, k / n))
            curr = nxt
        elif op == "C":
            p1, p2, p3 = cmd_pts[0], cmd_pts[1], cmd_pts[2]
            approx_len = _dist(curr, p1) + _dist(p1, p2) + _dist(p2, p3)
            n = max(2, int(math.ceil(approx_len / max(6.0, step))))
            for k in range(1, n + 1):
                pts.append(_cubic_pt(curr, p1, p2, p3, k / n))
            curr = p3
        elif op == "Z":
            break
    # Remove duplicate closing point
    if len(pts) >= 2 and _dist(pts[0], pts[-1]) < 1.0:
        pts.pop()
    return pts


def _ring_turn_angle_deg(a: Point, p: Point, b: Point) -> float:
    v1x, v1y = p[0] - a[0], p[1] - a[1]
    v2x, v2y = b[0] - p[0], b[1] - p[1]
    l1 = math.hypot(v1x, v1y)
    l2 = math.hypot(v2x, v2y)
    if l1 < 1e-6 or l2 < 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
    return math.degrees(math.acos(cos_a))


def resample_ring_exact(points: Sequence[Point], target_n: int = 24) -> List[Point]:
    """Resample a closed polygon ring to EXACTLY `target_n` nodes (4..160),
    subdividing longest edges when upsampling and using corner-preserving
    Visvalingam-Whyatt reduction when downsampling."""
    ring: List[Point] = [(float(p[0]), float(p[1])) for p in points]
    if len(ring) < 3:
        return ring
    target = max(4, min(160, int(target_n)))

    # Upsample by subdividing longest edges until reaching exact target
    while len(ring) < target:
        n = len(ring)
        lens = [_dist(ring[i], ring[(i + 1) % n]) for i in range(n)]
        order = sorted(range(n), key=lambda i: lens[i], reverse=True)
        inserts = set()
        for i in order:
            if len(ring) + len(inserts) >= target:
                break
            inserts.add(i)
        new_ring: List[Point] = []
        for i in range(n):
            new_ring.append(ring[i])
            if i in inserts:
                a, b = ring[i], ring[(i + 1) % n]
                new_ring.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
        ring = new_ring

    # Downsample by iteratively removing lowest corner-weighted triangle area
    while len(ring) > target:
        n = len(ring)
        best_i = 0
        best_cost = float("inf")
        for i in range(n):
            a = ring[(i - 1) % n]
            p = ring[i]
            b = ring[(i + 1) % n]
            area = 0.5 * abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
            turn = _ring_turn_angle_deg(a, p, b)
            cost = area * (1.0 + (turn / 55.0) ** 2)
            if cost < best_cost:
                best_cost = cost
                best_i = i
        ring.pop(best_i)

    return [(round(x, 1), round(y, 1)) for x, y in ring]


def densify_ring(points: Sequence[Point], target_n: int = 24) -> List[Point]:
    """Backward-compatible alias that resamples a ring to exact `target_n` points."""
    return resample_ring_exact(points, target_n=target_n)


def stroke_outline_rings(
    stroke: Dict[str, Any],
    style: FontStyle,
    samples_per_ring: int = 20,
    step: float = 16.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[List[Point]]:
    """Compute editable boundary rings with exact `samples_per_ring` nodes for any stroke."""
    st_type = str(stroke.get("type", "")).lower()
    if st_type == "polygon" and isinstance(stroke.get("points"), list) and len(stroke["points"]) >= 3:
        pts = [(float(p[0]), float(p[1])) for p in stroke["points"]]
        return [resample_ring_exact(pts, target_n=samples_per_ring)]
    fn = STROKE_DISPATCH.get(st_type)
    if fn is None:
        return []
    contours = fn(stroke, style, style_template=style_template)
    rings: List[List[Point]] = []
    for contour in contours:
        flat = flatten_contour(contour, step=step)
        if len(flat) < 3:
            continue
        rings.append(resample_ring_exact(flat, target_n=samples_per_ring))
    return rings


def _polygon_stroke_from_rings(rings: List[List[Point]], weight: float = 1.0) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for ring in rings:
        if len(ring) < 3:
            continue
        out.append({"type": "polygon", "points": [[round(x, 1), round(y, 1)] for x, y in ring], "weight": weight})
    return out


def count_contour_nodes(contours: Sequence[Contour]) -> Dict[str, int]:
    """Audit total on-curve and off-curve nodes across contours."""
    on_curve = 0
    off_curve = 0
    for c in contours:
        for op, pts in c:
            if op in ("M", "L"):
                on_curve += 1
            elif op == "C":
                off_curve += 2
                on_curve += 1
    return {
        "contours": len(contours),
        "on_curve": on_curve,
        "off_curve": off_curve,
        "total_nodes": on_curve + off_curve,
    }


# ---------------------------------------------------------------------------
# Coordinate conversion, winding & top-level rendering
# ---------------------------------------------------------------------------

def _flip_contours_to_upm(contours: List[Contour], ascender: float = 880.0) -> List[Contour]:
    out: List[Contour] = []
    for contour in contours:
        new_c: Contour = []
        for op, pts in contour:
            new_c.append((op, [(round(p[0], 2), round(ascender - p[1], 2)) for p in pts]))
        if new_c:
            out.append(new_c)
    return out


def _round_contours(contours: List[Contour]) -> List[Contour]:
    out: List[Contour] = []
    for contour in contours:
        new_c: Contour = []
        for op, pts in contour:
            new_c.append((op, [(round(p[0], 2), round(p[1], 2)) for p in pts]))
        if new_c:
            out.append(new_c)
    return out


def transform_contours(
    contours: List[Contour],
    style: FontStyle,
    advance_width: float = 1000.0,
    to_font_upm: bool = False,
    ascender: float = 880.0,
) -> List[Contour]:
    """Transform pre-built contours (used for SVG imports and raw polygon strokes)
    and optionally flip Y-axis to Font UPM (Y-up)."""
    out: List[Contour] = []
    for contour in contours:
        new_c: Contour = []
        for op, pts in contour:
            t_pts: List[Point] = []
            for p in pts:
                tx, ty = transform_point_design(p, style, advance_width=advance_width)
                if to_font_upm:
                    ty = ascender - ty
                t_pts.append((round(tx, 2), round(ty, 2)))
            new_c.append((op, t_pts))
        if new_c:
            out.append(new_c)
    return out


def signed_area(contour: Contour) -> float:
    """Approximate signed area of a contour (positive = CCW in Y-up, CW in Y-down)."""
    pts: List[Point] = []
    for op, cmd_pts in contour:
        if op in ("M", "L"):
            pts.append(cmd_pts[0])
        elif op == "C":
            pts.append(cmd_pts[2])
    if len(pts) < 3:
        return 0.0
    area = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area += x1 * y2 - x2 * y1
    return 0.5 * area


def reverse_contour(contour: Contour) -> Contour:
    """Reverse drawing direction of a closed contour."""
    if not contour or contour[0][0] != "M":
        return contour
    start = contour[0][1][0]
    curr = start
    segs: List[Tuple[Point, str, List[Point], Point]] = []
    for op, pts in contour[1:]:
        if op == "L":
            segs.append((curr, "L", [], pts[0]))
            curr = pts[0]
        elif op == "C":
            segs.append((curr, "C", [pts[0], pts[1]], pts[2]))
            curr = pts[2]
        elif op == "Z":
            if _dist(curr, start) > 1e-4:
                segs.append((curr, "L", [], start))
            break
    if not segs:
        return contour
    rev: Contour = [("M", [segs[-1][3]])]
    for s_start, op, ctrls, _s_end in reversed(segs):
        if op == "L":
            rev.append(("L", [s_start]))
        elif op == "C":
            rev.append(("C", [ctrls[1], ctrls[0], s_start]))
    rev.append(("Z", []))
    return rev


def normalize_winding(contours: List[Contour], clockwise_outer: bool = True) -> List[Contour]:
    """Ensure outer stroke contours have consistent winding in Y-up font coordinates.

    In Y-up coordinates:
      - signed_area < 0 => Clockwise (TrueType standard)
      - signed_area > 0 => Counter-Clockwise (CFF/OTF standard)
    """
    result: List[Contour] = []
    for c in contours:
        a = signed_area(c)
        if abs(a) < 1e-3:
            continue
        is_cw = a < 0
        if clockwise_outer and not is_cw:
            result.append(reverse_contour(c))
        elif not clockwise_outer and is_cw:
            result.append(reverse_contour(c))
        else:
            result.append(c)
    return result


def render_strokes_to_contours(
    strokes: List[Dict[str, Any]],
    style: FontStyle,
    advance_width: float = 1000.0,
    to_font_upm: bool = False,
    ascender: float = 880.0,
    style_template: Optional[Dict[str, Any]] = None,
) -> List[Contour]:
    """Generate contours for all strokes in a glyph.

    Parametric strokes have the structure field applied to their skeleton BEFORE
    stroking so stroke weights remain faithful across face_ratio & aspect_ratio.
    Per-glyph density compensation keeps complex characters visually balanced.
    """
    n_strokes = len(strokes)
    dc = max(0.0, min(0.35, getattr(style, "density_compensation", 0.18)))
    if n_strokes > 5 and dc > 1e-4:
        density_scale = max(0.76, 1.0 - dc * min(1.0, (n_strokes - 5) / 10.0))
    else:
        density_scale = 1.0

    result: List[Contour] = []
    for st in strokes:
        # Hand-edited polygon outline override
        outline_groups = st.get("outline")
        if isinstance(outline_groups, list) and outline_groups:
            raw_out: List[Contour] = []
            for group in outline_groups:
                pts = group.get("points") if isinstance(group, dict) else None
                if not pts or len(pts) < 3:
                    continue
                raw_out.extend(_gen_polygon({"points": pts}, style))
            result.extend(
                transform_contours(raw_out, style=style, advance_width=advance_width, to_font_upm=to_font_upm, ascender=ascender)
            )
            continue

        st_type = str(st.get("type", "")).lower()
        fn = STROKE_DISPATCH.get(st_type)
        if fn is None:
            raise ValueError(
                f"Unsupported stroke type '{st_type}'. Supported: {', '.join(STROKE_DISPATCH.keys())}"
            )
        if st_type == "polygon":
            raw_poly = fn(st, style, density_scale=density_scale, style_template=style_template)
            result.extend(
                transform_contours(raw_poly, style=style, advance_width=advance_width, to_font_upm=to_font_upm, ascender=ascender)
            )
            continue

        # Transform skeleton coordinates first, then stroke!
        st_t = _transform_stroke_skeleton(st, style, advance_width=advance_width)
        contours = fn(st_t, style, density_scale=density_scale, style_template=style_template)
        if to_font_upm:
            result.extend(_flip_contours_to_upm(contours, ascender=ascender))
        else:
            result.extend(_round_contours(contours))

    return result


def contours_to_svg_path(contours: List[Contour]) -> str:
    """Serialize contours into an SVG path `d` attribute."""
    parts: List[str] = []
    for contour in contours:
        for op, pts in contour:
            if op == "M":
                parts.append(f"M {pts[0][0]:.2f} {pts[0][1]:.2f}")
            elif op == "L":
                parts.append(f"L {pts[0][0]:.2f} {pts[0][1]:.2f}")
            elif op == "C":
                parts.append(
                    f"C {pts[0][0]:.2f} {pts[0][1]:.2f} "
                    f"{pts[1][0]:.2f} {pts[1][1]:.2f} "
                    f"{pts[2][0]:.2f} {pts[2][1]:.2f}"
                )
            elif op == "Z":
                parts.append("Z")
    return " ".join(parts)
