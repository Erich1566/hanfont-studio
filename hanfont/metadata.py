"""Metadata written by the HanFont compiler and checked against a saved project."""
from __future__ import annotations

import re

from fontTools.misc.fixedTools import floatToFixedToFloat

from hanfont.project import FontMetadata
from hanfont.styles import FontStyle


def ps_name(meta: FontMetadata) -> str:
    family = re.sub(r"[^A-Za-z0-9]", "", meta.family_name) or "HanFont"
    style = re.sub(r"[^A-Za-z0-9]", "", meta.style_name) or "Regular"
    return f"{family}-{style}"[:63]


def font_revision(version: str) -> float:
    """Round decimal project versions to head's 16.16 precision.

    Keep legacy free-form labels in name IDs 3 and 5 with the old head default.
    """
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(version)):
        value = float(version)
        if value < 32768:
            rounded = floatToFixedToFloat(value, 16)
            if rounded < 32768:
                return rounded
    return 1.0


def name_records(meta: FontMetadata) -> dict[int, dict[int, str]]:
    """Windows Unicode names keyed by language and numeric name ID."""
    ps = ps_name(meta)
    return {
        0x0409: {
            0: meta.copyright, 1: meta.family_name, 2: meta.style_name,
            3: f"{meta.version};{ps}", 4: f"{meta.family_name} {meta.style_name}".strip(),
            5: f"Version {meta.version}", 6: ps, 9: meta.designer,
        },
        0x0804: {
            1: meta.family_name_zh, 2: meta.style_name,
            4: f"{meta.family_name_zh} {meta.style_name}".strip(), 16: meta.family_name_zh,
        },
    }


def _weight_class(v_weight: float) -> int:
    if v_weight < 52.0:
        return 300
    if v_weight < 78.0:
        return 400
    if v_weight < 96.0:
        return 500
    if v_weight < 114.0:
        return 600
    return 700


def os2_fields(meta: FontMetadata, style: FontStyle) -> dict[str, int]:
    return dict(
        version=4,
        sTypoAscender=meta.ascender,
        sTypoDescender=meta.descender,
        sTypoLineGap=0,
        usWinAscent=meta.ascender,
        usWinDescent=abs(meta.descender),
        usWeightClass=_weight_class(style.v_weight),
        fsSelection=(1 << 6) | (1 << 7),  # REGULAR | USE_TYPO_METRICS
        ulCodePageRange1=(1 << 0) | (1 << 18),  # Latin 1 | Chinese Simplified (GBK)
    )
