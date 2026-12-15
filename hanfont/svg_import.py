"""SVG path parser, corner-preserving polygon ring simplifier, and viewBox normalizer."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from hanfont.strokes import Contour, Point, transform_contours
from hanfont.styles import FontStyle

_TOKEN_RE = re.compile(r"[MmLlHhVvCcQqZz]|[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")


def parse_svg_path_d(d: str) -> List[Contour]:
    """Parse an SVG path `d` string into cubic/line Contour commands."""
    tokens = _TOKEN_RE.findall(d)
    idx = 0
    n = len(tokens)
    contours: List[Contour] = []
    current: Contour = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    cmd = ""

    def next_float() -> float:
        nonlocal idx
        val = float(tokens[idx])
        idx += 1
        return val

    def is_cmd(tok: str) -> bool:
        return len(tok) == 1 and tok.isalpha()

    while idx < n:
        if is_cmd(tokens[idx]):
            cmd = tokens[idx]
            idx += 1
        elif not cmd:
            break

        if cmd in ("M", "m"):
            x, y = next_float(), next_float()
            if cmd == "m":
                x, y = cx + x, cy + y
            if current:
                contours.append(current)
            current = [("M", [(x, y)])]
            cx, cy = x, y
            sx, sy = x, y
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            x, y = next_float(), next_float()
            if cmd == "l":
                x, y = cx + x, cy + y
            current.append(("L", [(x, y)]))
            cx, cy = x, y
        elif cmd in ("H", "h"):
            x = next_float()
            if cmd == "h":
                x = cx + x
            current.append(("L", [(x, cy)]))
            cx = x
        elif cmd in ("V", "v"):
            y = next_float()
            if cmd == "v":
                y = cy + y
            current.append(("L", [(cx, y)]))
            cy = y
        elif cmd in ("C", "c"):
            x1, y1 = next_float(), next_float()
            x2, y2 = next_float(), next_float()
            x3, y3 = next_float(), next_float()
            if cmd == "c":
                x1, y1 = cx + x1, cy + y1
                x2, y2 = cx + x2, cy + y2
                x3, y3 = cx + x3, cy + y3
            current.append(("C", [(x1, y1), (x2, y2), (x3, y3)]))
            cx, cy = x3, y3
        elif cmd in ("Q", "q"):
            qx, qy = next_float(), next_float()
            x, y = next_float(), next_float()
            if cmd == "q":
                qx, qy = cx + qx, cy + qy
                x, y = cx + x, cy + y
            c1 = (cx + (2.0 / 3.0) * (qx - cx), cy + (2.0 / 3.0) * (qy - cy))
            c2 = (x + (2.0 / 3.0) * (qx - x), y + (2.0 / 3.0) * (qy - y))
            current.append(("C", [c1, c2, (x, y)]))
            cx, cy = x, y
        elif cmd in ("Z", "z"):
            current.append(("Z", []))
            contours.append(current)
            current = []
            cx, cy = sx, sy
            cmd = ""
        else:
            raise ValueError(f"Unsupported SVG path command: {cmd}")

    if current:
        current.append(("Z", []))
        contours.append(current)
    return contours


def load_svg_file(svg_path: Path | str) -> Tuple[List[str], List[float]]:
    """Extract all `<path d='...'>` strings and viewBox from an SVG file."""
    tree = ET.parse(str(svg_path))
    root = tree.getroot()
    vb_raw = root.attrib.get("viewBox")
    if vb_raw:
        parts = [float(p) for p in re.split(r"[\s,]+", vb_raw.strip()) if p]
        viewbox = parts[:4] if len(parts) >= 4 else [0.0, 0.0, 1000.0, 1000.0]
    else:
        w = float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1000")) or 1000)
        h = float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "1000")) or 1000)
        viewbox = [0.0, 0.0, w, h]

    paths: List[str] = []
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "path" and "d" in elem.attrib:
            d = elem.attrib["d"].strip()
            if d:
                paths.append(d)
    if not paths:
        raise ValueError(f"No <path d='...'> elements found in {svg_path}")
    return paths, viewbox


def _point_line_dist(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    seg_len = math.hypot(dx, dy)
    if seg_len < 1e-6:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    return abs(dy * p[0] - dx * p[1] + b[0] * a[1] - b[1] * a[0]) / seg_len


def _turning_angle_deg(prev_pt: Point, cur_pt: Point, next_pt: Point) -> float:
    """Return exterior turning angle in degrees (0 = straight line, 90 = right-angle corner)."""
    v1x, v1y = cur_pt[0] - prev_pt[0], cur_pt[1] - prev_pt[1]
    v2x, v2y = next_pt[0] - cur_pt[0], next_pt[1] - cur_pt[1]
    l1 = math.hypot(v1x, v1y)
    l2 = math.hypot(v2x, v2y)
    if l1 < 1e-6 or l2 < 1e-6:
        return 0.0
    cos_a = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
    return math.degrees(math.acos(cos_a))


def _rdp_simplify_open(pts: List[Point], eps: float) -> List[Point]:
    if len(pts) <= 2:
        return list(pts)
    ax, ay = pts[0]
    bx, by = pts[-1]
    dx, dy = bx - ax, by - ay
    seg_len = math.hypot(dx, dy)
    max_d = -1.0
    max_i = 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        if seg_len < 1e-6:
            d = math.hypot(px - ax, py - ay)
        else:
            d = abs(dy * px - dx * py + bx * ay - by * ax) / seg_len
        if d > max_d:
            max_d = d
            max_i = i
    if max_d > eps:
        left = _rdp_simplify_open(pts[: max_i + 1], eps)
        right = _rdp_simplify_open(pts[max_i:], eps)
        return left[:-1] + right
    return [pts[0], pts[-1]]


def _simplify_closed_ring(pts: List[Point], eps: float = 8.5) -> List[Point]:
    if len(pts) <= 4:
        return list(pts)
    n = len(pts)
    # Anchor split at the sharpest corner first so corners never get lost at the seam
    i0 = max(
        range(n),
        key=lambda i: _turning_angle_deg(pts[(i - 1) % n], pts[i], pts[(i + 1) % n]),
    )
    i1 = max(range(n), key=lambda i: (pts[i][0] - pts[i0][0]) ** 2 + (pts[i][1] - pts[i0][1]) ** 2)
    if i1 == i0:
        return list(pts)
    if i0 < i1:
        arc1 = _rdp_simplify_open(pts[i0 : i1 + 1], eps)
        arc2 = _rdp_simplify_open(pts[i1:] + pts[: i0 + 1], eps)
    else:
        arc1 = _rdp_simplify_open(pts[i0:] + pts[: i1 + 1], eps)
        arc2 = _rdp_simplify_open(pts[i1 : i0 + 1], eps)
    merged = arc1[:-1] + arc2[:-1]
    return merged if len(merged) >= 3 else list(pts)


def _prune_collinear_and_short_edges(
    pts: List[Point],
    tolerance: float = 8.5,
    min_edge: float = 14.0,
    angle_tol_deg: float = 12.0,
) -> List[Point]:
    """Iteratively remove near-collinear intermediate points and merge micro-edges while preserving sharp corners."""
    cur = list(pts)
    changed = True
    while changed and len(cur) > 3:
        changed = False
        n = len(cur)
        # Pass 1: Remove near-collinear points whose chord deviation is tiny
        for i in range(n):
            if len(cur) <= 3:
                break
            a = cur[(i - 1) % len(cur)]
            p = cur[i]
            b = cur[(i + 1) % len(cur)]
            turn = _turning_angle_deg(a, p, b)
            dist = _point_line_dist(p, a, b)
            if turn <= angle_tol_deg and dist <= tolerance * 1.15:
                cur.pop(i)
                changed = True
                break
        if changed:
            continue

        # Pass 2: Collapse micro-edges (< min_edge) by dropping the less sharp endpoint
        n = len(cur)
        for i in range(n):
            if len(cur) <= 3:
                break
            p1 = cur[i]
            p2 = cur[(i + 1) % n]
            edge_len = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if edge_len < min_edge:
                ang1 = _turning_angle_deg(cur[(i - 1) % n], p1, p2)
                ang2 = _turning_angle_deg(p1, p2, cur[(i + 2) % n])
                # Never collapse if BOTH endpoints are crisp corners (>=50 deg)
                if ang1 >= 50.0 and ang2 >= 50.0 and edge_len >= min_edge * 0.45:
                    continue
                drop_idx = i if ang1 < ang2 else (i + 1) % n
                cur.pop(drop_idx)
                changed = True
                break
    return cur


def _visvalingam_reduce(pts: List[Point], max_nodes: int) -> List[Point]:
    """Reduce a closed ring to at most `max_nodes` vertices by dropping smallest-area triangles."""
    cur = list(pts)
    target = max(3, int(max_nodes))
    while len(cur) > target:
        n = len(cur)
        best_i = 0
        best_cost = float("inf")
        for i in range(n):
            a = cur[(i - 1) % n]
            p = cur[i]
            b = cur[(i + 1) % n]
            area = 0.5 * abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
            # Protect sharp corners slightly by weighting cost by turning angle
            turn = _turning_angle_deg(a, p, b)
            cost = area * (1.0 + (turn / 60.0) ** 2)
            if cost < best_cost:
                best_cost = cost
                best_i = i
        cur.pop(best_i)
    return cur


def simplify_polygon_ring(
    pts: Sequence[Sequence[float]],
    tolerance: float = 8.5,
    min_edge: float = 14.0,
    angle_tol_deg: float = 12.0,
    max_nodes: Optional[int] = None,
) -> List[Point]:
    """Corner-preserving simplification for editable polygon rings in 1000x1000 design coordinates."""
    ring: List[Point] = [(float(p[0]), float(p[1])) for p in pts]
    if len(ring) <= 3:
        return [(round(x, 1), round(y, 1)) for x, y in ring]
    ring = _simplify_closed_ring(ring, eps=max(1.0, float(tolerance)))
    ring = _prune_collinear_and_short_edges(
        ring,
        tolerance=max(1.0, float(tolerance)),
        min_edge=max(2.0, float(min_edge)),
        angle_tol_deg=max(2.0, float(angle_tol_deg)),
    )
    if max_nodes is not None and len(ring) > max_nodes:
        ring = _visvalingam_reduce(ring, max_nodes=max_nodes)
    return [(round(x, 1), round(y, 1)) for x, y in ring]


def svg_paths_to_design_rings(
    svg_paths: Sequence[str],
    viewbox: Sequence[float],
    tolerance: float = 8.5,
    min_edge: float = 14.0,
    angle_tol_deg: float = 12.0,
    max_nodes_per_ring: Optional[int] = None,
) -> List[List[Point]]:
    """Extract clean, low-node editable polygon rings from svg path strings in the 1000x1000
    design grid (before style transform). One ring per closed sub-path."""
    vx, vy, vw, vh = (float(viewbox[0]), float(viewbox[1]), float(viewbox[2]), float(viewbox[3]))
    scale = min(1000.0 / max(vw, 1e-3), 1000.0 / max(vh, 1e-3))
    ox = (1000.0 - vw * scale) * 0.5
    oy = (1000.0 - vh * scale) * 0.5

    def map_pt(p: Point) -> Point:
        return ((p[0] - vx) * scale + ox, (p[1] - vy) * scale + oy)

    rings: List[List[Point]] = []
    for d in svg_paths:
        for contour in parse_svg_path_d(d):
            pts: List[Point] = []
            for op, cps in contour:
                if op in ("M", "L"):
                    pts.append(map_pt(cps[0]))
                elif op == "C":
                    a = pts[-1] if pts else map_pt(cps[0])
                    p1, p2, b = (map_pt(cps[0]), map_pt(cps[1]), map_pt(cps[2]))
                    chord = math.hypot(b[0] - a[0], b[1] - a[1])
                    # Sample sparingly so straight/gentle curves don't inject redundant nodes
                    nseg = max(1, min(3, int(round(chord / 75.0)) + 1))
                    for i in range(1, nseg + 1):
                        t = i / nseg
                        u = 1.0 - t
                        pts.append((
                            u * u * u * a[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * b[0],
                            u * u * u * a[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * b[1],
                        ))
            if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 3.0:
                pts.pop()
            if len(pts) >= 3:
                simplified = simplify_polygon_ring(
                    pts,
                    tolerance=tolerance,
                    min_edge=min_edge,
                    angle_tol_deg=angle_tol_deg,
                    max_nodes=max_nodes_per_ring,
                )
                if len(simplified) >= 3:
                    rings.append(simplified)
    return rings


def svg_paths_to_contours(
    svg_paths: Sequence[str],
    viewbox: Sequence[float],
    style: FontStyle,
    advance_width: float = 1000.0,
    to_font_upm: bool = False,
    ascender: float = 880.0,
) -> List[Contour]:
    """Normalize SVG paths from `viewbox` into 1000x1000 design grid or Font UPM."""
    vx, vy, vw, vh = (float(viewbox[0]), float(viewbox[1]), float(viewbox[2]), float(viewbox[3]))
    scale = min(advance_width / max(vw, 1e-3), 1000.0 / max(vh, 1e-3))
    ox = (advance_width - vw * scale) * 0.5
    oy = (1000.0 - vh * scale) * 0.5

    def map_pt(p: Point) -> Point:
        return ((p[0] - vx) * scale + ox, (p[1] - vy) * scale + oy)

    mapped: List[Contour] = []
    for d in svg_paths:
        for contour in parse_svg_path_d(d):
            nc: Contour = [(op, [map_pt(p) for p in pts]) for op, pts in contour]
            mapped.append(nc)

    return transform_contours(
        mapped,
        style=style,
        advance_width=advance_width,
        to_font_upm=to_font_upm,
        ascender=ascender,
    )
