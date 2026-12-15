"""Intelligent image-to-master style extraction and high-precision sub-pixel vector glyph tracing.

v0.3 Upgrade:
- Continuous grayscale cubic upsampling + sub-pixel Marching Squares (0.01px precision)
  eliminates hard-threshold pixel staircases completely.
- Corner-preserving Taubin (zero-shrinkage) smoothing removes micro-ripples without
  rounding sharp Chinese Songti/Heiti corners or thinning strokes.
- Philip Schneider least-squares Cubic Bézier curve fitting with adaptive recursive
  subdivision + straight-line / orthogonal snapping produces foundry-grade smooth
  glyph outlines even at 300pt+ display sizes.
"""

from __future__ import annotations

import base64
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from hanfont.project import GlyphRecord
from hanfont.layout import (
    check_box_completeness,
    detect_layout_from_ink,
    expand_box_to_complete_ink,
    render_detection_overlay,
    render_verification_sheet,
    suppress_page_rulers,
)
from hanfont.styles import FontStyle


def _load_image_gray(image_path: Path | str | None = None, image_bytes: bytes | None = None) -> np.ndarray:
    """Load an image from path or raw bytes into a clean uint8 grayscale array."""
    if image_bytes is not None:
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_UNCHANGED)
    elif image_path is not None:
        img = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED)
    else:
        raise ValueError("Provide either image_path or image_bytes")

    if img is None:
        raise ValueError("Failed to decode image")

    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255.0
        rgb = img[:, :, :3].astype(np.float32)
        white = np.full_like(rgb, 255.0)
        comp = (rgb * alpha + white * (1.0 - alpha)).astype(np.uint8)
        gray = cv2.cvtColor(comp, cv2.COLOR_BGR2GRAY)
    elif img.ndim == 3:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    else:
        gray = img.copy()
    return gray


def decode_base64_image(data_url_or_b64: str) -> bytes:
    """Decode raw base64 or `data:image/...;base64,...` string into bytes."""
    s = data_url_or_b64.strip()
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1]
    return base64.b64decode(s)


def _binarize_ink(gray: np.ndarray) -> Tuple[np.ndarray, float, bool]:
    """Return (binary ink mask 0/255, otsu threshold, inverted_polarity).

    inverted_polarity=True means dark ink on light background (standard).
    """
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    otsu_val, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    h, w = thresh.shape
    border = np.concatenate([thresh[0, :], thresh[-1, :], thresh[:, 0], thresh[:, -1]])
    dark_on_light = True
    # Only treat as light-on-dark if BOTH outer border AND majority of the whole image are dark
    # (prevents dark scanner margins / woodblock borders on scanned PDFs from inverting the page)
    if np.mean(border) > 127.0 and float(np.mean(thresh > 0)) > 0.55:
        thresh = 255 - thresh
        dark_on_light = False

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(thresh, connectivity=8)
    min_area = max(4, int((h * w) * 0.00004))
    cleaned = np.zeros_like(thresh)
    for i in range(1, num_labels):
        if stats[i, cv2.CC_STAT_AREA] >= min_area:
            cleaned[labels == i] = 255
    return cleaned, float(otsu_val), dark_on_light


def _merge_1d_intervals(proj: np.ndarray, expected_count: Optional[int] = None) -> List[Tuple[int, int]]:
    """Split a 1D ink projection into character intervals, keeping CJK radicals intact."""
    active = proj > 0
    if not np.any(active):
        return []

    raw: List[Tuple[int, int]] = []
    in_seg = False
    start = 0
    for i, val in enumerate(active):
        if val and not in_seg:
            start = i
            in_seg = True
        elif not val and in_seg:
            raw.append((start, i))
            in_seg = False
    if in_seg:
        raw.append((start, len(active)))

    if expected_count is not None and expected_count == 1:
        return [(raw[0][0], raw[-1][1])]

    if len(raw) <= 1:
        return raw

    intervals = list(raw)
    if expected_count is not None and expected_count > 1:
        while len(intervals) > expected_count:
            gaps = [intervals[i + 1][0] - intervals[i][1] for i in range(len(intervals) - 1)]
            idx = int(np.argmin(gaps))
            intervals[idx : idx + 2] = [(intervals[idx][0], intervals[idx + 1][1])]
        while len(intervals) < expected_count:
            widths = [b - a for a, b in intervals]
            idx = int(np.argmax(widths))
            a, b = intervals[idx]
            if b - a < 10:
                break
            lo = a + int((b - a) * 0.25)
            hi = a + int((b - a) * 0.75)
            split = lo + int(np.argmin(proj[lo:hi]))
            intervals[idx : idx + 1] = [(a, split), (split, b)]
        return intervals

    total_span = intervals[-1][1] - intervals[0][0]
    median_w = float(np.median([b - a for a, b in intervals]))
    gap_thresh = max(4.0, min(median_w * 0.45, total_span * 0.08))
    merged: List[Tuple[int, int]] = [intervals[0]]
    for a, b in intervals[1:]:
        prev_a, prev_b = merged[-1]
        if (a - prev_b) <= gap_thresh:
            merged[-1] = (prev_a, b)
        else:
            merged.append((a, b))
    return merged


def segment_character_boxes(
    ink_mask: np.ndarray,
    expected_count: Optional[int] = None,
) -> List[Tuple[int, int, int, int]]:
    """Return list of (x, y, w, h) bounding boxes for characters in the image."""
    ys, xs = np.where(ink_mask > 0)
    if len(xs) == 0:
        raise ValueError("No ink pixels detected in image")

    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    crop = ink_mask[y0:y1, x0:x1]
    ch, cw = crop.shape

    if expected_count == 1:
        return [(x0, y0, cw, ch)]

    vertical_layout = ch > cw * 1.45
    if vertical_layout:
        proj = np.sum(crop > 0, axis=1)
        segs = _merge_1d_intervals(proj, expected_count=expected_count)
        boxes = []
        for sy0, sy1 in segs:
            sub = crop[sy0:sy1, :]
            sxs = np.where(np.sum(sub > 0, axis=0) > 0)[0]
            if len(sxs) == 0:
                continue
            bx0, bx1 = int(sxs.min()), int(sxs.max()) + 1
            boxes.append((x0 + bx0, y0 + sy0, bx1 - bx0, sy1 - sy0))
        return boxes or [(x0, y0, cw, ch)]
    else:
        proj = np.sum(crop > 0, axis=0)
        segs = _merge_1d_intervals(proj, expected_count=expected_count)
        boxes = []
        for sx0, sx1 in segs:
            sub = crop[:, sx0:sx1]
            sys = np.where(np.sum(sub > 0, axis=1) > 0)[0]
            if len(sys) == 0:
                continue
            by0, by1 = int(sys.min()), int(sys.max()) + 1
            boxes.append((x0 + sx0, y0 + by0, sx1 - sx0, by1 - by0))
        return boxes or [(x0, y0, cw, ch)]


def _normalize_cell(ink_mask: np.ndarray, box: Tuple[int, int, int, int], size: int = 256, pad_ratio: float = 0.08) -> np.ndarray:
    """Extract and center a character box inside a square binary mask (for master analysis)."""
    x, y, w, h = box
    crop = ink_mask[y : y + h, x : x + w]
    inner = int(size * (1.0 - 2.0 * pad_ratio))
    scale = min(inner / max(w, 1), inner / max(h, 1))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    _, resized = cv2.threshold(resized, 127, 255, cv2.THRESH_BINARY)
    canvas = np.zeros((size, size), dtype=np.uint8)
    ox = (size - nw) // 2
    oy = (size - nh) // 2
    canvas[oy : oy + nh, ox : ox + nw] = resized
    return canvas


def _normalize_continuous_field(
    gray: np.ndarray,
    box: Tuple[int, int, int, int],
    otsu_val: float,
    dark_on_light: bool,
    size: int = 768,
    pad_ratio: float = 0.07,
) -> np.ndarray:
    """Create a smooth, high-res float32 ink field in [0.0, 1.0] (ink=1, bg=0) preserving anti-aliasing."""
    x, y, w, h = box
    gh, gw = gray.shape
    # Respect the exact crop box so neighboring rulers/characters never bleed in
    mx0 = max(0, int(round(x)))
    my0 = max(0, int(round(y)))
    mx1 = min(gw, max(mx0 + 1, int(round(x + w))))
    my1 = min(gh, max(my0 + 1, int(round(y + h))))
    crop_u8 = gray[my0:my1, mx0:mx1]
    crop_g = crop_u8.astype(np.float32)

    # Compute local Otsu & local polarity directly on this crop box so yellowed/shaded
    # ancient-book paper or dark PDF scan margins NEVER create a solid black background box
    if crop_u8.shape[0] >= 3 and crop_u8.shape[1] >= 3:
        crop_blur = cv2.GaussianBlur(crop_u8, (3, 3), 0)
    else:
        crop_blur = crop_u8
    local_otsu, _ = cv2.threshold(crop_blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    local_otsu = float(local_otsu)

    p_low = float(np.percentile(crop_g, 8))
    p_high = float(np.percentile(crop_g, 92))
    span = max(20.0, p_high - p_low)

    # Estimate local border brightness (1-2px perimeter of the crop)
    ch_c, cw_c = crop_g.shape[:2]
    b_top = crop_g[: min(2, ch_c), :].ravel()
    b_bot = crop_g[max(0, ch_c - 2) :, :].ravel()
    b_left = crop_g[:, : min(2, cw_c)].ravel()
    b_right = crop_g[:, max(0, cw_c - 2) :].ravel()
    border_med = float(np.median(np.concatenate([b_top, b_bot, b_left, b_right])))
    dark_frac = float(np.mean(crop_g < local_otsu))

    # Dark ink on light/yellowed paper is standard; only invert for genuine light-on-dark (e.g. rubbings/dark UI)
    local_dark_on_light = True
    if border_med < local_otsu and dark_frac > 0.58:
        local_dark_on_light = False

    if local_dark_on_light:
        bg_level = float(np.percentile(crop_g, 90))
        ink_level = p_low
        eff_thresh = float(np.clip(local_otsu, ink_level + 0.16 * span, bg_level - max(14.0, 0.20 * span)))
        field = np.clip((eff_thresh - crop_g) / (span * 0.5) * 0.5 + 0.5, 0.0, 1.0)
    else:
        bg_level = float(np.percentile(crop_g, 10))
        ink_level = p_high
        eff_thresh = float(np.clip(local_otsu, bg_level + max(14.0, 0.20 * span), ink_level - 0.16 * span))
        field = np.clip((crop_g - eff_thresh) / (span * 0.5) * 0.5 + 0.5, 0.0, 1.0)

    # Final polarity sanity check: if both perimeter and whole crop are >72% ink, background is inverted
    f_border = np.concatenate([field[0, :], field[-1, :], field[:, 0], field[:, -1]])
    if float(np.mean(f_border >= 0.5)) > 0.72 and float(np.mean(field >= 0.5)) > 0.72:
        field = 1.0 - field

    cw, ch = mx1 - mx0, my1 - my0
    inner = int(size * (1.0 - 2.0 * pad_ratio))
    scale = min(inner / max(cw, 1), inner / max(ch, 1))
    nw = max(4, int(round(cw * scale)))
    nh = max(4, int(round(ch * scale)))

    # Cubic upsampling reconstructs smooth curved edges from lower-resolution inputs
    interp = cv2.INTER_CUBIC if scale >= 1.0 else cv2.INTER_AREA
    resized = cv2.resize(field, (nw, nh), interpolation=interp)

    canvas = np.zeros((size, size), dtype=np.float32)
    ox = (size - nw) // 2
    oy = (size - nh) // 2
    canvas[oy : oy + nh, ox : ox + nw] = np.clip(resized, 0.0, 1.0)

    # Adaptive Gaussian anti-staircase smoothing: stronger when input was heavily upscaled
    sigma = float(np.clip(1.1 + max(0.0, scale - 1.0) * 0.65, 1.1, 4.2))
    ksize = int(round(sigma * 3.0)) * 2 + 1
    smoothed = cv2.GaussianBlur(canvas, (ksize, ksize), sigmaX=sigma, sigmaY=sigma)
    return smoothed


# ---------------------------------------------------------------------------
# Sub-pixel Marching Squares (0.01px iso-contour extraction)
# ---------------------------------------------------------------------------

# Edge table for 4-bit cell code (tl=8, tr=4, br=2, bl=1)
# Edges: 0=top (tl-tr), 1=right (tr-br), 2=bottom (br-bl), 3=left (bl-tl)
_MS_TABLE: Dict[int, List[Tuple[int, int]]] = {
    0: [],
    1: [(3, 2)],
    2: [(2, 1)],
    3: [(3, 1)],
    4: [(1, 0)],
    5: [(3, 0), (1, 2)],
    6: [(2, 0)],
    7: [(3, 0)],
    8: [(0, 3)],
    9: [(0, 2)],
    10: [(0, 1), (2, 3)],
    11: [(0, 1)],
    12: [(1, 3)],
    13: [(1, 2)],
    14: [(2, 3)],
    15: [],
}


def _extract_subpixel_contours(field: np.ndarray, level: float = 0.5) -> List[Tuple[np.ndarray, bool]]:
    """Extract sub-pixel closed contours via Marching Squares on a float32 field.

    Returns list of (points_Nx2_in_pixel_coords, is_hole).
    """
    h, w = field.shape
    v_tl = field[:-1, :-1]
    v_tr = field[:-1, 1:]
    v_br = field[1:, 1:]
    v_bl = field[1:, :-1]

    code = (
        ((v_tl >= level).astype(np.uint8) << 3)
        | ((v_tr >= level).astype(np.uint8) << 2)
        | ((v_br >= level).astype(np.uint8) << 1)
        | (v_bl >= level).astype(np.uint8)
    )

    ys, xs = np.where((code != 0) & (code != 15))
    if len(xs) == 0:
        return []

    def interp(va: float, vb: float) -> float:
        denom = vb - va
        if abs(denom) < 1e-6:
            return 0.5
        return float(np.clip((level - va) / denom, 0.02, 0.98))

    # Quantized edge keys: (edge_orientation, row, col) so adjacent cells match exactly
    def edge_key_and_pt(r: int, c: int, e: int) -> Tuple[Tuple[int, int, int], Tuple[float, float]]:
        if e == 0:  # top edge: horizontal at (r, c)
            t = interp(float(field[r, c]), float(field[r, c + 1]))
            return (0, r, c), (c + t, float(r))
        if e == 2:  # bottom edge: horizontal at (r+1, c)
            t = interp(float(field[r + 1, c]), float(field[r + 1, c + 1]))
            return (0, r + 1, c), (c + t, float(r + 1))
        if e == 3:  # left edge: vertical at (r, c)
            t = interp(float(field[r, c]), float(field[r + 1, c]))
            return (1, r, c), (float(c), r + t)
        # e == 1: right edge: vertical at (r, c+1)
        t = interp(float(field[r, c + 1]), float(field[r + 1, c + 1]))
        return (1, r, c + 1), (float(c + 1), r + t)

    next_map: Dict[Tuple[int, int, int], Tuple[Tuple[int, int, int], Tuple[float, float]]] = {}
    pt_map: Dict[Tuple[int, int, int], Tuple[float, float]] = {}

    for r_np, c_np in zip(ys, xs):
        r, c = int(r_np), int(c_np)
        cd = int(code[r, c])
        segs = _MS_TABLE[cd]
        # Disambiguate saddle cases (5 and 10) using cell center value
        if cd in (5, 10):
            center = 0.25 * (
                float(field[r, c]) + float(field[r, c + 1])
                + float(field[r + 1, c + 1]) + float(field[r + 1, c])
            )
            if (cd == 5 and center < level) or (cd == 10 and center >= level):
                segs = [(3, 2), (1, 0)] if cd == 5 else [(0, 3), (2, 1)]
        for e_from, e_to in segs:
            k1, p1 = edge_key_and_pt(r, c, e_from)
            k2, p2 = edge_key_and_pt(r, c, e_to)
            next_map[k1] = (k2, p2)
            pt_map[k1] = p1
            pt_map[k2] = p2

    visited: set[Tuple[int, int, int]] = set()
    loops: List[Tuple[np.ndarray, bool]] = []

    for start_key in list(next_map.keys()):
        if start_key in visited:
            continue
        curr = start_key
        pts: List[Tuple[float, float]] = []
        while curr not in visited and curr in next_map:
            visited.add(curr)
            pts.append(pt_map[curr])
            curr, _ = next_map[curr]
            if curr == start_key:
                break
        if len(pts) < 12:
            continue
        arr = np.asarray(pts, dtype=np.float64)
        # Shoelace signed area in top-down coords:
        # With _MS_TABLE oriented so ink (>=level) is always on the LEFT of the directed edge:
        #   - Outer contours have signed_area < 0 (CCW in Y-down -> CW in Y-up)
        #   - Inner holes have signed_area > 0 (CW in Y-down -> CCW in Y-up)
        # Verify directly by signed area magnitude & ink test!
        x_p, y_p = arr[:, 0], arr[:, 1]
        area = 0.5 * float(np.sum(x_p * np.roll(y_p, -1) - np.roll(x_p, -1) * y_p))
        if abs(area) < 28.0:
            continue
        # Test a point slightly along the left normal of segment 0 to confirm outer vs hole
        is_hole = area > 0.0
        # Double-check against actual ink field at polygon's winding polarity
        p_a = arr[0]
        p_b = arr[min(4, len(arr) - 1)]
        dv = p_b - p_a
        ln = float(np.linalg.norm(dv))
        if ln > 1e-4:
            # Interior of a CW (area > 0 in Y-down) loop is to the right of directed edge
            nx, ny = -dv[1] / ln, dv[0] / ln
            mid = 0.5 * (p_a + p_b)
            # Sample on both sides
            s_pos = field[
                int(np.clip(round(mid[1] + ny * 2.0), 0, h - 1)),
                int(np.clip(round(mid[0] + nx * 2.0), 0, w - 1)),
            ]
            s_neg = field[
                int(np.clip(round(mid[1] - ny * 2.0), 0, h - 1)),
                int(np.clip(round(mid[0] - nx * 2.0), 0, w - 1)),
            ]
            # For Y-down: if area > 0, interior is in (+nx, +ny) direction; hole means interior is bg (<0.5)
            interior_val = s_pos if area > 0 else s_neg
            is_hole = bool(interior_val < level)

        loops.append((arr, is_hole))

    return loops


# ---------------------------------------------------------------------------
# Corner-Preserving Taubin Smoothing + Schneider Least-Squares Cubic Bézier Fit
# ---------------------------------------------------------------------------

def _resample_closed_polyline(pts: np.ndarray, step: float = 4.0) -> np.ndarray:
    """Resample a closed contour to uniform arc-length spacing for stable corner detection."""
    diffs = np.roll(pts, -1, axis=0) - pts
    seg_lens = np.linalg.norm(diffs, axis=1)
    total = float(np.sum(seg_lens))
    if total < step * 4:
        return pts
    n_out = max(12, int(round(total / step)))
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    targets = np.linspace(0.0, total, n_out, endpoint=False)
    out = np.empty((n_out, 2), dtype=np.float64)
    idx = 0
    for i, t in enumerate(targets):
        while idx < len(seg_lens) - 1 and cum[idx + 1] < t:
            idx += 1
        sl = seg_lens[idx]
        u = (t - cum[idx]) / sl if sl > 1e-6 else 0.0
        p0 = pts[idx]
        p1 = pts[(idx + 1) % len(pts)]
        out[i] = p0 + (p1 - p0) * u
    return out


def _detect_corners(pts: np.ndarray, k: int = 4, angle_deg: float = 40.0) -> List[int]:
    """Detect sharp corner indices on a uniformly sampled closed contour using k-cosine."""
    n = len(pts)
    if n < 2 * k + 2:
        return []
    cos_thresh = math.cos(math.radians(angle_deg))
    scores = np.zeros(n, dtype=np.float64)
    for i in range(n):
        v_prev = pts[i] - pts[(i - k) % n]
        v_next = pts[(i + k) % n] - pts[i]
        l1 = float(np.linalg.norm(v_prev))
        l2 = float(np.linalg.norm(v_next))
        if l1 < 1e-4 or l2 < 1e-4:
            continue
        cos_a = float(np.clip(np.dot(v_prev, v_next) / (l1 * l2), -1.0, 1.0))
        # cos_a close to 1 => straight; lower cos_a => sharper turn
        if cos_a < cos_thresh:
            scores[i] = 1.0 - cos_a

    # Non-maximum suppression within window k
    corners: List[int] = []
    for i in range(n):
        if scores[i] <= 0.0:
            continue
        window = [scores[(i + d) % n] for d in range(-k, k + 1)]
        if scores[i] >= max(window) and (not corners or (i - corners[-1]) > k):
            corners.append(i)
    if len(corners) >= 2 and (n - corners[-1] + corners[0]) <= k:
        if scores[corners[0]] >= scores[corners[-1]]:
            corners.pop()
        else:
            corners.pop(0)
    return corners


def _taubin_smooth(pts: np.ndarray, pinned: set[int], iters: int = 5, lam: float = 0.45, mu: float = -0.47) -> np.ndarray:
    """Zero-shrinkage Taubin smoothing on non-corner vertices."""
    cur = pts.copy()
    n = len(cur)
    if n < 6:
        return cur
    pin_mask = np.zeros(n, dtype=bool)
    for idx in pinned:
        pin_mask[idx] = True

    for _ in range(iters):
        for w in (lam, mu):
            lap = 0.5 * (np.roll(cur, 1, axis=0) + np.roll(cur, -1, axis=0)) - cur
            lap[pin_mask] = 0.0
            cur = cur + w * lap
    return cur


def _unit_vec(v: np.ndarray) -> np.ndarray:
    ln = float(np.linalg.norm(v))
    return v / ln if ln > 1e-6 else np.array([1.0, 0.0], dtype=np.float64)


def _eval_cubic(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray, p3: np.ndarray, u: np.ndarray) -> np.ndarray:
    om = 1.0 - u
    return (
        (om ** 3)[:, None] * p0
        + (3.0 * (om ** 2) * u)[:, None] * p1
        + (3.0 * om * (u ** 2))[:, None] * p2
        + (u ** 3)[:, None] * p3
    )


def _chord_length_params(pts: np.ndarray) -> np.ndarray:
    diffs = np.diff(pts, axis=0)
    lens = np.linalg.norm(diffs, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(lens)])
    total = cum[-1]
    return cum / total if total > 1e-6 else np.linspace(0.0, 1.0, len(pts))


def _fit_single_cubic(
    pts: np.ndarray,
    u: np.ndarray,
    t_hat1: np.ndarray,
    t_hat2: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Philip Schneider least-squares cubic Bézier fit for an ordered point sequence."""
    p0 = pts[0]
    p3 = pts[-1]
    dist = float(np.linalg.norm(p3 - p0))
    if len(pts) <= 2 or dist < 1e-4:
        return p0, p0 + t_hat1 * (dist / 3.0), p3 + t_hat2 * (dist / 3.0), p3

    om = 1.0 - u
    b0 = om ** 3
    b1 = 3.0 * (om ** 2) * u
    b2 = 3.0 * om * (u ** 2)
    b3 = u ** 3

    a1 = b1[:, None] * t_hat1[None, :]
    a2 = b2[:, None] * t_hat2[None, :]

    c00 = float(np.sum(a1 * a1))
    c01 = float(np.sum(a1 * a2))
    c11 = float(np.sum(a2 * a2))

    rhs = pts - ((b0 + b1)[:, None] * p0[None, :] + (b2 + b3)[:, None] * p3[None, :])
    x0 = float(np.sum(a1 * rhs))
    x1 = float(np.sum(a2 * rhs))

    det = c00 * c11 - c01 * c01
    if abs(det) > 1e-6:
        alpha1 = (c11 * x0 - c01 * x1) / det
        alpha2 = (c00 * x1 - c01 * x0) / det
    else:
        alpha1 = alpha2 = dist / 3.0

    # Guard against wild or negative handle lengths
    seg_eps = 1e-3 * dist
    if alpha1 < seg_eps or alpha2 < seg_eps or alpha1 > dist * 1.2 or alpha2 > dist * 1.2:
        alpha1 = alpha2 = dist / 3.0

    return p0, p0 + t_hat1 * alpha1, p3 + t_hat2 * alpha2, p3


def _fit_cubic_recursive(
    pts: np.ndarray,
    t_hat1: np.ndarray,
    t_hat2: np.ndarray,
    max_error: float,
    line_tol: float,
    depth: int = 0,
) -> List[Tuple[str, List[Tuple[float, float]]]]:
    """Recursively fit a sequence of points into optimal straight lines and cubic Béziers."""
    n = len(pts)
    p0, p3 = pts[0], pts[-1]
    if n <= 2:
        return [("L", [(float(p3[0]), float(p3[1]))])]

    # 1. Check if segment is cleanly representable as a single straight line
    chord = p3 - p0
    chord_len = float(np.linalg.norm(chord))
    if chord_len > 1e-4:
        # 2D scalar cross product (NumPy 2.x removed np.cross for 2D vectors)
        rel = pts[1:-1] - p0
        perp = np.abs(rel[:, 0] * chord[1] - rel[:, 1] * chord[0]) / chord_len
        if float(np.max(perp)) <= line_tol:
            return [("L", [(float(p3[0]), float(p3[1]))])]

    # 2. Fit a single least-squares cubic Bézier + 2-iter Newton-Raphson reparameterization
    u = _chord_length_params(pts)
    _, c1, c2, _ = _fit_single_cubic(pts, u, t_hat1, t_hat2)
    fitted = _eval_cubic(p0, c1, c2, p3, u)
    errs = np.linalg.norm(fitted - pts, axis=1)
    max_idx = int(np.argmax(errs))
    err = float(errs[max_idx])

    if err > max_error and err < max_error * 4.0 and n > 4:
        for _ in range(2):
            om = 1.0 - u
            q = _eval_cubic(p0, c1, c2, p3, u)
            q1 = (
                (3.0 * om * om)[:, None] * (c1 - p0)
                + (6.0 * om * u)[:, None] * (c2 - c1)
                + (3.0 * u * u)[:, None] * (p3 - c2)
            )
            q2 = (
                (6.0 * om)[:, None] * (c2 - 2.0 * c1 + p0)
                + (6.0 * u)[:, None] * (p3 - 2.0 * c2 + c1)
            )
            diff = q - pts
            num = np.sum(diff * q1, axis=1)
            den = np.sum(q1 * q1, axis=1) + np.sum(diff * q2, axis=1)
            step = np.where(np.abs(den) > 1e-6, num / den, 0.0)
            u_new = np.clip(u - step, 0.0, 1.0)
            u_new[0] = 0.0
            u_new[-1] = 1.0
            _, c1_new, c2_new, _ = _fit_single_cubic(pts, u_new, t_hat1, t_hat2)
            fitted_new = _eval_cubic(p0, c1_new, c2_new, p3, u_new)
            errs_new = np.linalg.norm(fitted_new - pts, axis=1)
            new_max_idx = int(np.argmax(errs_new))
            new_err = float(errs_new[new_max_idx])
            if new_err < err:
                u, c1, c2, errs, max_idx, err = u_new, c1_new, c2_new, errs_new, new_max_idx, new_err
                if err <= max_error:
                    break
            else:
                break

    if err <= max_error or depth >= 7 or n <= 4:
        return [
            (
                "C",
                [
                    (float(c1[0]), float(c1[1])),
                    (float(c2[0]), float(c2[1])),
                    (float(p3[0]), float(p3[1])),
                ],
            )
        ]

    # 3. Subdivide at worst-error point with G1 continuous shared tangent
    split = max(2, min(n - 3, max_idx))
    v_left = pts[split - 1] - pts[split]
    v_right = pts[split] - pts[split + 1]
    t_center = _unit_vec(v_left + v_right)

    left_cmds = _fit_cubic_recursive(pts[: split + 1], t_hat1, t_center, max_error, line_tol, depth + 1)
    right_cmds = _fit_cubic_recursive(pts[split:], -t_center, t_hat2, max_error, line_tol, depth + 1)
    return left_cmds + right_cmds


def _snap_orthogonal_endpoints(cmds: List[Tuple[str, List[Tuple[float, float]]]], start_pt: Tuple[float, float]) -> List[Tuple[str, List[Tuple[float, float]]]]:
    """Snap near-horizontal or near-vertical straight lines (<1.2 deg) to crisp axis alignment."""
    out: List[Tuple[str, List[Tuple[float, float]]]] = []
    cx, cy = start_pt
    tan_tol = math.tan(math.radians(1.2))
    for op, pts in cmds:
        if op == "L":
            nx, ny = pts[0]
            dx, dy = abs(nx - cx), abs(ny - cy)
            if dx > 25.0 and dy / dx < tan_tol:
                ny = cy
            elif dy > 25.0 and dx / dy < tan_tol:
                nx = cx
            out.append(("L", [(nx, ny)]))
            cx, cy = nx, ny
        elif op == "C":
            out.append((op, pts))
            cx, cy = pts[2]
        else:
            out.append((op, pts))
    return out


def _contour_to_fitted_svg_path(
    pts_upm: np.ndarray,
    max_error: float = 1.6,
    corner_angle_deg: float = 40.0,
    smooth: float = 0.22,
) -> str:
    """Convert a sub-pixel closed contour (in 1000x1000 UPM) to an ultra-smooth SVG path."""
    resampled = _resample_closed_polyline(pts_upm, step=5.0)
    if len(resampled) < 6:
        return ""

    k = max(3, min(7, len(resampled) // 28))
    corners = _detect_corners(resampled, k=k, angle_deg=corner_angle_deg)
    smoothed = _taubin_smooth(resampled, set(corners), iters=max(0, min(12, int(round(smooth * 22.0)))))

    n = len(smoothed)
    line_tol = max(0.8, max_error * 0.72)
    all_cmds: List[Tuple[str, List[Tuple[float, float]]]] = []

    if not corners:
        # Fully smooth closed loop (e.g., round dot or circular counter): split into 2 halves
        corners = [0, n // 2]

    # Build ordered segments between consecutive corners wrapping around the loop
    start_pt = (float(smoothed[corners[0]][0]), float(smoothed[corners[0]][1]))
    for idx_c in range(len(corners)):
        a = corners[idx_c]
        b = corners[(idx_c + 1) % len(corners)]
        if b > a:
            seg = smoothed[a : b + 1]
        else:
            seg = np.vstack([smoothed[a:], smoothed[: b + 1]])
        if len(seg) < 2:
            continue
        t_step = min(3, len(seg) - 1)
        t_hat1 = _unit_vec(seg[t_step] - seg[0])
        t_hat2 = _unit_vec(seg[-1 - t_step] - seg[-1])
        seg_cmds = _fit_cubic_recursive(seg, t_hat1, t_hat2, max_error=max_error, line_tol=line_tol)
        all_cmds.extend(seg_cmds)

    all_cmds = _snap_orthogonal_endpoints(all_cmds, start_pt)

    parts = [f"M {start_pt[0]:.2f} {start_pt[1]:.2f}"]
    for op, pts in all_cmds:
        if op == "L":
            parts.append(f"L {pts[0][0]:.2f} {pts[0][1]:.2f}")
        elif op == "C":
            parts.append(
                f"C {pts[0][0]:.2f} {pts[0][1]:.2f} "
                f"{pts[1][0]:.2f} {pts[1][1]:.2f} "
                f"{pts[2][0]:.2f} {pts[2][1]:.2f}"
            )
    parts.append("Z")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Master Style Extraction (unchanged precision with 35px directional kernels)
# ---------------------------------------------------------------------------

def _measure_ridge_width(dist: np.ndarray, mask: np.ndarray) -> float:
    if not np.any(mask > 0):
        return 0.0
    vals = dist[mask > 0]
    vals = vals[vals > 0.5]
    if len(vals) == 0:
        return 0.0
    return float(np.percentile(vals, 85) * 2.0)


def _estimate_horizontal_serif(cell: np.ndarray, h_mask: np.ndarray, h_px: float) -> float:
    if h_px <= 1.0 or not np.any(h_mask > 0):
        return 0.0
    num, labels, stats, _ = cv2.connectedComponentsWithStats(h_mask, connectivity=8)
    ratios: List[float] = []
    for i in range(1, num):
        x, y, w, h, _ = stats[i]
        if w < 24 or w < h * 2.0:
            continue
        mid_x0 = x + int(w * 0.25)
        mid_x1 = x + int(w * 0.65)
        end_x0 = x + int(w * 0.70)
        end_x1 = min(cell.shape[1], x + w + 6)
        mid_slice = cell[max(0, y - 6) : min(cell.shape[0], y + h + 6), mid_x0:mid_x1]
        end_slice = cell[max(0, y - 18) : min(cell.shape[0], y + h + 18), end_x0:end_x1]
        mid_cols = np.sum(mid_slice > 0, axis=0)
        end_cols = np.sum(end_slice > 0, axis=0)
        mid_cols = mid_cols[mid_cols > 0]
        end_cols = end_cols[end_cols > 0]
        if len(mid_cols) > 2 and len(end_cols) > 2:
            mid_h = float(np.median(mid_cols))
            end_peak = float(np.percentile(end_cols, 92))
            if mid_h > 1.5:
                ratios.append(end_peak / mid_h)
    if not ratios:
        return 0.0
    bulge = float(np.median(ratios)) - 1.0
    return float(np.clip(bulge / 0.85, 0.0, 1.0))


def _fit_line_dir(pts: np.ndarray) -> Tuple[float, float]:
    """Fit a 2D line direction via cv2.fitLine.

    OpenCV >= 5.x requires 3D vectors and returns a 6x1 array
    (direction xyz + point xyz); older versions return 4x1 with 2D input.
    Both are normalized here to the 2D (vx, vy) direction.
    """
    pts3 = np.column_stack([pts, np.zeros(len(pts), dtype=np.float32)]).astype(np.float32)
    flat = np.array(cv2.fitLine(pts3, cv2.DIST_L2, 0, 0.01, 0.01), dtype=np.float32).flatten()
    return float(flat[0]), float(flat[1])


def _estimate_tilt_and_slant(h_mask: np.ndarray, v_mask: np.ndarray) -> Tuple[float, float]:
    tilts: List[float] = []
    num, labels, stats, _ = cv2.connectedComponentsWithStats(h_mask, connectivity=8)
    for i in range(1, num):
        x, y, w, h, _ = stats[i]
        if w < 26 or w < h * 2.2:
            continue
        ys, xs = np.where(labels == i)
        if len(xs) < 20:
            continue
        pts = np.column_stack([xs, ys]).astype(np.float32)
        vx, vy = _fit_line_dir(pts)
        if abs(vx) > 1e-4:
            ang = math.degrees(math.atan2(-vy, vx))
            if abs(ang) < 15.0:
                tilts.append(ang)

    slants: List[float] = []
    num, labels, stats, _ = cv2.connectedComponentsWithStats(v_mask, connectivity=8)
    for i in range(1, num):
        x, y, w, h, _ = stats[i]
        if h < 30 or h < w * 1.8:
            continue
        ys, xs = np.where(labels == i)
        if len(xs) < 20:
            continue
        pts = np.column_stack([xs, ys]).astype(np.float32)
        vx, vy = _fit_line_dir(pts)
        if abs(vy) > 1e-4:
            ang = math.degrees(math.atan2(-vx, vy))
            if abs(ang) < 16.0:
                slants.append(ang)

    tilt_deg = float(np.clip(np.median(tilts), -4.0, 7.0)) if tilts else 0.0
    slant_deg = float(np.clip(np.median(slants), -10.0, 10.0)) if slants else 0.0
    return round(tilt_deg, 2), round(slant_deg, 2)


def _estimate_corner_roundness(cell: np.ndarray) -> float:
    contours, _ = cv2.findContours(cell, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return 0.0
    sharp_corners = 0
    total_vertices = 0
    for cnt in contours:
        peri = cv2.arcLength(cnt, True)
        if peri < 40:
            continue
        approx = cv2.approxPolyDP(cnt, 0.012 * peri, True).reshape(-1, 2)
        n = len(approx)
        if n < 4:
            continue
        for i in range(n):
            p0 = approx[(i - 1) % n]
            p1 = approx[i]
            p2 = approx[(i + 1) % n]
            v1 = p0 - p1
            v2 = p2 - p1
            n1 = float(np.linalg.norm(v1))
            n2 = float(np.linalg.norm(v2))
            if n1 < 3 or n2 < 3:
                continue
            cos_a = float(np.dot(v1, v2) / (n1 * n2))
            ang = math.degrees(math.acos(max(-1.0, min(1.0, cos_a))))
            total_vertices += 1
            if 55.0 <= ang <= 115.0:
                sharp_corners += 1
    if total_vertices == 0:
        return 0.08
    sharp_ratio = sharp_corners / total_vertices
    roundness = max(0.0, min(0.46, (0.55 - sharp_ratio) * 0.85))
    return round(roundness, 2)


def _extract_stroke_width_profile(
    dist: np.ndarray,
    mask: np.ndarray,
    axis: int = 0,
    n_bins: int = 7,
) -> Optional[List[float]]:
    """Sample normalized width profile along isolated horizontal (axis=0) or vertical (axis=1) strokes."""
    num, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    profiles: List[np.ndarray] = []
    for i in range(1, num):
        x, y, w, h, _area = stats[i]
        if axis == 0 and (w < 36 or w < h * 1.9):
            continue
        if axis == 1 and (h < 36 or h < w * 1.9):
            continue
        sub_mask = (labels[y : y + h, x : x + w] == i)
        sub_dist = dist[y : y + h, x : x + w]
        span = w if axis == 0 else h
        vals = np.zeros(n_bins, dtype=np.float64)
        valid_bins = 0
        for b in range(n_bins):
            s0 = int(round(b * span / n_bins))
            s1 = max(s0 + 1, int(round((b + 1) * span / n_bins)))
            if axis == 0:
                sl_m = sub_mask[:, s0:s1]
                sl_d = sub_dist[:, s0:s1]
            else:
                sl_m = sub_mask[s0:s1, :]
                sl_d = sub_dist[s0:s1, :]
            if np.any(sl_m):
                vals[b] = float(np.percentile(sl_d[sl_m], 85)) * 2.0
                valid_bins += 1
        if valid_bins == n_bins:
            med = float(np.median(vals))
            if med > 1.5:
                profiles.append(np.clip(vals / med, 0.72, 1.38))
    if not profiles:
        return None
    agg = np.median(np.vstack(profiles), axis=0)
    return [round(float(v), 3) for v in agg]


def _estimate_h_arch(h_mask: np.ndarray) -> float:
    """Estimate natural horizontal arch ratio (0.0=flat, 0.4=arched) from horizontal strokes."""
    num, labels, stats, _ = cv2.connectedComponentsWithStats(h_mask, connectivity=8)
    arches: List[float] = []
    for i in range(1, num):
        x, y, w, h, _ = stats[i]
        if w < 55 or w < h * 2.4:
            continue
        sub = (labels[y : y + h, x : x + w] == i)
        def _col_y(c0: int, c1: int) -> Optional[float]:
            ys, _ = np.where(sub[:, c0:c1])
            return float(np.mean(ys)) if len(ys) > 0 else None
        y_l = _col_y(0, max(2, w // 6))
        y_m = _col_y(int(w * 0.4), int(w * 0.6))
        y_r = _col_y(w - max(2, w // 6), w)
        if y_l is not None and y_m is not None and y_r is not None:
            chord_mid = 0.5 * (y_l + y_r)
            lift = max(0.0, chord_mid - y_m)
            arches.append(min(0.45, (lift / max(1.0, w)) * 12.0))
    return round(float(np.median(arches)), 2) if arches else 0.0


def _read_raw_image_bytes(image_path: Path | str | None = None, image_bytes: bytes | None = None) -> bytes:
    if image_bytes is not None:
        return image_bytes
    if image_path is not None:
        return Path(image_path).read_bytes()
    raise ValueError("Provide either image_path or image_bytes")


def _detect_layout_on_gray_roi(
    gray: np.ndarray,
    crop: Optional[Sequence[int | float]],
    layout: str = "auto",
    remove_rulers: bool = True,
    expected_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Run layout/character segmentation using LOCAL binarization inside `crop` (when provided)
    so yellowed ancient-book paper, uneven scan lighting, or dark PDF page margins never corrupt
    column-to-character segmentation."""
    img_h, img_w = gray.shape[:2]
    if crop is None:
        ink, _otsu, _dark = _binarize_ink(gray)
        return detect_layout_from_ink(
            ink,
            layout=layout,
            crop=None,
            remove_rulers=remove_rulers,
            expected_count=expected_count,
        )

    cx = max(0, min(img_w - 1, int(round(crop[0]))))
    cy = max(0, min(img_h - 1, int(round(crop[1]))))
    cx1 = max(cx + 1, min(img_w, int(round(crop[0] + max(1, crop[2])))))
    cy1 = max(cy + 1, min(img_h, int(round(crop[1] + max(1, crop[3])))))
    cw, ch = cx1 - cx, cy1 - cy
    roi_gray = gray[cy:cy1, cx:cx1]
    roi_ink, _otsu, _dark = _binarize_ink(roi_gray)
    # Run detect_layout_from_ink on the locally binarized ROI and map coordinates back to full image
    sub = detect_layout_from_ink(
        roi_ink,
        layout=layout,
        crop=[0, 0, cw, ch],
        remove_rulers=remove_rulers,
        expected_count=expected_count,
    )
    def _shift(b: Sequence[int]) -> List[int]:
        return [int(b[0]) + cx, int(b[1]) + cy, int(b[2]), int(b[3])]

    shifted_boxes = [_shift(b) for b in sub["boxes"]]
    shifted_cols = []
    for col in sub["columns"]:
        sc = dict(col)
        sc["bbox"] = _shift(col["bbox"])
        sc["boxes"] = [_shift(b) for b in col["boxes"]]
        shifted_cols.append(sc)
    shifted_diags = []
    for d in sub["diagnostics"]:
        sd = dict(d)
        sd["box"] = _shift(d["box"])
        shifted_diags.append(sd)

    return {
        "layout_detected": sub["layout_detected"],
        "image_size": [img_w, img_h],
        "crop": [cx, cy, cw, ch],
        "columns": shifted_cols,
        "boxes": shifted_boxes,
        "diagnostics": shifted_diags,
        "warning_count": sub["warning_count"],
    }


def detect_image_layout(
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    layout: str = "auto",
    crop: Optional[List[int]] = None,
    remove_rulers: bool = True,
    expected_count: Optional[int] = None,
    overlay_out: Path | str | None = None,
) -> Dict[str, Any]:
    """Detect columns/rows and character bounding boxes with completeness diagnostics."""
    raw = _read_raw_image_bytes(image_path=image_path, image_bytes=image_bytes)
    gray = _load_image_gray(image_bytes=raw)
    info = _detect_layout_on_gray_roi(
        gray,
        crop=crop,
        layout=layout,
        remove_rulers=remove_rulers,
        expected_count=expected_count,
    )
    if overlay_out is not None:
        render_detection_overlay(
            raw,
            boxes=info["boxes"],
            columns=info["columns"],
            out_path=overlay_out,
        )
        info["overlay_path"] = str(Path(overlay_out).resolve())
    return info


def snap_crop_box(
    box: List[int] | Tuple[int, int, int, int],
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    auto_expand: bool = True,
    remove_rulers: bool = True,
) -> Dict[str, Any]:
    """Snap a user-drawn rough bounding box to complete ink strokes and check completeness."""
    gray = _load_image_gray(image_path=image_path, image_bytes=image_bytes)
    ink, _otsu_val, _dark = _binarize_ink(gray)
    work_ink = suppress_page_rulers(ink) if remove_rulers else ink
    snapped = expand_box_to_complete_ink(work_ink, box) if auto_expand else tuple(int(round(v)) for v in box)
    diag = check_box_completeness(work_ink, snapped)
    return {
        "box": list(snapped),
        "diagnostics": diag,
    }


def extract_style_template_from_image(
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    expected_chars: Optional[int] = None,
    crop: Optional[List[int]] = None,
    boxes: Optional[List[List[int]]] = None,
    layout: str = "auto",
    remove_rulers: bool = True,
    auto_expand: bool = True,
) -> Dict[str, Any]:
    """Vectorize character regions from an image (or selected boxes/crop) and extract BOTH a v1.x
    orthogonal FontStyle master AND a per-stroke-type `style_template` (width profiles + DNA)."""
    gray = _load_image_gray(image_path=image_path, image_bytes=image_bytes)
    img_h, img_w = gray.shape[:2]
    ink, otsu_val, dark_on_light = _binarize_ink(gray)
    work_ink = suppress_page_rulers(ink) if remove_rulers else ink

    resolved_boxes: List[Tuple[int, int, int, int]] = []
    if boxes:
        for b in boxes:
            bx = expand_box_to_complete_ink(work_ink, b) if auto_expand else tuple(int(round(v)) for v in b)
            bw, bh = bx[2], bx[3]
            # If user boxed a multi-char column/row, auto-split into individual chars for accurate measurement
            if bw > bh * 1.65 or bh > bw * 1.65:
                sub_info = _detect_layout_on_gray_roi(gray, crop=bx, layout=layout, remove_rulers=remove_rulers)
                resolved_boxes.extend([tuple(int(v) for v in sb) for sb in sub_info["boxes"]])
            else:
                resolved_boxes.append(bx)
    elif crop is not None:
        info = detect_layout_from_ink(
            work_ink,
            layout=layout,
            crop=crop,
            remove_rulers=False,
            expected_count=expected_chars,
        )
        resolved_boxes = [tuple(int(v) for v in sb) for sb in info["boxes"]]
    else:
        info = detect_layout_from_ink(
            work_ink,
            layout=layout,
            crop=None,
            remove_rulers=False,
            expected_count=expected_chars,
        )
        resolved_boxes = [tuple(int(v) for v in sb) for sb in info["boxes"]]

    if not resolved_boxes:
        resolved_boxes = segment_character_boxes(work_ink, expected_count=expected_chars)

    boxes_sorted = sorted(resolved_boxes, key=lambda b: b[2] * b[3], reverse=True)[:12]
    size = 384
    upm_scale = 1000.0 / (size * 0.84)

    h_weights: List[float] = []
    v_weights: List[float] = []
    serif_scores: List[float] = []
    tilts: List[float] = []
    slants: List[float] = []
    roundnesses: List[float] = []
    cogs: List[float] = []
    ink_densities: List[float] = []
    aspect_ratios: List[float] = []
    center_tightnesses: List[float] = []
    h_arches: List[float] = []
    heng_profiles: List[List[float]] = []
    shu_profiles: List[List[float]] = []
    vector_corner_ratios: List[float] = []

    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (47, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 47))

    for box in boxes_sorted:
        bx, by, bw, bh = box
        if bw > 8 and bh > 8:
            aspect_ratios.append(float(np.clip(bh / bw, 0.86, 1.15)))

        field = _normalize_continuous_field(
            gray, box, otsu_val=otsu_val, dark_on_light=dark_on_light, size=size, pad_ratio=0.08
        )
        cell = ((field >= 0.5).astype(np.uint8)) * 255
        dist = cv2.distanceTransform(cell, cv2.DIST_L2, 5)
        h_raw = cv2.morphologyEx(cell, cv2.MORPH_OPEN, h_kernel)
        v_raw = cv2.morphologyEx(cell, cv2.MORPH_OPEN, v_kernel)
        h_only = cv2.bitwise_and(h_raw, cv2.bitwise_not(v_raw))
        v_only = cv2.bitwise_and(v_raw, cv2.bitwise_not(h_raw))

        h_src = h_only if np.any(h_only > 0) else h_raw
        v_src = v_only if np.any(v_only > 0) else v_raw
        hw_px = _measure_ridge_width(dist, h_src)
        vw_px = _measure_ridge_width(dist, v_src)
        if hw_px > 1.2:
            h_weights.append(hw_px * upm_scale)
        if vw_px > 1.2:
            v_weights.append(vw_px * upm_scale)

        serif_scores.append(_estimate_horizontal_serif(cell, h_src, hw_px))
        t_deg, s_deg = _estimate_tilt_and_slant(h_only, v_only)
        tilts.append(t_deg)
        slants.append(s_deg)
        roundnesses.append(_estimate_corner_roundness(cell))
        h_arches.append(_estimate_h_arch(h_src))

        hp = _extract_stroke_width_profile(dist, h_src, axis=0, n_bins=7)
        if hp is not None:
            heng_profiles.append(hp)
        vp = _extract_stroke_width_profile(dist, v_src, axis=1, n_bins=7)
        if vp is not None:
            shu_profiles.append(vp)

        # Sub-pixel vectorized contour corner density
        sub_loops = _extract_subpixel_contours(field, level=0.5)
        total_len = 0.0
        total_corners = 0
        for pts_px, _is_hole in sub_loops:
            if len(pts_px) < 16:
                continue
            uni = _resample_closed_polyline(pts_px, step=4.0)
            c_idx = _detect_corners(uni, k=4, angle_deg=38.0)
            total_corners += len(c_idx)
            total_len += len(uni) * 4.0
        if total_len > 60.0:
            vector_corner_ratios.append(total_corners / (total_len / 100.0))

        ys, _xs = np.where(cell > 0)
        if len(ys) > 0:
            cog = (0.5 - float(np.mean(ys)) / size) * 0.65
            cogs.append(float(np.clip(cog, -0.05, 0.05)))
            q1, q3 = int(size * 0.25), int(size * 0.75)
            inner_d = float(np.mean(cell[q1:q3, q1:q3] > 0))
            full_d = float(np.mean(cell > 0))
            if full_d > 0.02:
                ct = float(np.clip((inner_d / full_d - 1.15) * 0.25, -0.15, 0.22))
                center_tightnesses.append(ct)
        ink_densities.append(float(np.mean(cell > 0)))

    h_w = float(np.clip(np.median(h_weights) if h_weights else 56.0, 22.0, 130.0))
    v_w = float(np.clip(np.median(v_weights) if v_weights else 88.0, 32.0, 145.0))
    contrast_ratio = v_w / max(h_w, 1.0)
    serif_score = float(np.median(serif_scores)) if serif_scores else 0.0
    tilt_deg = float(np.median(tilts)) if tilts else 0.0
    slant_deg = float(np.median(slants)) if slants else 0.0
    corner_radius = float(np.median(roundnesses)) if roundnesses else 0.06
    cog = float(np.median(cogs)) if cogs else 0.01
    density = float(np.mean(ink_densities)) if ink_densities else 0.22
    aspect_ratio = float(np.median(aspect_ratios)) if aspect_ratios else 1.02
    center_tightness = float(np.median(center_tightnesses)) if center_tightnesses else 0.04
    h_arch = float(np.median(h_arches)) if h_arches else 0.0
    corner_density = float(np.median(vector_corner_ratios)) if vector_corner_ratios else 1.2

    width_profiles: Dict[str, List[float]] = {}
    waist_thinning = 0.0
    if heng_profiles:
        agg_h = np.median(np.vstack(heng_profiles), axis=0)
        width_profiles["heng"] = [round(float(v), 3) for v in agg_h]
        ends_avg = 0.5 * (float(agg_h[0]) + float(agg_h[-1]))
        mid_val = float(agg_h[len(agg_h) // 2])
        waist_thinning = float(np.clip((ends_avg - mid_val) * 0.85, 0.0, 0.26))
    if shu_profiles:
        agg_v = np.median(np.vstack(shu_profiles), axis=0)
        width_profiles["shu"] = [round(float(v), 3) for v in agg_v]

    if contrast_ratio >= 1.48 or serif_score >= 0.34:
        if v_w >= 100.0 or serif_score >= 0.62:
            preset = "diaoban"
            terminal_family = "diaoban_knife"
            corner_family = "diaoban_cut"
            hook_style = "diaoban_blade"
            shoulder_outset = 0.44
        else:
            preset = "songti"
            terminal_family = "songti_tri"
            corner_family = "songti_shoulder"
            hook_style = "classic_sharp"
            shoulder_outset = 0.36
        serif_size = float(np.clip(38.0 + serif_score * 48.0 + (contrast_ratio - 1.3) * 18.0, 32.0, 86.0))
        stroke_press = float(np.clip(0.32 + serif_score * 0.35, 0.25, 0.62))
        contrast_taper = 0.72
        corner_radius = min(corner_radius, 0.08)
        xuanzhen_enabled = True
        v_bow = 0.08 if preset == "songti" else 0.14
    elif abs(tilt_deg) >= 2.4 and v_w < 78.0:
        preset = "fangsong"
        terminal_family = "fangsong_bevel"
        corner_family = "songti_shoulder"
        hook_style = "classic_sharp"
        serif_size = 34.0
        stroke_press = 0.34
        contrast_taper = 0.70
        shoulder_outset = 0.26
        xuanzhen_enabled = True
        v_bow = 0.12
    elif (abs(tilt_deg) >= 2.6 and corner_radius >= 0.15) or waist_thinning >= 0.14:
        preset = "kaishu"
        terminal_family = "kaishu_brush"
        corner_family = "kaishu_turn"
        hook_style = "classic_sharp"
        serif_size = 32.0
        stroke_press = 0.56
        contrast_taper = 0.76
        shoulder_outset = 0.30
        xuanzhen_enabled = True
        v_bow = 0.22
    elif corner_radius >= 0.24 or corner_density < 0.75:
        preset = "yuanti"
        terminal_family = "yuanti_cap"
        corner_family = "yuanti_round"
        hook_style = "yuanti_soft"
        serif_size = 0.0
        stroke_press = 0.0
        contrast_taper = 0.18
        shoulder_outset = 0.0
        xuanzhen_enabled = False
        h_arch = 0.0
        v_bow = 0.0
        waist_thinning = 0.0
        corner_radius = max(0.42, corner_radius)
    else:
        preset = "heiti"
        terminal_family = "heiti_flat"
        corner_family = "heiti_sharp"
        hook_style = "heiti_stub"
        serif_size = 0.0
        stroke_press = 0.0
        contrast_taper = 0.22
        shoulder_outset = 0.0
        xuanzhen_enabled = False
        h_arch = 0.0
        v_bow = 0.0
        waist_thinning = 0.0
        corner_radius = min(corner_radius, 0.04)

    face_ratio = float(np.clip(0.82 + density * 0.35, 0.78, 0.94))

    style = FontStyle(
        preset=preset,
        h_weight=round(h_w, 1),
        v_weight=round(v_w, 1),
        serif_size=round(serif_size, 1),
        corner_radius=round(corner_radius, 2),
        tilt_deg=round(tilt_deg, 1),
        slant_deg=round(slant_deg, 1),
        face_ratio=round(face_ratio, 2),
        center_of_gravity=round(cog, 3),
        contrast_taper=round(contrast_taper, 2),
        stroke_press=round(stroke_press, 2),
        tracking=0.0,
        terminal_family=terminal_family,
        corner_family=corner_family,
        hook_style=hook_style,
        h_arch=round(h_arch, 2),
        v_bow=round(v_bow, 2),
        waist_thinning=round(waist_thinning, 2),
        xuanzhen_enabled=xuanzhen_enabled,
        center_tightness=round(center_tightness, 2),
        aspect_ratio=round(aspect_ratio, 2),
        shoulder_outset=round(shoulder_outset, 2),
    )

    style_template: Dict[str, Any] = {
        "version": "1.1",
        "source": "vectorized_image_analysis",
        "detected_preset": preset,
        "width_profiles": width_profiles,
        "dna": {
            "terminal_family": terminal_family,
            "corner_family": corner_family,
            "hook_style": hook_style,
            "hv_contrast_ratio": round(contrast_ratio, 2),
            "vector_corner_density": round(corner_density, 2),
        },
    }

    return {
        "detected_preset": preset,
        "segmented_char_count": len(resolved_boxes),
        "image_size": [int(img_w), int(img_h)],
        "boxes": [[int(x), int(y), int(w), int(h)] for x, y, w, h in resolved_boxes],
        "measurements": {
            "h_weight_upm": round(h_w, 1),
            "v_weight_upm": round(v_w, 1),
            "hv_contrast_ratio": round(contrast_ratio, 2),
            "serif_bulge_score": round(serif_score, 2),
            "corner_roundness": round(corner_radius, 2),
            "vector_corner_density": round(corner_density, 2),
            "horizontal_tilt_deg": round(tilt_deg, 1),
            "vertical_slant_deg": round(slant_deg, 1),
            "h_arch": round(h_arch, 2),
            "waist_thinning": round(waist_thinning, 2),
            "aspect_ratio": round(aspect_ratio, 2),
            "center_tightness": round(center_tightness, 2),
            "ink_density": round(density, 3),
        },
        "style": style.to_dict(),
        "style_template": style_template,
    }


def extract_master_from_image(
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    expected_chars: Optional[int] = None,
    crop: Optional[List[int]] = None,
    boxes: Optional[List[List[int]]] = None,
    layout: str = "auto",
    remove_rulers: bool = True,
    auto_expand: bool = True,
) -> Dict[str, Any]:
    """Analyze a Chinese text image (or selected boxes/crop) and extract a complete parametric FontStyle master."""
    return extract_style_template_from_image(
        image_path=image_path,
        image_bytes=image_bytes,
        expected_chars=expected_chars,
        crop=crop,
        boxes=boxes,
        layout=layout,
        remove_rulers=remove_rulers,
        auto_expand=auto_expand,
    )


def _trace_single_box(
    ch: str,
    box: Tuple[int, int, int, int],
    gray: np.ndarray,
    otsu_val: float,
    dark_on_light: bool,
    simplify: float,
    smooth: float,
    corner_angle_deg: float,
) -> GlyphRecord:
    field_size = 768
    scale_to_upm = 1000.0 / field_size
    max_err = max(0.6, float(simplify))

    field = _normalize_continuous_field(
        gray, box, otsu_val=otsu_val, dark_on_light=dark_on_light, size=field_size, pad_ratio=0.07
    )
    sub_loops = _extract_subpixel_contours(field, level=0.5)
    svg_paths: List[str] = []

    # Defensive filter: drop any spurious full-frame background rectangle contour
    if len(sub_loops) > 1:
        inner_span = field_size * (1.0 - 2.0 * 0.07)
        filtered_loops = []
        for pts_px, is_hole in sub_loops:
            if not is_hole:
                bw_c = float(pts_px[:, 0].max() - pts_px[:, 0].min())
                bh_c = float(pts_px[:, 1].max() - pts_px[:, 1].min())
                xp_c, yp_c = pts_px[:, 0], pts_px[:, 1]
                poly_area = abs(0.5 * float(np.sum(xp_c * np.roll(yp_c, -1) - np.roll(xp_c, -1) * yp_c)))
                box_area = max(1.0, bw_c * bh_c)
                if bw_c >= inner_span * 0.94 and bh_c >= inner_span * 0.94 and (poly_area / box_area) >= 0.86:
                    continue
            filtered_loops.append((pts_px, is_hole))
        if filtered_loops:
            sub_loops = filtered_loops

    for pts_px, is_hole in sub_loops:
        pts_upm = pts_px * scale_to_upm
        x_p, y_p = pts_upm[:, 0], pts_upm[:, 1]
        signed = 0.5 * float(np.sum(x_p * np.roll(y_p, -1) - np.roll(x_p, -1) * y_p))
        if (not is_hole and signed < 0) or (is_hole and signed > 0):
            pts_upm = pts_upm[::-1]
        d = _contour_to_fitted_svg_path(pts_upm, max_error=max_err, corner_angle_deg=corner_angle_deg, smooth=smooth)
        if d:
            svg_paths.append(d)

    if not svg_paths:
        raise ValueError(f"Failed to trace vector contours for character '{ch}'")

    return GlyphRecord(
        char=ch,
        codepoint=ord(ch),
        advance_width=1000,
        mode="svg",
        svg_paths=svg_paths,
        svg_viewbox=[0.0, 0.0, 1000.0, 1000.0],
        tags=["traced-subpixel-cubic"],
    )


def trace_glyphs_from_image_detailed(
    chars: Optional[str] = None,
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    simplify: float = 1.6,
    smooth: float = 0.22,
    corner_angle_deg: float = 40.0,
    layout: str = "auto",
    crop: Optional[List[int]] = None,
    boxes: Optional[List[List[int]]] = None,
    items: Optional[List[Dict[str, Any]]] = None,
    columns: Optional[List[int]] = None,
    remove_rulers: bool = True,
    auto_expand: bool = True,
    verify_out: Path | str | None = None,
) -> Dict[str, Any]:
    """Column-first, completeness-verified multi-character vectorization from image/PDF/webpage crop(s).

    Supports four deterministic selection workflows:
    1. `items`: explicit list of `{"box": [x,y,w,h], "chars": "永"}` or `{"box": [...], "chars": "永明汉字"}`.
    2. `boxes` + `chars`: list of user/agent bounding boxes mapped synchronously to `chars`.
    3. `columns` + `chars`: 1-based column indices (column-first priority) mapped synchronously to `chars`.
    4. `crop` (optional) + `chars`: auto column/row segmentation inside `crop` (or full image).
    """
    raw = _read_raw_image_bytes(image_path=image_path, image_bytes=image_bytes)
    gray = _load_image_gray(image_bytes=raw)
    ink, otsu_val, dark_on_light = _binarize_ink(gray)
    work_ink = suppress_page_rulers(ink) if remove_rulers else ink

    pairs: List[Tuple[str, Tuple[int, int, int, int]]] = []
    layout_detected = layout

    if items:
        for it in items:
            it_chars = [c for c in str(it.get("chars", "")) if not c.isspace()]
            it_box = it.get("box")
            if not it_chars or not it_box or len(it_box) != 4:
                continue
            if len(it_chars) == 1:
                snapped = expand_box_to_complete_ink(work_ink, it_box) if auto_expand else tuple(int(round(v)) for v in it_box)
                pairs.append((it_chars[0], snapped))
            else:
                sub_info = _detect_layout_on_gray_roi(
                    gray,
                    crop=it_box,
                    layout=layout,
                    remove_rulers=remove_rulers,
                    expected_count=len(it_chars),
                )
                layout_detected = sub_info["layout_detected"]
                sub_boxes = [tuple(int(v) for v in sb) for sb in sub_info["boxes"]]
                if len(sub_boxes) != len(it_chars):
                    raise ValueError(
                        f"Box {it_box} segmented into {len(sub_boxes)} char(s), expected {len(it_chars)} for '{''.join(it_chars)}'."
                    )
                for ch, sb in zip(it_chars, sub_boxes):
                    final_b = expand_box_to_complete_ink(work_ink, sb) if auto_expand else sb
                    pairs.append((ch, final_b))
    else:
        clean_chars = [c for c in (chars or "") if not c.isspace()]
        if not clean_chars:
            raise ValueError("Provide at least one non-space character in `chars` or `items`")

        if boxes:
            if len(boxes) == len(clean_chars):
                for ch, b in zip(clean_chars, boxes):
                    final_b = expand_box_to_complete_ink(work_ink, b) if auto_expand else tuple(int(round(v)) for v in b)
                    pairs.append((ch, final_b))
            elif len(boxes) == 1 and len(clean_chars) > 1:
                info = _detect_layout_on_gray_roi(
                    gray,
                    crop=boxes[0],
                    layout=layout,
                    remove_rulers=remove_rulers,
                    expected_count=len(clean_chars),
                )
                layout_detected = info["layout_detected"]
                seg_boxes = [tuple(int(v) for v in sb) for sb in info["boxes"]]
                if len(seg_boxes) != len(clean_chars):
                    raise ValueError(
                        f"Segmented {len(seg_boxes)} character region(s), expected {len(clean_chars)} for '{''.join(clean_chars)}'."
                    )
                for ch, sb in zip(clean_chars, seg_boxes):
                    final_b = expand_box_to_complete_ink(work_ink, sb) if auto_expand else sb
                    pairs.append((ch, final_b))
            else:
                # Multiple boxes that may themselves contain multiple characters (e.g. multiple columns)
                collected: List[Tuple[int, int, int, int]] = []
                for b in boxes:
                    sub_info = _detect_layout_on_gray_roi(gray, crop=b, layout=layout, remove_rulers=remove_rulers)
                    layout_detected = sub_info["layout_detected"]
                    collected.extend([tuple(int(v) for v in sb) for sb in sub_info["boxes"]])
                if len(collected) != len(clean_chars):
                    raise ValueError(
                        f"Provided {len(boxes)} box(es) which segmented into {len(collected)} char(s), "
                        f"expected {len(clean_chars)} for '{''.join(clean_chars)}'."
                    )
                for ch, sb in zip(clean_chars, collected):
                    final_b = expand_box_to_complete_ink(work_ink, sb) if auto_expand else sb
                    pairs.append((ch, final_b))
        elif columns:
            eff_layout = "vertical_rtl" if (layout or "auto").lower() == "auto" else layout
            info = detect_layout_from_ink(work_ink, layout=eff_layout, crop=crop, remove_rulers=False)
            layout_detected = info["layout_detected"]
            col_map = {int(c["col_index"]): c for c in info["columns"]}
            selected_boxes: List[Tuple[int, int, int, int]] = []
            for ci in columns:
                if int(ci) not in col_map:
                    raise ValueError(f"Column {ci} not found (available columns: {sorted(col_map.keys())})")
                cinfo = col_map[int(ci)]
                if len(columns) == 1 and len(cinfo["boxes"]) != len(clean_chars):
                    # Re-segment this single column with exact expected_count
                    re_info = detect_layout_from_ink(
                        work_ink,
                        layout=eff_layout,
                        crop=cinfo["bbox"],
                        remove_rulers=False,
                        expected_count=len(clean_chars),
                    )
                    selected_boxes.extend([tuple(int(v) for v in sb) for sb in re_info["boxes"]])
                else:
                    selected_boxes.extend([tuple(int(v) for v in sb) for sb in cinfo["boxes"]])
            if len(selected_boxes) != len(clean_chars):
                raise ValueError(
                    f"Selected column(s) {columns} contain {len(selected_boxes)} detected char(s), "
                    f"expected {len(clean_chars)} for '{''.join(clean_chars)}'. "
                    f"Run `pdf detect --overlay-out` first to inspect exact column counts."
                )
            for ch, sb in zip(clean_chars, selected_boxes):
                final_b = expand_box_to_complete_ink(work_ink, sb) if auto_expand else sb
                pairs.append((ch, final_b))
        else:
            info = _detect_layout_on_gray_roi(
                gray,
                crop=crop,
                layout=layout,
                remove_rulers=remove_rulers,
                expected_count=len(clean_chars),
            )
            layout_detected = info["layout_detected"]
            seg_boxes = [tuple(int(v) for v in sb) for sb in info["boxes"]]
            if len(seg_boxes) != len(clean_chars):
                raise ValueError(
                    f"Segmented {len(seg_boxes)} character region(s), expected {len(clean_chars)} for '{''.join(clean_chars)}'."
                )
            for ch, sb in zip(clean_chars, seg_boxes):
                final_b = expand_box_to_complete_ink(work_ink, sb) if auto_expand else sb
                pairs.append((ch, final_b))

    if not pairs:
        raise ValueError("No valid (char, box) pairs resolved for vectorization")

    records: List[GlyphRecord] = []
    resolved_chars: List[str] = []
    resolved_boxes: List[List[int]] = []
    diagnostics: List[Dict[str, Any]] = []

    for ch, box in pairs:
        diag = check_box_completeness(work_ink, box)
        diag["char"] = ch
        rec = _trace_single_box(
            ch=ch,
            box=box,
            gray=gray,
            otsu_val=otsu_val,
            dark_on_light=dark_on_light,
            simplify=simplify,
            smooth=smooth,
            corner_angle_deg=corner_angle_deg,
        )
        records.append(rec)
        resolved_chars.append(ch)
        resolved_boxes.append([int(v) for v in box])
        diagnostics.append(diag)

    verify_path: Optional[str] = None
    if verify_out is not None:
        render_verification_sheet(
            raw,
            boxes=resolved_boxes,
            chars=resolved_chars,
            diagnostics=diagnostics,
            out_path=verify_out,
        )
        verify_path = str(Path(verify_out).resolve())

    warning_count = sum(1 for d in diagnostics if not d["ok"])
    return {
        "records": records,
        "layout_detected": layout_detected,
        "boxes": resolved_boxes,
        "diagnostics": diagnostics,
        "completeness": {
            "all_ok": warning_count == 0,
            "warning_count": warning_count,
            "warnings": [
                {"char": d["char"], "box": d["box"], "warnings": d["warnings"]}
                for d in diagnostics
                if not d["ok"]
            ],
        },
        "verify_path": verify_path,
    }


def trace_glyphs_from_image(
    chars: str,
    image_path: Path | str | None = None,
    image_bytes: bytes | None = None,
    simplify: float = 1.6,
    smooth: float = 0.22,
    corner_angle_deg: float = 40.0,
    layout: str = "auto",
    crop: Optional[List[int]] = None,
    boxes: Optional[List[List[int]]] = None,
    remove_rulers: bool = True,
    auto_expand: bool = True,
) -> List[GlyphRecord]:
    """Segment Chinese character(s) from an image and vectorize via sub-pixel Marching Squares + Schneider Cubic Bézier fitting."""
    res = trace_glyphs_from_image_detailed(
        chars=chars,
        image_path=image_path,
        image_bytes=image_bytes,
        simplify=simplify,
        smooth=smooth,
        corner_angle_deg=corner_angle_deg,
        layout=layout,
        crop=crop,
        boxes=boxes,
        remove_rulers=remove_rulers,
        auto_expand=auto_expand,
    )
    return res["records"]
