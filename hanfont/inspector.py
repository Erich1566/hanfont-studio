"""Inspect any compiled .ttf, .otf, or .woff2 font file."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from fontTools.ttLib import TTFont


def inspect_font(font_path: Path | str) -> Dict[str, Any]:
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

        head = font["head"]
        hhea = font["hhea"]
        return {
            "path": str(p.resolve()),
            "bytes": p.stat().st_size,
            "flavor": font.flavor or ("otf" if "CFF " in font or "CFF2" in font else "ttf"),
            "tables": sorted(font.keys()),
            "glyph_count": len(font.getGlyphOrder()),
            "mapped_codepoints": len(best_cmap),
            "cjk_codepoints": len(cjk_cps),
            "sample_cjk": "".join(chr(cp) for cp in sorted(cjk_cps)[:40]),
            "metrics": {
                "upm": head.unitsPerEm,
                "ascender": hhea.ascent,
                "descender": hhea.descent,
                "xMin": head.xMin,
                "yMin": head.yMin,
                "xMax": head.xMax,
                "yMax": head.yMax,
            },
            "names": names,
        }
