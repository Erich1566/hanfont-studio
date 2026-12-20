"""Derive, subset, and parametrically transform an existing base CJK font (TTF & OTF/CFF).

v1.0 upgrades:
- Full support for both TrueType (`glyf`) and OpenType/CFF (`CFF `) base fonts
  (including Source Han / Noto CJK .otf).
- Safe Unicode >0xFFFF codepoint injection via Format 12 cmap subtables.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, Optional

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable

from hanfont.compiler import _draw_contours_to_pen, glyph_to_upm_contours, remove_contour_overlaps
from hanfont.project import FontProject
from hanfont.strokes import reverse_contour


def _register_cmap_codepoint(font: TTFont, codepoint: int, gname: str) -> None:
    """Safely add a Unicode codepoint to cmap tables (respecting Format 4 <=0xFFFF limit)."""
    cmap_table = font["cmap"]
    has_fmt12 = False
    for subtable in cmap_table.tables:
        if not subtable.isUnicode():
            continue
        if subtable.format == 4:
            if codepoint <= 0xFFFF:
                subtable.cmap[codepoint] = gname
        elif subtable.format == 12:
            subtable.cmap[codepoint] = gname
            has_fmt12 = True
        else:
            if codepoint <= 0xFFFF:
                subtable.cmap[codepoint] = gname

    if codepoint > 0xFFFF and not has_fmt12:
        new_sub = CmapSubtable.newSubtable(12)
        new_sub.platformID = 3
        new_sub.platEncID = 10
        new_sub.language = 0
        best = font.getBestCmap() or {}
        new_sub.cmap = dict(best)
        new_sub.cmap[codepoint] = gname
        cmap_table.tables.append(new_sub)


def derive_font(
    base_font_path: Path | str,
    out_path: Path | str,
    text: Optional[str] = None,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    slant_deg: float = 0.0,
    offset_y: float = 0.0,
    tracking: int = 0,
    family_name: Optional[str] = None,
    override_project: Optional[FontProject] = None,
) -> Dict[str, Any]:
    """Subset and transform a base TTF or OTF/CFF font, optionally merging custom glyphs."""
    src = Path(base_font_path)
    if not src.exists():
        raise FileNotFoundError(f"Base font not found: {src}")

    font = TTFont(str(src))
    upm = font["head"].unitsPerEm
    is_ttf = "glyf" in font
    is_cff = "CFF " in font

    # 1. Optional subsetting
    if text:
        subset_text = text
        if override_project:
            subset_text += "".join(override_project.glyphs.keys())
        options = Options()
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
        options.notdef_outline = True
        subsetter = Subsetter(options=options)
        subsetter.populate(text=subset_text)
        subsetter.subset(font)

    # 2. Geometric transform on outlines (both TTF glyf and OTF CFF)
    has_transform = (
        abs(scale_x - 1.0) > 1e-4
        or abs(scale_y - 1.0) > 1e-4
        or abs(slant_deg) > 1e-4
        or abs(offset_y) > 1e-4
        or tracking != 0
    )
    transformed_count = 0
    pending_advances: Dict[str, int] = {}
    if has_transform and (is_ttf or is_cff):
        glyph_set = font.getGlyphSet()
        hmtx = font["hmtx"]
        shear = math.tan(math.radians(slant_deg))
        matrix = (scale_x, 0.0, shear, scale_y, 0.0, offset_y)

        if is_ttf:
            glyf_table = font["glyf"]
            for gname in font.getGlyphOrder():
                if gname == ".notdef":
                    continue
                g = glyf_table[gname]
                adv, lsb = hmtx[gname]
                new_adv = max(100, int(round(adv * scale_x)) + tracking)
                if g.numberOfContours != 0:
                    tt_pen = TTGlyphPen(glyph_set)
                    t_pen = TransformPen(tt_pen, matrix)
                    glyph_set[gname].draw(t_pen)
                    glyf_table[gname] = tt_pen.glyph()
                    pending_advances[gname] = new_adv
                    transformed_count += 1
                else:
                    hmtx[gname] = (new_adv, lsb)
        elif is_cff:
            top_dict = font["CFF "].cff.topDictIndex[0]
            charstrings = top_dict.CharStrings
            for gname in font.getGlyphOrder():
                if gname == ".notdef" or gname not in charstrings:
                    continue
                adv, lsb = hmtx[gname]
                new_adv = max(100, int(round(adv * scale_x)) + tracking)
                bpen = BoundsPen(glyph_set)
                t_bpen = TransformPen(bpen, matrix)
                glyph_set[gname].draw(t_bpen)
                if bpen.bounds is not None:
                    t2_pen = T2CharStringPen(new_adv, glyph_set)
                    t_pen = TransformPen(t2_pen, matrix)
                    glyph_set[gname].draw(t_pen)
                    charstrings[gname] = t2_pen.getCharString(private=top_dict.Private, globalSubrs=font["CFF "].cff.GlobalSubrs)
                    hmtx[gname] = (new_adv, int(round(bpen.bounds[0])))
                    transformed_count += 1
                else:
                    hmtx[gname] = (new_adv, lsb)

    # 3. Override / inject custom glyphs from a HanFont project (TTF & OTF/CFF)
    overridden: list[str] = []
    if override_project and (is_ttf or is_cff):
        best_cmap = dict(font.getBestCmap() or {})
        hmtx = font["hmtx"]
        scale_upm = upm / float(override_project.metadata.upm)

        for rec in override_project.glyphs.values():
            gname = best_cmap.get(rec.codepoint)
            if gname is None:
                gname = rec.glyph_name
                if gname not in font.getGlyphOrder():
                    order = list(font.getGlyphOrder())
                    order.append(gname)
                    font.setGlyphOrder(order)
                _register_cmap_codepoint(font, rec.codepoint, gname)
                best_cmap[rec.codepoint] = gname

            contours = glyph_to_upm_contours(override_project, rec)
            adv = max(100, int(round((rec.advance_width + override_project.style.tracking) * scale_upm)))

            if is_ttf:
                if rec.mode == "strokes":
                    contours = remove_contour_overlaps(contours, clockwise_outer=True)
                tt_pen = TTGlyphPen(None)
                t_pen = TransformPen(tt_pen, (scale_upm, 0, 0, scale_upm, 0, 0))
                cu2qu_pen = Cu2QuPen(t_pen, max_err=1.0, reverse_direction=False)
                _draw_contours_to_pen(contours, cu2qu_pen)
                font["glyf"][gname] = tt_pen.glyph()
                pending_advances[gname] = adv
            elif is_cff:
                if rec.mode == "strokes":
                    contours = remove_contour_overlaps(contours, clockwise_outer=False)
                else:
                    contours = [reverse_contour(c) for c in contours]
                top_dict = font["CFF "].cff.topDictIndex[0]
                t2_pen = T2CharStringPen(adv, None)
                t_pen = TransformPen(t2_pen, (scale_upm, 0, 0, scale_upm, 0, 0))
                _draw_contours_to_pen(contours, t_pen)
                cs = t2_pen.getCharString(private=top_dict.Private, globalSubrs=font["CFF "].cff.GlobalSubrs)
                if gname in top_dict.CharStrings:
                    top_dict.CharStrings[gname] = cs
                else:
                    if gname not in top_dict.charset:
                        top_dict.charset.append(gname)
                    idx = len(top_dict.CharStrings.charStringsIndex)
                    top_dict.CharStrings.charStringsIndex.append(cs)
                    top_dict.CharStrings.charStrings[gname] = idx
                bpen = BoundsPen(None)
                _draw_contours_to_pen(contours, TransformPen(bpen, (scale_upm, 0, 0, scale_upm, 0, 0)))
                lsb = int(round(bpen.bounds[0])) if bpen.bounds else 0
                hmtx[gname] = (adv, lsb)

            overridden.append(rec.char)

    # A composite can precede its components in glyph order. Measure only
    # after all transformations and overrides have installed their outlines.
    if pending_advances:
        glyf_table = font["glyf"]
        for gname, adv in pending_advances.items():
            glyph = glyf_table[gname]
            glyph.recalcBounds(glyf_table)
            font["hmtx"][gname] = (adv, glyph.xMin if glyph.numberOfContours else 0)

    # 4. Update family name if requested
    if family_name and "name" in font:
        name_table = font["name"]
        ps_name = "".join(c for c in family_name if c.isalnum()) or "HanFontDerived"
        for nid, val in [(1, family_name), (4, family_name), (6, ps_name), (16, family_name)]:
            name_table.setName(val, nid, 3, 1, 0x0409)
            name_table.setName(val, nid, 3, 1, 0x0804)

    dst = Path(out_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.suffix.lower() == ".woff2":
        font.flavor = "woff2"
    else:
        font.flavor = None
    font.save(str(dst))
    glyph_count = len(font.getGlyphOrder())
    font.close()

    return {
        "base_font": str(src.resolve()),
        "outline_format": "TTF/glyf" if is_ttf else ("OTF/CFF" if is_cff else "unknown"),
        "output_path": str(dst.resolve()),
        "bytes": dst.stat().st_size,
        "glyph_count": glyph_count,
        "transformed_glyphs": transformed_count,
        "overridden_chars": "".join(overridden),
    }
