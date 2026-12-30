"""Outline quality checks on the best Unicode cmap, counted by codepoint."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from statistics import mean, pstdev
from unicodedata import category

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen, replayRecording
from fontTools.ttLib import TTFont


class AuditGlyphError(ValueError):
    """A mapped glyph could not be measured, so the audit is incomplete."""

    def __init__(self, cp, name, cause):
        self.location = dict(check="outline", codepoint=f"U+{cp:04X}", char=chr(cp), glyph=name)
        super().__init__(f"outline U+{cp:04X} {chr(cp)} ({name}): {type(cause).__name__}: {cause}")


@dataclass(frozen=True)
class AuditConfig:
    # Screening heuristics for upright CJK. 4 square units at 1000 UPM
    # catches specks, while a 2% side allowance permits small overshoots.
    min_area: float = 0.000004  # em²
    side_margin: float = 0.02  # em
    # Broad tolerance for mixed stroke counts. Avoid gating tiny sets.
    max_gray_cv: float = 0.65
    min_samples: int = 5
    bands: tuple[float, float] = (0.15, 0.30)
    issue_limit: int = 30
    render_limit: int = 64
    sizes: tuple[int, ...] = (24, 48, 96)

    def __post_init__(self):
        for x in (self.min_area, self.side_margin, self.max_gray_cv):
            if not isfinite(x) or x < 0:
                raise ValueError("Audit thresholds must be finite and non-negative")
        low, high = self.bands
        if not 0 < low < high <= 1 or self.min_samples < 2:
            raise ValueError("Invalid gray bands or sample minimum")
        if self.issue_limit < 0 or self.render_limit < 1 or not self.sizes or min(self.sizes) < 1:
            raise ValueError("Invalid audit limits or render sizes")


def is_blank_exempt(cp):
    # Separators, control/format characters, invisible selectors and fillers.
    return (category(chr(cp)) in {"Zs", "Zl", "Zp", "Cc", "Cf"}
            or cp in {0x034F, 0x115F, 0x1160, 0x2800, 0x3164, 0xFFA0}
            or 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF)


def _check(**thresholds):
    return dict(status="pass", checked=0, count=0, issues=[], truncated=False,
                thresholds=thresholds)


def _issue(check, cp, reasons, cfg):
    if not reasons:
        return
    check["status"] = "fail"
    check["count"] += 1
    if len(check["issues"]) < cfg.issue_limit:
        check["issues"].append(dict(codepoint=f"U+{cp:04X}", char=chr(cp), reasons=reasons))
    else:
        check["truncated"] = True


def _measure(glyphs, name, upm, cfg):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    bounds = BoundsPen(None)
    pen.replay(bounds)
    reasons = set()
    signed = 0
    start = 0
    for idx, (op, _) in enumerate(pen.value):
        if op not in ("closePath", "endPath"):
            continue
        contour = pen.value[start:idx + 1]
        start = idx + 1
        points = {p for _, args in contour for p in args if p is not None}
        if len(points) < 3:
            reasons.add("too_few_points")
        box = BoundsPen(None)
        replayRecording(contour, box)
        if box.bounds:
            x, y, right, top = box.bounds
            if x == right:
                reasons.add("zero_width")
            if y == top:
                reasons.add("zero_height")
        if op == "endPath":
            reasons.add("open_contour")
            continue
        area = AreaPen(None)
        replayRecording(contour, area)
        if not area.value or abs(area.value) < cfg.min_area * upm**2:
            reasons.add("tiny_area")
        signed += area.value
    # Opposite winding subtracts holes. Overlapping strokes can double count.
    return bounds.bounds, abs(signed) / upm**2, sorted(reasons)


def _stats(values):
    avg = mean(values) if values else None
    sd = pstdev(values) if len(values) >= 2 else None
    return dict(n=len(values), mean=avg, stddev=sd, cv=sd / avg if avg and sd is not None else None)


def _gray(samples, cfg):
    check = _check(max_cv=cfg.max_gray_cv, min_samples=cfg.min_samples, bands=cfg.bands)
    low, high = cfg.bands
    groups = {"sparse": [], "medium": [], "dense": []}
    for ink in samples.values():
        groups["sparse" if ink < low else "medium" if ink < high else "dense"].append(ink)
    overall = _stats(list(samples.values()))
    check.update(checked=len(samples), overall=overall,
                 groups={k: _stats(v) for k, v in groups.items()})
    if len(samples) < cfg.min_samples or overall["cv"] is None:
        check.update(status="insufficient", reason="Too few samples or zero mean ink")
    elif overall["cv"] > cfg.max_gray_cv:
        # At least one absolute deviation must reach the population stddev.
        for cp, ink in samples.items():
            if abs(ink - overall["mean"]) > cfg.max_gray_cv * overall["mean"]:
                _issue(check, cp, [f"ink={ink:.6g} outside mean ± max_cv × mean"], cfg)
    return check


def _render(font, cps, cfg):
    check = _check(sizes=cfg.sizes, sample_limit=cfg.render_limit, min_nonzero_pixels=1)
    if not cps:
        check.update(status="skipped", reason="No eligible mappings")
        return check
    try:
        from PIL import ImageFont
        # FreeType builds may lack WOFF2 decoding. Supply uncompressed SFNT.
        stream = BytesIO()
        font.flavor = None
        font.save(stream)
        data = stream.getvalue()
        faces = {size: ImageFont.truetype(BytesIO(data), size, layout_engine=ImageFont.Layout.BASIC)
                 for size in cfg.sizes}
    except Exception as exc:
        check.update(status="skipped", reason=f"{type(exc).__name__}: {exc}")
        return check
    n = min(len(cps), cfg.render_limit)
    for i in range(n):
        cp = cps[i * (len(cps) - 1) // max(1, n - 1)]
        reasons = []
        for size, face in faces.items():
            try:
                if not face.getmask(chr(cp), mode="L").getbbox():
                    reasons.append(f"blank at {size}px")
            except Exception as exc:
                reasons.append(f"{size}px: {exc}")
        check["checked"] += 1
        _issue(check, cp, reasons, cfg)
    return check


def audit_font(font_path, config: AuditConfig = AuditConfig()) -> dict:
    """Audit mapped outlines. Skipped/insufficient checks are informational."""
    cfg = config
    blank = _check(min_contours=1)
    degenerate = _check(min_area_em2=cfg.min_area, min_distinct_points=3, min_extent_exclusive=0)
    overflow = _check(side_margin_em=cfg.side_margin)
    samples = {}
    with TTFont(font_path, recalcTimestamp=False) as font:
        upm = font["head"].unitsPerEm
        cmap = font.getBestCmap() or {}
        cps = sorted(cp for cp in cmap if not is_blank_exempt(cp))
        glyphs = font.getGlyphSet()
        margin = cfg.side_margin * upm
        for cp in cps:
            name = cmap[cp]
            try:
                bounds, ink, defects = _measure(glyphs, name, upm, cfg)
                advance = glyphs[name].width
            except Exception as exc:
                raise AuditGlyphError(cp, name, exc) from exc
            blank["checked"] += 1
            if bounds is None:
                _issue(blank, cp, ["empty_outline"], cfg)
                continue
            degenerate["checked"] += 1
            _issue(degenerate, cp, defects, cfg)
            overflow["checked"] += 1
            sides = []
            if bounds[0] < -margin:
                sides.append("left")
            if bounds[2] > advance + margin:
                sides.append("right")
            _issue(overflow, cp, sides, cfg)
            if not defects:
                samples[cp] = ink
        checks = dict(blank=blank, degenerate=degenerate, overflow=overflow,
                      gray=_gray(samples, cfg), render=_render(font, cps, cfg))
    return dict(passed=all(c["status"] != "fail" for c in checks.values()),
                exempt=len(cmap) - len(cps), checks=checks)
