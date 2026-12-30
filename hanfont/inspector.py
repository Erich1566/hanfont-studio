"""Inspect any compiled .ttf, .otf, or .woff2 font file."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fontTools.misc.timeTools import epoch_diff
from fontTools.ttLib import TTFont

from hanfont.coverage import coverage_report, file_sha256
from hanfont.metadata import font_revision, name_records, os2_fields
from hanfont.project import FontProject


def _check_metadata(font, project_dir):
    """Compare saved settings with the encoded fields, including the exact Windows locale."""
    meta, style = FontProject.load_settings(project_dir)
    issues = []

    def compare(table, field, expected, actual, **location):
        if expected != actual:
            issues.append(dict(table=table, field=field, expected=expected, actual=actual, **location))

    if "name" not in font:
        compare("name", "table", "present", None)
    else:
        for lang, records in name_records(meta).items():
            for name_id, expected in records.items():
                rec = font["name"].getName(name_id, 3, 1, lang)
                try:
                    actual = rec.toUnicode() if rec is not None else None
                except UnicodeError:
                    actual = None
                compare("name", f"id{name_id}_lang{lang:#06x}", expected, actual,
                        name_id=name_id, language=f"{lang:#06x}")

    tables = {
        "head": dict(unitsPerEm=meta.upm, fontRevision=font_revision(meta.version)),
        "hhea": dict(ascent=meta.ascender, descent=meta.descender),
        "OS/2": os2_fields(meta, style),
    }
    for table, fields in tables.items():
        if table not in font:
            compare(table, "table", "present", None)
            continue
        for field, expected in fields.items():
            compare(table, field, expected, getattr(font[table], field, None))
    return dict(project=str(Path(project_dir).resolve()), passed=not issues, issues=issues)


def inspect_font(font_path: Path | str, charset_path: Path | str | None = None, *,
                 check_metadata: Path | str | None = None) -> Dict[str, Any]:
    """Return structured metadata, table list, metrics, and CJK coverage."""
    p = Path(font_path)
    if not p.exists():
        raise FileNotFoundError(f"Font file not found: {p}")

    with TTFont(str(p)) as font:
        best_cmap = font.getBestCmap() or {}
        cjk_cps = [
            cp for cp in best_cmap.keys()
            if (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0x20000 <= cp <= 0x2A6DF)
        ]

        names: Dict[str, str] = {}
        if "name" in font:
            for rec in font["name"].names:
                try:
                    val = rec.toUnicode()
                except Exception:
                    continue
                key = f"id{rec.nameID}_lang{rec.langID:#06x}"
                if key not in names:
                    names[key] = val

        # Let the metadata comparison identify missing tables on readable fonts.
        head = font.get("head") if check_metadata is not None else font["head"]
        hhea = font.get("hhea") if check_metadata is not None else font["hhea"]
        result = {
            "path": str(p.resolve()),
            "bytes": p.stat().st_size,
            "flavor": font.flavor or ("otf" if "CFF " in font or "CFF2" in font else "ttf"),
            "tables": sorted(font.keys()),
            "glyph_count": len(font.getGlyphOrder()),
            "mapped_codepoints": len(best_cmap),
            "cjk_codepoints": len(cjk_cps),
            "sample_cjk": "".join(chr(cp) for cp in sorted(cjk_cps)[:40]),
            "head": None if head is None else {
                "fontRevision": head.fontRevision,
                "created_unix": head.created + epoch_diff,
                "modified_unix": head.modified + epoch_diff,
            },
            "metrics": {
                "upm": getattr(head, "unitsPerEm", None),
                "ascender": getattr(hhea, "ascent", None),
                "descender": getattr(hhea, "descent", None),
                **{field: getattr(head, field, None) for field in ("xMin", "yMin", "xMax", "yMax")},
            },
            "names": names,
        }
        if "OS/2" in font:
            result["os2"] = {field: getattr(font["OS/2"], field, None) for field in (
                "version", "usWeightClass", "usWidthClass", "fsSelection", "fsType",
                "sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent",
                "usWinDescent", "ulCodePageRange1", "ulCodePageRange2",
            )}
        if check_metadata is not None:
            result["metadata"] = _check_metadata(font, check_metadata)
        if charset_path is not None:
            result["coverage"] = coverage_report(p, best_cmap, charset_path)
            result["font_sha256"] = result["coverage"]["font_sha256"]
        else:
            result["font_sha256"] = file_sha256(p)
        return result
