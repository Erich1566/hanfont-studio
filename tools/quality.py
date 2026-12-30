"""Diagnostics specific to the 100 trial recipes, independent of the audit gate."""
from __future__ import annotations

from itertools import combinations

from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import Polygon
from shapely.ops import unary_union

from hanfont.compose import ARITY, Composer
from hanfont.strokes import flatten_contour, render_strokes_to_contours


_PARTS = Composer().parts
CLEARANCE = 20  # design units at 1000 UPM


def component_gap(record, style):
    """Minimum ink distance across leaves after styling, before overlap removal.

    The trial has one contour per stroke. 木旁 and 木 have the same stroke
    count. Only the seven root enclosures put their closing stroke out of order.
    Fail on incompatible input instead of silently comparing the wrong leaves.
    """
    ids = record.tags[-1]
    contours = render_strokes_to_contours(record.strokes, style)
    leaves = [key for key in ids if key not in ARITY]
    counts = [len(_PARTS[key].strokes) for key in leaves]
    if len(contours) != len(record.strokes) or sum(counts) != len(contours) or "⿴" in ids[1:]:
        raise ValueError(f"Review trial segmentation for {record.char} {ids}")
    if ids.startswith("⿴"):
        contours.insert(counts[0] - 1, contours.pop())
    groups = []
    for count in counts:
        ink = unary_union([Polygon(flatten_contour(c, step=8)).buffer(0) for c in contours[:count]])
        if ink.is_empty:
            raise ValueError(f"Empty component in {record.char}")
        groups.append(ink)
        del contours[:count]
    return min(a.distance(b) for a, b in combinations(groups, 2))


def hook_projections(ttf, size=96):
    """宋体 月: how far does the hook protrude to the left of its stem, in px?

    Fixed windows around the lower right stroke in each half of these glyphs.
    Use the compiled face, no skeleton coordinates or system fallback.
    """
    face = ImageFont.truetype(str(ttf), size, layout_engine=ImageFont.Layout.BASIC)
    result = {}
    for char in "朋肝肚肤湖":
        mask = Image.new("L", (size, size))
        ImageDraw.Draw(mask).text((0, round(.88 * size)), char, font=face, anchor="ls", fill=255)
        mask = mask.point(lambda x: 255 if x >= 128 else 0)
        for side, x0, x1 in (("L", .26, .50), ("R", .69, .95)):
            if char != "朋" and (char == "湖") != (side == "R"):
                continue

            def left_edge(top, bottom):
                box = mask.crop(tuple(round(v * size) for v in (x0, top, x1, bottom))).getbbox()
                if box is None:
                    raise ValueError(f"No ink in {char} {side} at {size}px")
                return box[0]

            result[char + side] = left_edge(.67, .73) - left_edge(.74, .91)
    return result


# Expected disconnected ink regions and enclosed counters, checked by reading
# each recipe (e.g. 3 dots + 古 + 月, with 1 + 2 counters).
EXPECTED = {"湖": (5, 3), "朋": (2, 4), "晶": (3, 6), "品": (3, 3),
            "回": (2, 2), "岩": (2, 1), "泪": (4, 3), "森": (3, 0)}


def raster_mismatches(ttf, size):
    """Topological screen on the final TTF. Ignore specks smaller than four pixels."""
    import cv2
    import numpy as np

    def count(mask, connectivity):
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=connectivity)
        return int(np.count_nonzero(stats[1:, cv2.CC_STAT_AREA] >= 4))

    face = ImageFont.truetype(str(ttf), size, layout_engine=ImageFont.Layout.BASIC)
    issues = {}
    for c, expected in EXPECTED.items():
        mask = face.getmask(c, mode="L")
        image = np.array(mask, dtype=np.uint8).reshape(mask.size[::-1])
        ink = np.pad(image >= 128, 1).astype(np.uint8)
        # The padding links all exterior white pixels into one region.
        actual = (count(ink, 8), count(1 - ink, 4) - 1)
        if actual != expected:
            issues[c] = dict(expected=expected, actual=actual)
    return issues
