"""Column-first 2D layout detection, radical-preserving segmentation, completeness checks,
and visual verification sheet rendering for HanFont Studio v1.1.

Solves the core reliability issues when extracting Chinese characters from PDFs, webpages,
and multi-column scans:
1. Suppresses thin page rulers / ancient-book column borders (界栏/版框) before segmentation.
2. Defaults to column-first (vertical_rtl / vertical_ltr) grouping with square-envelope
   radical protection so left-right (明/汉/林) and top-bottom (字/思/早) radicals stay intact.
3. Automatically expands rough crop boxes whose edges touch ink so strokes are never clipped.
4. Produces structured completeness diagnostics and annotated verification PNGs.
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


Box = Tuple[int, int, int, int]


def suppress_page_rulers(ink_mask: np.ndarray) -> np.ndarray:
    """Remove long, thin horizontal/vertical page rulers (版框/界栏/表格线) from a binary ink mask.

    Skips small single-character crops (<240px on either side) so normal strokes are never altered.
    """
    h, w = ink_mask.shape[:2]
    if min(h, w) < 240:
        return ink_mask

    cleaned = ink_mask.copy()

    # Detect tall thin vertical lines (column dividers / outer frames)
    v_len = max(60, int(h * 0.38))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
    v_lines = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, v_kernel)
    num_v, labels_v, stats_v, _ = cv2.connectedComponentsWithStats(v_lines, connectivity=8)
    max_v_thick = max(10, int(w * 0.016))
    for i in range(1, num_v):
        lw = int(stats_v[i, cv2.CC_STAT_WIDTH])
        lh = int(stats_v[i, cv2.CC_STAT_HEIGHT])
        if lw <= max_v_thick and lh >= v_len:
            # Dilate slightly horizontally by 1px to remove anti-aliased edge residue
            line_mask = (labels_v == i).astype(np.uint8) * 255
            line_mask = cv2.dilate(line_mask, np.ones((5, 5), dtype=np.uint8), iterations=1)
            cleaned[line_mask > 0] = 0

    # Detect wide thin horizontal lines (top/bottom frames / underlines / table rules)
    h_len = max(60, int(w * 0.38))
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    h_lines = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, h_kernel)
    num_h, labels_h, stats_h, _ = cv2.connectedComponentsWithStats(h_lines, connectivity=8)
    max_h_thick = max(10, int(h * 0.016))
    for i in range(1, num_h):
        lw = int(stats_h[i, cv2.CC_STAT_WIDTH])
        lh = int(stats_h[i, cv2.CC_STAT_HEIGHT])
        if lh <= max_h_thick and lw >= h_len:
            line_mask = (labels_h == i).astype(np.uint8) * 255
            line_mask = cv2.dilate(line_mask, np.ones((5, 5), dtype=np.uint8), iterations=1)
            cleaned[line_mask > 0] = 0

    # Remove tiny isolated corner residue left after subtracting intersecting frame lines
    num_c, labels_c, stats_c, _ = cv2.connectedComponentsWithStats(cleaned, connectivity=8)
    for i in range(1, num_c):
        if stats_c[i, cv2.CC_STAT_AREA] < 24 and max(stats_c[i, cv2.CC_STAT_WIDTH], stats_c[i, cv2.CC_STAT_HEIGHT]) < 10:
            cleaned[labels_c == i] = 0

    return cleaned


def _clamp_box(box: Sequence[int | float], img_w: int, img_h: int) -> Box:
    x = int(round(box[0]))
    y = int(round(box[1]))
    w = int(round(box[2]))
    h = int(round(box[3]))
    x0 = max(0, min(img_w - 1, x))
    y0 = max(0, min(img_h - 1, y))
    x1 = max(x0 + 1, min(img_w, x + max(1, w)))
    y1 = max(y0 + 1, min(img_h, y + max(1, h)))
    return (x0, y0, x1 - x0, y1 - y0)


def expand_box_to_complete_ink(
    ink_mask: np.ndarray,
    box: Sequence[int | float],
    max_expand_ratio: float = 0.24,
    pad_ratio: float = 0.04,
) -> Box:
    """Snap a rough bounding box to complete ink strokes without slicing border-touching strokes.

    1. Finds connected components in `ink_mask` that intersect the interior of `box`.
    2. Expands `box` to include any border-crossing component whose full bbox stays within
       `max_expand_ratio * max(w, h)` of the original box (protecting against swallowing
       adjacent columns or giant page borders).
    3. Trims empty margin to tight ink bounds and adds a small safety pad (`pad_ratio`).
    """
    img_h, img_w = ink_mask.shape[:2]
    x, y, w, h = _clamp_box(box, img_w, img_h)
    sub = ink_mask[y : y + h, x : x + w]
    if not np.any(sub > 0):
        return (x, y, w, h)

    max_exp = max(12, int(round(max(w, h) * max_expand_ratio)))
    sx0 = max(0, x - max_exp)
    sy0 = max(0, y - max_exp)
    sx1 = min(img_w, x + w + max_exp)
    sy1 = min(img_h, y + h + max_exp)

    window = ink_mask[sy0:sy1, sx0:sx1]
    num, labels, stats, _ = cv2.connectedComponentsWithStats(window, connectivity=8)

    # Local coordinates of original box inside window
    lx0, ly0 = x - sx0, y - sy0
    lx1, ly1 = lx0 + w, ly0 + h
    interior_labels = set(np.unique(labels[ly0:ly1, lx0:lx1]).tolist())
    interior_labels.discard(0)

    nx0, ny0, nx1, ny1 = lx1, ly1, lx0, ly0
    matched_any = False
    for lbl in interior_labels:
        cx = int(stats[lbl, cv2.CC_STAT_LEFT])
        cy = int(stats[lbl, cv2.CC_STAT_TOP])
        cw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        ch = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        cx1, cy1 = cx + cw, cy + ch
        # Only expand to full component if it doesn't explode beyond the search window
        if (
            cx >= lx0 - max_exp
            and cy >= ly0 - max_exp
            and cx1 <= lx1 + max_exp
            and cy1 <= ly1 + max_exp
        ):
            nx0 = min(nx0, cx)
            ny0 = min(ny0, cy)
            nx1 = max(nx1, cx1)
            ny1 = max(ny1, cy1)
            matched_any = True

    if not matched_any:
        ys, xs = np.where(sub > 0)
        fx0, fy0 = x + int(xs.min()), y + int(ys.min())
        fx1, fy1 = x + int(xs.max()) + 1, y + int(ys.max()) + 1
    else:
        fx0, fy0 = sx0 + nx0, sy0 + ny0
        fx1, fy1 = sx0 + nx1, sy0 + ny1

    bw, bh = max(1, fx1 - fx0), max(1, fy1 - fy0)
    pad = max(2, int(round(max(bw, bh) * pad_ratio))) if pad_ratio > 0 else 0
    fx0 = max(0, fx0 - pad)
    fy0 = max(0, fy0 - pad)
    fx1 = min(img_w, fx1 + pad)
    fy1 = min(img_h, fy1 + pad)
    return (fx0, fy0, fx1 - fx0, fy1 - fy0)


def check_box_completeness(ink_mask: np.ndarray, box: Sequence[int | float]) -> Dict[str, Any]:
    """Check whether a character box is complete (no clipped border strokes, valid aspect ratio)."""
    img_h, img_w = ink_mask.shape[:2]
    x, y, w, h = _clamp_box(box, img_w, img_h)
    sub = ink_mask[y : y + h, x : x + w]

    clipped_edges: List[str] = []
    if x > 0 and np.any((sub[:, 0] > 0) & (ink_mask[y : y + h, x - 1] > 0)):
        clipped_edges.append("left")
    if x + w < img_w and np.any((sub[:, -1] > 0) & (ink_mask[y : y + h, x + w] > 0)):
        clipped_edges.append("right")
    if y > 0 and np.any((sub[0, :] > 0) & (ink_mask[y - 1, x : x + w] > 0)):
        clipped_edges.append("top")
    if y + h < img_h and np.any((sub[-1, :] > 0) & (ink_mask[y + h, x : x + w] > 0)):
        clipped_edges.append("bottom")

    aspect_ratio = h / max(w, 1)
    ink_ratio = float(np.mean(sub > 0)) if sub.size > 0 else 0.0

    warnings: List[str] = []
    if clipped_edges:
        warnings.append(f"笔画触边疑似截断 ({','.join(clipped_edges)})")
    if aspect_ratio < 0.45 or aspect_ratio > 2.15:
        warnings.append(f"字框纵横比异常 ({aspect_ratio:.2f})，疑似偏旁拆分或双字粘连")
    if ink_ratio < 0.015:
        warnings.append(f"墨迹占比过低 ({ink_ratio:.3f})，疑似空白或噪点")

    return {
        "ok": len(warnings) == 0,
        "box": [x, y, w, h],
        "clipped_edges": clipped_edges,
        "aspect_ratio": round(float(aspect_ratio), 2),
        "ink_ratio": round(float(ink_ratio), 3),
        "warnings": warnings,
    }


def _find_1d_runs(proj: np.ndarray, min_val: float = 0.0) -> List[Tuple[int, int]]:
    active = proj > min_val
    if not np.any(active):
        return []
    runs: List[Tuple[int, int]] = []
    in_seg = False
    start = 0
    for i, val in enumerate(active):
        if val and not in_seg:
            start = i
            in_seg = True
        elif not val and in_seg:
            runs.append((start, i))
            in_seg = False
    if in_seg:
        runs.append((start, len(active)))
    return runs


def _trim_interval_to_ink(proj: np.ndarray, a: int, b: int, noise_floor: float = 0.0) -> Tuple[int, int]:
    sub = proj[a:b]
    nz = np.where(sub > noise_floor)[0]
    if len(nz) == 0:
        nz = np.where(sub > 0)[0]
    if len(nz) == 0:
        return (a, b)
    return (a + int(nz[0]), a + int(nz[-1]) + 1)


def _segment_1d_dp(
    proj: np.ndarray,
    start: int,
    end: int,
    count: int,
    cell_size: float,
) -> List[Tuple[int, int]]:
    """Globally optimal Dynamic Programming segmentation of `proj[start:end]` into `count` characters.

    Strongly prefers zero-ink whitespace valleys centered between characters while softly
    regularizing segment lengths near `pitch = (end - start) / count` so internal gaps inside
    top-bottom or left-right radicals (字/思/古/明/汉) are never mistaken for character boundaries.
    """
    span = end - start
    if count <= 1 or span < count * 6:
        return [(start, end)]

    sub = proj[start:end].astype(np.float64)
    norm = max(1.0, float(cell_size), float(np.percentile(sub, 90)))
    # Build per-position cut cost on local coordinates [0..span]
    # Zero-ink positions get 0 cost (plus tiny bonus for being near center of a gap);
    # cutting through ink gets a strong penalty so strokes are never sliced when a gap exists.
    cut_cost = np.zeros(span + 1, dtype=np.float64)
    # Identify zero/near-zero runs to reward gap centers
    low_thresh = max(0.0, norm * 0.02)
    is_low = sub <= low_thresh
    gap_bonus = np.zeros(span + 1, dtype=np.float64)
    i = 0
    while i < span:
        if is_low[i]:
            j = i
            while j < span and is_low[j]:
                j += 1
            mid = 0.5 * (i + j)
            half = max(1.0, 0.5 * (j - i))
            for idx_g in range(i, j + 1):
                # Small preference (-0.08) for the midpoint of a whitespace gap
                gap_bonus[idx_g] = -0.08 * (1.0 - min(1.0, abs(idx_g - mid) / half))
            i = j
        else:
            i += 1

    for pos in range(1, span):
        val = min(sub[pos - 1], sub[pos])
        if val <= low_thresh:
            cut_cost[pos] = gap_bonus[pos]
        else:
            cut_cost[pos] = 2.2 + 12.0 * (val / norm)

    # Downsample DP grid if span is very large (>520px) for <3ms speed, then refine locally
    step = max(1, span // 360)
    grid = list(range(0, span, step))
    if grid[-1] != span:
        grid.append(span)
    m = len(grid)

    pitch = span / float(count)
    min_h = max(6.0, pitch * 0.42)
    max_h = max(min_h + 4.0, pitch * 1.62)

    INF = 1e18
    dp = np.full((count + 1, m), INF, dtype=np.float64)
    parent = np.full((count + 1, m), -1, dtype=np.int32)
    dp[0, 0] = 0.0

    for k in range(1, count + 1):
        for j in range(k, m):
            yj = grid[j]
            if k == count and j != m - 1:
                continue
            # Only consider valid previous cut points within [min_h, max_h]
            best_val = INF
            best_p = -1
            c_cut = 0.0 if k == count else cut_cost[yj]
            for p in range(k - 1, j):
                if dp[k - 1, p] >= INF * 0.5:
                    continue
                h = yj - grid[p]
                if h < min_h:
                    break
                if h > max_h:
                    continue
                reg = ((h - pitch) / pitch) ** 2 * 1.8
                cand = dp[k - 1, p] + reg + c_cut
                if cand < best_val:
                    best_val = cand
                    best_p = p
            dp[k, j] = best_val
            parent[k, j] = best_p

    # Fallback to uniform-pitch local-valley search if strict bounds couldn't reach end
    if parent[count, m - 1] < 0:
        cuts = [0]
        for k in range(1, count):
            target = int(round(span * k / count))
            win = max(4, int(round(pitch * 0.30)))
            lo = max(cuts[-1] + max(4, int(pitch * 0.35)), target - win)
            hi = min(span - max(4, int(pitch * 0.35)), target + win)
            if lo < hi:
                best_pos = lo + int(np.argmin(cut_cost[lo : hi + 1]))
            else:
                best_pos = min(span - 1, max(cuts[-1] + 1, target))
            cuts.append(best_pos)
        cuts.append(span)
    else:
        cuts_rev = [grid[m - 1]]
        curr = m - 1
        for k in range(count, 0, -1):
            curr = int(parent[k, curr])
            cuts_rev.append(grid[curr])
        cuts = list(reversed(cuts_rev))
        # Refine each interior cut within +-step to exact minimum cut_cost
        if step > 1:
            for k in range(1, count):
                lo = max(cuts[k - 1] + 4, cuts[k] - step)
                hi = min(cuts[k + 1] - 4, cuts[k] + step)
                if lo < hi:
                    cuts[k] = lo + int(np.argmin(cut_cost[lo : hi + 1]))

    intervals: List[Tuple[int, int]] = []
    for k in range(count):
        a = start + cuts[k]
        b = start + cuts[k + 1]
        ta, tb = _trim_interval_to_ink(proj, a, b, noise_floor=low_thresh)
        if tb > ta:
            intervals.append((ta, tb))
        else:
            intervals.append((a, b))
    return intervals


def _segment_1d_with_square_envelope(
    proj: np.ndarray,
    cell_size: float,
    expected_count: Optional[int] = None,
) -> List[Tuple[int, int]]:
    """Segment a 1D ink projection into character intervals while protecting CJK radicals.

    - When `expected_count >= 2` is known, uses globally optimal Dynamic Programming over
      whitespace valleys + uniform pitch regularization so every character stays complete.
    - When `expected_count` is unknown, groups radical runs inside a square `cell_size`
      envelope and uses DP to split any touching multi-character runs (>1.55 * cell_size).
    """
    runs = _find_1d_runs(proj, min_val=0.0)
    if not runs:
        return []
    # If faint baseline noise merged everything into 1 full-length run, retry with a gentle noise floor
    if len(runs) == 1 and (runs[0][1] - runs[0][0]) > len(proj) * 0.85:
        p10 = float(np.percentile(proj, 10))
        if p10 > 0:
            alt_runs = _find_1d_runs(proj, min_val=p10)
            if alt_runs:
                runs = alt_runs

    if expected_count == 1:
        return [(runs[0][0], runs[-1][1])]

    cell = max(12.0, float(cell_size))

    # When exact character count is known, solve globally via DP (no greedy bisection!)
    if expected_count is not None and expected_count > 1:
        return _segment_1d_dp(proj, runs[0][0], runs[-1][1], count=expected_count, cell_size=cell)

    # Auto mode (expected_count is None):
    # Step 1: Merge radical fragments that fit cleanly inside a single square character envelope
    merged: List[Tuple[int, int]] = [runs[0]]
    for a, b in runs[1:]:
        pa, pb = merged[-1]
        gap = a - pb
        combined_span = b - pa
        if combined_span <= cell * 1.15 and gap <= cell * 0.42:
            merged[-1] = (pa, b)
        elif gap <= max(2.0, cell * 0.06) and combined_span <= cell * 1.28:
            merged[-1] = (pa, b)
        else:
            merged.append((a, b))

    # Step 2: Split oversized runs (touching/very close adjacent characters) using DP
    refined: List[Tuple[int, int]] = []
    for a, b in merged:
        span = b - a
        if span > cell * 1.55:
            k = max(2, int(round(span / cell)))
            refined.extend(_segment_1d_dp(proj, a, b, count=k, cell_size=cell))
        else:
            refined.append((a, b))

    return refined


def _group_strips(
    proj: np.ndarray,
    axis_len: int,
    est_strip_size: Optional[float] = None,
) -> List[Tuple[int, int]]:
    """Group 1D projection runs into columns (or rows), merging tiny internal gaps."""
    runs = _find_1d_runs(proj)
    if len(runs) <= 1:
        return runs

    widths = [b - a for a, b in runs]
    gaps = [runs[i + 1][0] - runs[i][1] for i in range(len(runs) - 1)]
    ref_w = float(est_strip_size) if est_strip_size else float(np.percentile(widths, 75))
    ref_w = max(12.0, ref_w)

    # A gap inside a single column/row (e.g. narrow punctuation or split radical in a sparse col)
    # is much smaller than a real column/row gutter.
    merge_gap = max(3.0, min(ref_w * 0.28, axis_len * 0.04))
    if gaps:
        med_gap = float(np.median(gaps))
        if med_gap > merge_gap * 1.4:
            merge_gap = min(merge_gap, med_gap * 0.45)

    strips: List[Tuple[int, int]] = [runs[0]]
    for a, b in runs[1:]:
        pa, pb = strips[-1]
        if (a - pb) <= merge_gap and (b - pa) <= ref_w * 1.38:
            strips[-1] = (pa, b)
        else:
            strips.append((a, b))

    # Filter out ultra-thin noise strips (e.g. residual border fragments)
    min_strip = max(6, int(round(ref_w * 0.14))) if ref_w >= 30 else 4
    strips = [(a, b) for a, b in strips if (b - a) >= min_strip]
    return strips or runs


def _strip_edge_rulers_in_roi(ink_roi: np.ndarray, vertical_strip: bool) -> np.ndarray:
    """Suppress thin border/divider lines (界栏线) along the outer edges of a cropped column or row."""
    rh, rw = ink_roi.shape[:2]
    if rh < 24 or rw < 24:
        return ink_roi
    cleaned = ink_roi.copy()
    if vertical_strip and rh > rw * 1.25:
        col_cov = np.mean(cleaned > 0, axis=0)
        edge_w = max(4, int(round(rw * 0.14)))
        for c in range(edge_w):
            if col_cov[c] >= 0.55:
                cleaned[:, c] = 0
        for c in range(rw - edge_w, rw):
            if col_cov[c] >= 0.55:
                cleaned[:, c] = 0
    elif (not vertical_strip) and rw > rh * 1.25:
        row_cov = np.mean(cleaned > 0, axis=1)
        edge_h = max(4, int(round(rh * 0.14)))
        for r in range(edge_h):
            if row_cov[r] >= 0.55:
                cleaned[r, :] = 0
        for r in range(rh - edge_h, rh):
            if row_cov[r] >= 0.55:
                cleaned[r, :] = 0
    return cleaned


def _robust_strip_cell_size(slice_mask: np.ndarray, axis_width: int) -> float:
    """Estimate natural character cell width/height inside a column/row without being inflated by loose margins."""
    row_has = np.any(slice_mask > 0, axis=1)
    ys = np.where(row_has)[0]
    if len(ys) < 6:
        return float(max(12, axis_width))
    # Measure occupied span per active row (for vertical col) -> 85th percentile approximates true char width
    spans = []
    for y in ys[:: max(1, len(ys) // 80)]:
        xs = np.where(slice_mask[y] > 0)[0]
        if len(xs) > 0:
            spans.append(int(xs[-1] - xs[0] + 1))
    if not spans:
        return float(max(12, axis_width))
    est = float(np.percentile(spans, 85))
    return float(max(12.0, min(float(axis_width), max(est, axis_width * 0.62))))


def _extract_boxes_vertical(
    ink_roi: np.ndarray,
    offset_x: int,
    offset_y: int,
    rtl: bool = True,
    expected_count: Optional[int] = None,
    remove_rulers: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Box]]:
    """Segment ink_roi into vertical columns (column-first) and characters top-to-bottom."""
    work = _strip_edge_rulers_in_roi(ink_roi, vertical_strip=True) if remove_rulers else ink_roi
    rh, rw = work.shape[:2]
    proj_x = np.sum(work > 0, axis=0)
    col_strips = _group_strips(proj_x, rw)

    # Single-column guard: if ROI is clearly a single tall column (e.g. user boxed 1 column of N chars),
    # never split left/right radicals or border specks into multiple columns!
    if len(col_strips) > 1:
        active_x = np.where(proj_x > 0)[0]
        if len(active_x) > 0:
            ax0, ax1 = int(active_x[0]), int(active_x[-1]) + 1
            active_w = ax1 - ax0
            force_single = False
            if expected_count is not None and expected_count >= 2 and rh > active_w * 1.35:
                est_char_h = rh / float(expected_count)
                if active_w <= est_char_h * 1.75:
                    force_single = True
            elif rh > active_w * 2.2 and active_w <= rh * 0.42:
                # Tall narrow strip with tiny sub-strips (likely left-right radicals)
                max_sub_w = max(b - a for a, b in col_strips)
                if max_sub_w < active_w * 0.65:
                    force_single = True
            if force_single:
                col_strips = [(ax0, ax1)]

    # Order columns: right-to-left (classic Chinese vertical) or left-to-right
    if rtl:
        col_strips = sorted(col_strips, key=lambda s: -(s[0] + s[1]))
    else:
        col_strips = sorted(col_strips, key=lambda s: (s[0] + s[1]))

    columns: List[Dict[str, Any]] = []
    flat_boxes: List[Box] = []
    single_col_expected = expected_count if len(col_strips) == 1 else None

    for col_idx, (cx0, cx1) in enumerate(col_strips, start=1):
        col_slice = work[:, cx0:cx1]
        col_w = max(8, cx1 - cx0)
        cell_est = _robust_strip_cell_size(col_slice, col_w)
        proj_y = np.sum(col_slice > 0, axis=1)
        char_ys = _segment_1d_with_square_envelope(proj_y, cell_size=cell_est, expected_count=single_col_expected)

        col_boxes: List[Box] = []
        for sy0, sy1 in char_ys:
            sub = col_slice[sy0:sy1, :]
            sxs = np.where(np.sum(sub > 0, axis=0) > 0)[0]
            if len(sxs) == 0:
                continue
            bx0, bx1 = int(sxs.min()), int(sxs.max()) + 1
            box = (offset_x + cx0 + bx0, offset_y + sy0, bx1 - bx0, sy1 - sy0)
            col_boxes.append(box)
            flat_boxes.append(box)

        if col_boxes:
            min_x = min(b[0] for b in col_boxes)
            min_y = min(b[1] for b in col_boxes)
            max_x = max(b[0] + b[2] for b in col_boxes)
            max_y = max(b[1] + b[3] for b in col_boxes)
            columns.append(
                {
                    "col_index": col_idx,
                    "bbox": [min_x, min_y, max_x - min_x, max_y - min_y],
                    "char_count": len(col_boxes),
                    "boxes": [list(b) for b in col_boxes],
                }
            )

    return columns, flat_boxes


def _extract_boxes_horizontal(
    ink_roi: np.ndarray,
    offset_x: int,
    offset_y: int,
    expected_count: Optional[int] = None,
    remove_rulers: bool = True,
) -> Tuple[List[Dict[str, Any]], List[Box]]:
    """Segment ink_roi into horizontal rows (top-to-bottom) and characters left-to-right."""
    work = _strip_edge_rulers_in_roi(ink_roi, vertical_strip=False) if remove_rulers else ink_roi
    rh, rw = work.shape[:2]
    proj_y = np.sum(work > 0, axis=1)
    row_strips = _group_strips(proj_y, rh)

    if len(row_strips) > 1:
        active_y = np.where(proj_y > 0)[0]
        if len(active_y) > 0:
            ay0, ay1 = int(active_y[0]), int(active_y[-1]) + 1
            active_h = ay1 - ay0
            if expected_count is not None and expected_count >= 2 and rw > active_h * 1.35:
                est_char_w = rw / float(expected_count)
                if active_h <= est_char_w * 1.75:
                    row_strips = [(ay0, ay1)]

    row_strips = sorted(row_strips, key=lambda s: s[0])

    rows: List[Dict[str, Any]] = []
    flat_boxes: List[Box] = []
    single_row_expected = expected_count if len(row_strips) == 1 else None

    for row_idx, (ry0, ry1) in enumerate(row_strips, start=1):
        row_slice = work[ry0:ry1, :]
        row_h = max(8, ry1 - ry0)
        cell_est = _robust_strip_cell_size(row_slice.T, row_h)
        proj_x = np.sum(row_slice > 0, axis=0)
        char_xs = _segment_1d_with_square_envelope(proj_x, cell_size=cell_est, expected_count=single_row_expected)

        row_boxes: List[Box] = []
        for sx0, sx1 in char_xs:
            sub = row_slice[:, sx0:sx1]
            sys = np.where(np.sum(sub > 0, axis=1) > 0)[0]
            if len(sys) == 0:
                continue
            by0, by1 = int(sys.min()), int(sys.max()) + 1
            box = (offset_x + sx0, offset_y + ry0 + by0, sx1 - sx0, by1 - by0)
            row_boxes.append(box)
            flat_boxes.append(box)

        if row_boxes:
            min_x = min(b[0] for b in row_boxes)
            min_y = min(b[1] for b in row_boxes)
            max_x = max(b[0] + b[2] for b in row_boxes)
            max_y = max(b[1] + b[3] for b in row_boxes)
            rows.append(
                {
                    "col_index": row_idx,
                    "bbox": [min_x, min_y, max_x - min_x, max_y - min_y],
                    "char_count": len(row_boxes),
                    "boxes": [list(b) for b in row_boxes],
                }
            )

    return rows, flat_boxes


def _score_boxes_squareness(boxes: List[Box]) -> float:
    """Lower is better: measures how close detected boxes are to regular Chinese square cells."""
    if not boxes:
        return 999.0
    errs = [abs(math.log(max(0.15, b[3] / max(1.0, b[2])))) for b in boxes]
    return float(np.median(errs)) + 0.35 * float(np.mean(errs))


def detect_layout_from_ink(
    ink_mask: np.ndarray,
    layout: str = "auto",
    crop: Optional[Sequence[int | float]] = None,
    remove_rulers: bool = True,
    expected_count: Optional[int] = None,
) -> Dict[str, Any]:
    """Detect columns/rows and character boxes on a binary ink mask with column-first priority."""
    img_h, img_w = ink_mask.shape[:2]
    work_ink = suppress_page_rulers(ink_mask) if remove_rulers else ink_mask

    if crop is not None:
        cx, cy, cw, ch = _clamp_box(crop, img_w, img_h)
        roi_ink = work_ink[cy : cy + ch, cx : cx + cw]
        off_x, off_y = cx, cy
        crop_out = [cx, cy, cw, ch]
    else:
        ys, xs = np.where(work_ink > 0)
        if len(xs) == 0:
            raise ValueError("No ink pixels detected in image")
        cx0, cx1 = int(xs.min()), int(xs.max()) + 1
        cy0, cy1 = int(ys.min()), int(ys.max()) + 1
        roi_ink = work_ink[cy0:cy1, cx0:cx1]
        off_x, off_y = cx0, cy0
        crop_out = [cx0, cy0, cx1 - cx0, cy1 - cy0]

    rh, rw = roi_ink.shape[:2]
    if not np.any(roi_ink > 0):
        raise ValueError("No ink pixels detected in selected region")

    if expected_count == 1:
        ys, xs = np.where(roi_ink > 0)
        bx0, bx1 = int(xs.min()), int(xs.max()) + 1
        by0, by1 = int(ys.min()), int(ys.max()) + 1
        single = (off_x + bx0, off_y + by0, bx1 - bx0, by1 - by0)
        diag = check_box_completeness(work_ink, single)
        return {
            "layout_detected": "single",
            "image_size": [img_w, img_h],
            "crop": crop_out,
            "columns": [{"col_index": 1, "bbox": list(single), "char_count": 1, "boxes": [list(single)]}],
            "boxes": [list(single)],
            "diagnostics": [diag],
            "warning_count": 0 if diag["ok"] else 1,
        }

    layout_norm = (layout or "auto").strip().lower()
    if layout_norm in ("vertical_rtl", "vertical", "col_rtl"):
        groups, flat_boxes = _extract_boxes_vertical(roi_ink, off_x, off_y, rtl=True, expected_count=expected_count, remove_rulers=remove_rulers)
        detected = "vertical_rtl"
    elif layout_norm in ("vertical_ltr", "col_ltr"):
        groups, flat_boxes = _extract_boxes_vertical(roi_ink, off_x, off_y, rtl=False, expected_count=expected_count, remove_rulers=remove_rulers)
        detected = "vertical_ltr"
    elif layout_norm in ("horizontal_ltr", "horizontal", "row_ltr"):
        groups, flat_boxes = _extract_boxes_horizontal(roi_ink, off_x, off_y, expected_count=expected_count, remove_rulers=remove_rulers)
        detected = "horizontal_ltr"
    else:
        # Auto mode with column-first priority:
        # 1. Single tall strip -> vertical_rtl; single wide strip -> horizontal_ltr
        # 2. Multi-line/multi-column -> compare squareness score with slight column-first preference
        if rh > rw * 1.4:
            groups, flat_boxes = _extract_boxes_vertical(roi_ink, off_x, off_y, rtl=True, expected_count=expected_count, remove_rulers=remove_rulers)
            detected = "vertical_rtl"
        elif rw > rh * 1.4:
            groups, flat_boxes = _extract_boxes_horizontal(roi_ink, off_x, off_y, expected_count=expected_count, remove_rulers=remove_rulers)
            detected = "horizontal_ltr"
        else:
            v_groups, v_boxes = _extract_boxes_vertical(roi_ink, off_x, off_y, rtl=True, expected_count=expected_count, remove_rulers=remove_rulers)
            h_groups, h_boxes = _extract_boxes_horizontal(roi_ink, off_x, off_y, expected_count=expected_count, remove_rulers=remove_rulers)
            v_score = _score_boxes_squareness(v_boxes)
            h_score = _score_boxes_squareness(h_boxes)
            # Prefer column-first (vertical_rtl) unless horizontal is clearly more regular
            if h_score + 0.08 < v_score and len(h_boxes) >= len(v_boxes):
                groups, flat_boxes, detected = h_groups, h_boxes, "horizontal_ltr"
            else:
                groups, flat_boxes, detected = v_groups, v_boxes, "vertical_rtl"

    diagnostics = [check_box_completeness(work_ink, b) for b in flat_boxes]
    warning_count = sum(1 for d in diagnostics if not d["ok"])

    return {
        "layout_detected": detected,
        "image_size": [img_w, img_h],
        "crop": crop_out,
        "columns": groups,
        "boxes": [list(b) for b in flat_boxes],
        "diagnostics": diagnostics,
        "warning_count": warning_count,
    }


def _load_pil_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_detection_overlay(
    image_bytes: bytes,
    boxes: Sequence[Sequence[int]],
    columns: Optional[Sequence[Dict[str, Any]]] = None,
    chars: Optional[Sequence[str]] = None,
    out_path: Optional[Path | str] = None,
) -> bytes:
    """Draw column frames (teal dashed) and numbered character boxes (crimson) on the source image."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    draw = ImageDraw.Draw(img)
    w, _h = img.size
    stroke_w = max(2, int(round(w / 450)))
    font = _load_pil_font(max(14, int(round(w / 62))))

    if columns:
        for col in columns:
            cb = col.get("bbox")
            if not cb or len(cb) != 4:
                continue
            x, y, bw, bh = [int(v) for v in cb]
            draw.rectangle([x - 3, y - 3, x + bw + 3, y + bh + 3], outline=(31, 111, 109), width=max(2, stroke_w))
            tag = f"C{col.get('col_index', '')} ({col.get('char_count', 0)})"
            draw.rectangle([x - 3, max(0, y - 24), x + 84, max(20, y - 2)], fill=(31, 111, 109))
            draw.text((x + 2, max(1, y - 22)), tag, fill=(255, 255, 255), font=font)

    for idx, b in enumerate(boxes):
        x, y, bw, bh = [int(v) for v in b]
        draw.rectangle([x, y, x + bw, y + bh], outline=(184, 59, 42), width=stroke_w)
        ch_lbl = f"#{idx + 1}"
        if chars and idx < len(chars):
            ch_lbl = f"#{idx + 1} {chars[idx]}"
        tag_w = max(32, len(ch_lbl) * 14 + 8)
        ty0 = max(0, y - 22)
        draw.rectangle([x, ty0, x + tag_w, ty0 + 21], fill=(184, 59, 42))
        draw.text((x + 4, ty0 + 2), ch_lbl, fill=(255, 255, 255), font=font)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(png_bytes)
    return png_bytes


def render_verification_sheet(
    image_bytes: bytes,
    boxes: Sequence[Sequence[int]],
    chars: Optional[Sequence[str]] = None,
    diagnostics: Optional[Sequence[Dict[str, Any]]] = None,
    out_path: Optional[Path | str] = None,
) -> bytes:
    """Render a side-by-side contact sheet of every cropped character + completeness badge."""
    src = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    sw, sh = src.size
    n = max(1, len(boxes))
    cols = min(6, n)
    rows = int(math.ceil(n / cols))
    cell_w, cell_h = 180, 215
    margin = 16
    sheet_w = cols * cell_w + (cols + 1) * margin
    sheet_h = rows * cell_h + (rows + 1) * margin + 36

    sheet = Image.new("RGB", (sheet_w, sheet_h), (245, 242, 235))
    draw = ImageDraw.Draw(sheet)
    font = _load_pil_font(15)
    small = _load_pil_font(12)

    draw.text(
        (margin, 10),
        f"HanFont Crop Verification Sheet ({len(boxes)} chars)",
        fill=(30, 28, 26),
        font=font,
    )

    for idx, b in enumerate(boxes):
        r, c = divmod(idx, cols)
        ox = margin + c * (cell_w + margin)
        oy = 36 + margin + r * (cell_h + margin)
        diag = diagnostics[idx] if diagnostics and idx < len(diagnostics) else {"ok": True, "warnings": []}
        ok = bool(diag.get("ok", True))
        border_col = (31, 111, 109) if ok else (184, 59, 42)
        draw.rectangle([ox, oy, ox + cell_w, oy + cell_h], fill=(255, 253, 249), outline=border_col, width=2)

        x, y, bw, bh = _clamp_box(b, sw, sh)
        crop_im = src.crop((x, y, x + bw, y + bh))
        crop_im.thumbnail((cell_w - 20, cell_w - 20), Image.Resampling.LANCZOS)
        px = ox + (cell_w - crop_im.width) // 2
        py = oy + 8 + (cell_w - 20 - crop_im.height) // 2
        sheet.paste(crop_im, (px, py))

        ch_txt = chars[idx] if chars and idx < len(chars) else "?"
        status_txt = "OK" if ok else "WARN"
        draw.text((ox + 8, oy + cell_w - 10), f"#{idx + 1} [{ch_txt}] {bw}x{bh}", fill=(30, 28, 26), font=small)
        draw.text((ox + cell_w - 46, oy + cell_w - 10), status_txt, fill=border_col, font=small)

    buf = io.BytesIO()
    sheet.save(buf, format="PNG")
    png_bytes = buf.getvalue()
    if out_path is not None:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(png_bytes)
    return png_bytes
