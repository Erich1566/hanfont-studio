"""Real font compiler producing installable .ttf, .otf, and .woff2 files via fontTools.

v1.0 upgrades:
- Automatic boolean overlap removal (`pathops` when installed, else `shapely.ops.unary_union`)
  so overlapping parametric strokes never produce white knockout artifacts in PDF/CoreText.
- Exact OTF/CFF winding for `.notdef` and true curve `BoundsPen` for OTF `lsb`.
- Dynamic `OS/2` table: `usWeightClass` mapped from `v_weight`, Simplified Chinese
  `ulCodePageRange1` bit 18, and `fsSelection` `USE_TYPO_METRICS` bit 7.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Sequence

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import epoch_diff, timestampSinceEpoch
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from hanfont.audit import is_blank_exempt
from hanfont.coverage import file_sha256, read_inventory
from hanfont.metadata import font_revision, name_records, os2_fields, ps_name
from hanfont.project import FontProject, GlyphRecord
from hanfont.strokes import (
    Contour,
    flatten_contour,
    normalize_winding,
    render_strokes_to_contours,
    reverse_contour,
    signed_area,
)
from hanfont.svg_import import svg_paths_to_contours


def _draw_contours_to_pen(contours: List[Contour], pen: Any) -> None:
    """Replay cubic/line contour commands onto any fontTools pen."""
    for contour in contours:
        if not contour:
            continue
        opened = False
        for op, pts in contour:
            if op == "M":
                if opened:
                    pen.closePath()
                pen.moveTo(pts[0])
                opened = True
            elif op == "L":
                pen.lineTo(pts[0])
            elif op == "C":
                pen.curveTo(pts[0], pts[1], pts[2])
            elif op == "Z":
                if opened:
                    pen.closePath()
                    opened = False
        if opened:
            pen.closePath()


def _ring_to_contour(coords: Sequence[tuple[float, float]]) -> Contour:
    pts = [(round(float(x), 2), round(float(y), 2)) for x, y in coords]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return []
    cmds: Contour = [("M", [pts[0]])]
    for p in pts[1:]:
        cmds.append(("L", [p]))
    cmds.append(("Z", []))
    return cmds


def _orient_contour(c: Contour, want_cw: bool) -> Contour:
    a = signed_area(c)
    if abs(a) < 1e-3:
        return []
    is_cw = a < 0  # In Y-up coords, negative signed area = CW
    return reverse_contour(c) if (want_cw != is_cw) else c


def remove_contour_overlaps(contours: List[Contour], clockwise_outer: bool = True) -> List[Contour]:
    """Boolean-union overlapping stroke contours into clean non-overlapping outer+hole contours.

    Uses `skia-pathops` (exact cubic union) if available; otherwise falls back to
    `shapely.ops.unary_union` with clean contour orientation (outer = CW for TTF, CCW for OTF;
    holes = opposite winding).
    """
    if len(contours) <= 1:
        return normalize_winding(contours, clockwise_outer=clockwise_outer)

    # 1. Preferred: skia-pathops (true cubic union)
    try:
        import pathops  # type: ignore

        path = pathops.Path()
        pen = path.getPen()
        _draw_contours_to_pen(contours, pen)
        path.simplify(fix_winding=True)
        out: List[Contour] = []
        cur: Contour = []
        for verb, pts in path:
            if verb == pathops.PathVerb.MOVE:
                if cur:
                    out.append(cur)
                cur = [("M", [(round(pts[0][0], 2), round(pts[0][1], 2))])]
            elif verb == pathops.PathVerb.LINE:
                cur.append(("L", [(round(pts[0][0], 2), round(pts[0][1], 2))]))
            elif verb == pathops.PathVerb.CUBIC:
                cur.append(("C", [(round(p[0], 2), round(p[1], 2)) for p in pts]))
            elif verb == pathops.PathVerb.CLOSE:
                cur.append(("Z", []))
                out.append(cur)
                cur = []
        if cur:
            cur.append(("Z", []))
            out.append(cur)
        if not clockwise_outer:
            out = [reverse_contour(c) for c in out]
        return out
    except Exception:
        pass

    # 2. Fallback: shapely unary_union on fine-sampled contours
    try:
        from shapely.geometry import MultiPolygon, Polygon
        from shapely.ops import unary_union

        polys = []
        for c in contours:
            flat = flatten_contour(c, step=8.0)
            if len(flat) < 3:
                continue
            p = Polygon(flat)
            if not p.is_valid:
                p = p.buffer(0)
            if not p.is_empty and p.area > 4.0:
                polys.append(p)
        if not polys:
            return normalize_winding(contours, clockwise_outer=clockwise_outer)

        merged = unary_union(polys)
        geoms = list(merged.geoms) if isinstance(merged, MultiPolygon) else ([merged] if isinstance(merged, Polygon) else [])
        out_contours: List[Contour] = []
        for poly in geoms:
            if poly.is_empty or poly.area < 4.0:
                continue
            simp = poly.simplify(0.65, preserve_topology=True)
            ext = _ring_to_contour(simp.exterior.coords)
            if ext:
                ext = _orient_contour(ext, want_cw=clockwise_outer)
                if ext:
                    out_contours.append(ext)
            for interior in simp.interiors:
                hole = _ring_to_contour(interior.coords)
                if hole:
                    hole = _orient_contour(hole, want_cw=not clockwise_outer)
                    if hole:
                        out_contours.append(hole)
        if out_contours:
            return out_contours
    except Exception:
        pass

    return normalize_winding(contours, clockwise_outer=clockwise_outer)


def _notdef_contours(ascender: int, descender: int, clockwise_outer: bool = True) -> List[Contour]:
    """Standard hollow rectangle .notdef glyph in Y-up Font UPM coords with proper winding."""
    outer: Contour = [
        ("M", [(120.0, float(descender + 80))]),
        ("L", [(120.0, float(ascender - 80))]),
        ("L", [(680.0, float(ascender - 80))]),
        ("L", [(680.0, float(descender + 80))]),
        ("Z", []),
    ]
    inner: Contour = [
        ("M", [(200.0, float(descender + 160))]),
        ("L", [(600.0, float(descender + 160))]),
        ("L", [(600.0, float(ascender - 160))]),
        ("L", [(200.0, float(ascender - 160))]),
        ("Z", []),
    ]
    return [
        _orient_contour(outer, want_cw=clockwise_outer),
        _orient_contour(inner, want_cw=not clockwise_outer),
    ]


def glyph_to_upm_contours(project: FontProject, rec: GlyphRecord) -> List[Contour]:
    """Render a GlyphRecord into Font UPM (Y-up) contours."""
    if rec.mode == "svg":
        return svg_paths_to_contours(
            rec.svg_paths,
            rec.svg_viewbox,
            style=project.style,
            advance_width=rec.advance_width,
            to_font_upm=True,
            ascender=project.metadata.ascender,
        )
    return render_strokes_to_contours(
        rec.strokes,
        style=project.style,
        advance_width=rec.advance_width,
        to_font_upm=True,
        ascender=project.metadata.ascender,
        style_template=project.style_template,
    )


def _build_epoch() -> int:
    # fontTools drops the high 32 bits when reading back head timestamps.
    maximum = 0xFFFFFFFF + epoch_diff
    raw = os.environ.get("SOURCE_DATE_EPOCH", "0")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) > maximum:
        raise ValueError(f"SOURCE_DATE_EPOCH must be an integer from 0 to {maximum} (Unix seconds)")
    return int(raw)


def _has_ink(contours):
    # A slanted two-point path can have both width and height but no ink.
    # Test rings separately so opposite winding does not cancel other rings.
    for contour in contours:
        area = AreaPen(None)
        _draw_contours_to_pen([contour], RoundingPen(area))
        if area.value:
            return True
    return False


def _build_fonts(
    project: FontProject, need_ttf: bool, need_otf: bool, remove_overlaps: bool, allow_blank: bool,
) -> tuple[Any, Any]:
    """Feed both encoders one glyph at a time, without caching a font's worth of contours."""
    meta = project.metadata
    sorted_glyphs = sorted(project.glyphs.values(), key=lambda r: r.codepoint)
    tracking = int(round(project.style.tracking))
    prepare = remove_contour_overlaps if remove_overlaps else normalize_winding
    glyf_table: Dict[str, Any] = {}
    charstrings: Dict[str, Any] = {}
    otf_metrics = {".notdef": (800, 120)}

    if need_ttf:
        pen = TTGlyphPen(None)
        _draw_contours_to_pen(_notdef_contours(meta.ascender, meta.descender), pen)
        glyf_table[".notdef"] = pen.glyph()
    if need_otf:
        nd_pen = T2CharStringPen(800, None)
        _draw_contours_to_pen(_notdef_contours(meta.ascender, meta.descender, clockwise_outer=False), nd_pen)
        charstrings[".notdef"] = nd_pen.getCharString()

    for rec in sorted_glyphs:
        try:
            contours = glyph_to_upm_contours(project, rec)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"Glyph '{rec.char}' (U+{rec.codepoint:04X}): {exc}") from exc
        if rec.mode == "strokes":
            contours = prepare(contours, clockwise_outer=need_ttf)

        if not allow_blank and not is_blank_exempt(rec.codepoint) and not _has_ink(contours):
            raise ValueError(f"Glyph '{rec.char}' (U+{rec.codepoint:04X}): empty outline after rounding. "
                             "Add visible strokes or repair the SVG path before building.")

        if need_ttf:
            tt_pen = TTGlyphPen(None)
            cu2qu_pen = Cu2QuPen(tt_pen, max_err=0.5, reverse_direction=False)
            _draw_contours_to_pen(contours, cu2qu_pen)
            glyf_table[rec.glyph_name] = tt_pen.glyph()

        if need_otf:
            # Reverse every ring together so holes retain their opposite winding.
            if need_ttf or rec.mode != "strokes":
                contours = [reverse_contour(c) for c in contours]
            adv = max(100, int(rec.advance_width) + tracking)
            t2_pen = T2CharStringPen(adv, None)
            _draw_contours_to_pen(contours, t2_pen)
            charstrings[rec.glyph_name] = t2_pen.getCharString()

            # Use true curve bounds for OTF lsb instead of raw off-curve control points
            bpen = BoundsPen(None)
            _draw_contours_to_pen(contours, bpen)
            lsb = int(round(bpen.bounds[0])) if bpen.bounds else 0
            otf_metrics[rec.glyph_name] = (adv, lsb)

    ttf = _build_font_object(project, sorted_glyphs, glyf_table, is_ttf=True) if need_ttf else None
    otf = _build_font_object(project, sorted_glyphs, charstrings, is_ttf=False, metrics=otf_metrics) if need_otf else None
    return ttf, otf


def _build_font_object(
    project: FontProject, sorted_glyphs: List[GlyphRecord], outlines: Dict[str, Any],
    is_ttf: bool, metrics: Dict[str, tuple[int, int]] | None = None,
) -> Any:
    meta = project.metadata
    glyph_order = [".notdef"] + [rec.glyph_name for rec in sorted_glyphs]
    cmap = {rec.codepoint: rec.glyph_name for rec in sorted_glyphs}

    fb = FontBuilder(meta.upm, isTTF=is_ttf)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap)

    if is_ttf:
        # setupGlyf computes the bounds of the rounded quadratic outlines.
        fb.setupGlyf(outlines)
        metrics = {".notdef": (800, 120)}
        tracking = int(round(project.style.tracking))
        for rec in sorted_glyphs:
            glyph = outlines[rec.glyph_name]
            adv = max(100, int(rec.advance_width) + tracking)
            metrics[rec.glyph_name] = (adv, glyph.xMin if glyph.numberOfContours else 0)
    else:
        fb.setupCFF(
            psName=ps_name(meta),
            fontInfo={"FullName": f"{meta.family_name} {meta.style_name}", "FamilyName": meta.family_name},
            charStringsDict=outlines,
            privateDict={"defaultWidthX": meta.default_advance, "nominalWidthX": 0},
        )

    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=meta.ascender, descent=meta.descender)
    fb.font["head"].fontRevision = font_revision(meta.version)
    names = name_records(meta)
    fb.setupNameTable(names[0x0409])
    for name_id, text in names[0x0804].items():
        fb.font["name"].setName(text, name_id, 3, 1, 0x0804)
    fb.setupOS2(**os2_fields(meta, project.style))
    fb.setupPost()
    if is_ttf:
        fb.setupMaxp()
    return fb.font


def _validate_build_formats(formats: Any) -> List[str]:
    """Normalize and check formats before writing any output files."""
    supported = ("ttf", "otf", "woff2")
    if not isinstance(formats, Sequence) or isinstance(formats, (str, bytes)) or not formats:
        raise ValueError("formats must be a non-empty list of ttf, otf or woff2")
    normalized = []
    for fmt in formats:
        name = fmt.strip().lower().lstrip(".") if isinstance(fmt, str) else None
        if name not in supported:
            raise ValueError(f"Unsupported value in formats: {fmt!r}. Choose ttf, otf or woff2")
        normalized.append(name)
    return normalized


class MissingGlyphsError(ValueError):
    def __init__(self, path, missing):
        self.missing = missing
        sample = ", ".join(f"{row['codepoint']} {row['char']}" for row in missing[:5])
        super().__init__(f"Missing {len(missing)} targets from {path}: {sample}. "
                         "Add the missing glyphs or review with glyph compose --charset FILE --dry-run.")


def _preflight(project, charset_path, allow_blank):
    for char, rec in project.glyphs.items():
        rec.validate_codepoint()
        if char != rec.char:
            raise ValueError(f"Glyph key {char!r} conflicts with {rec.char!r} U+{rec.codepoint:04X}")
    if charset_path is not None:
        counts, _ = read_inventory(charset_path)
        missing = [dict(char=c, codepoint=f"U+{ord(c):04X}", occurrences=n)
                   for c, n in counts.items() if c not in project.glyphs]
        if missing:
            raise MissingGlyphsError(charset_path, missing)
    if not project.glyphs and not allow_blank:
        raise ValueError("Empty project. Add glyphs with glyph compose, glyph seed or glyph add before building.")


def _save_fonts(target_dir, stem, fonts):
    """Finish all encodings before replacing files. Roll back earlier replacements on error."""
    target_dir.mkdir(parents=True, exist_ok=True)
    destinations = {fmt: target_dir / f"{stem}.{fmt}" for fmt in fonts}
    stage = Path(tempfile.mkdtemp(prefix=".hanfont-", dir=target_dir))
    outputs, installed = {}, []
    keep_backups = False
    try:
        for fmt, font in fonts.items():
            dest = destinations[fmt]
            staged = stage / f"new.{fmt}"
            font.flavor = "woff2" if fmt == "woff2" else None
            try:
                font.save(str(staged))
            except Exception as exc:
                raise ValueError(f"Cannot encode {dest}: {exc}") from exc
            if dest.exists():
                shutil.copy2(dest, stage / f"old.{fmt}")
            outputs[fmt] = {
                "path": str(dest.parent.resolve() / dest.name),
                "bytes": staged.stat().st_size,
                "sha256": file_sha256(staged),
            }

        for fmt, dest in destinations.items():
            os.replace(stage / f"new.{fmt}", dest)
            installed.append((dest, stage / f"old.{fmt}"))
    except BaseException:
        for dest, backup in reversed(installed):
            try:
                if backup.exists():
                    os.replace(backup, dest)
                else:
                    dest.unlink(missing_ok=True)
            except OSError:
                keep_backups = True
        if keep_backups:
            raise OSError(f"Could not restore all previous outputs. Recover backups from {stage}")
        raise
    finally:
        if not keep_backups:
            shutil.rmtree(stage)
    return outputs


def compile_project(
    project: FontProject,
    formats: Sequence[str] = ("ttf", "otf", "woff2"),
    out_dir: Path | str | None = None,
    stem: str | None = None,
    remove_overlaps: bool = True,
    *,
    charset_path: Path | str | None = None,
    allow_blank: bool = False,
) -> Dict[str, Any]:
    """Compile project outputs. Reserve allow_blank for drafts and audit fixtures."""
    normalized_formats = _validate_build_formats(formats)
    target_dir = Path(out_dir) if out_dir else (project.root / FontProject.BUILD_DIR)
    _preflight(project, charset_path, allow_blank)
    epoch = _build_epoch()
    file_stem = ps_name(project.metadata) if stem is None else stem
    # Treat both POSIX and Windows path syntax consistently on every host.
    if (not isinstance(file_stem, str) or file_stem.strip() in {"", ".", ".."}
            or any(c in file_stem for c in "/\\:\0")):
        raise ValueError("--stem must be a non-empty filename stem without a path. "
                         "Use --out (out_dir in Python) to select the output directory.")

    ttf_font, otf_font = _build_fonts(
        project,
        need_ttf="ttf" in normalized_formats or "woff2" in normalized_formats,
        need_otf="otf" in normalized_formats,
        remove_overlaps=remove_overlaps,
        allow_blank=allow_blank,
    )

    for font in (ttf_font, otf_font):
        if font is not None:
            font.recalcTimestamp = False
            font["head"].created = font["head"].modified = timestampSinceEpoch(epoch)

    fonts = {"ttf": ttf_font, "woff2": ttf_font, "otf": otf_font}
    outputs = _save_fonts(target_dir, file_stem, {k: v for k, v in fonts.items() if k in normalized_formats})

    return {
        "family_name": project.metadata.family_name,
        "family_name_zh": project.metadata.family_name_zh,
        "glyph_count": len(project.glyphs) + 1,
        "remove_overlaps": remove_overlaps,
        "source_date_epoch": epoch,
        "outputs": outputs,
    }
