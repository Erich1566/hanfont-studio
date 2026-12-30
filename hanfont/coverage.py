"""UTF-8 target inventories for typesetting. No script or variant folding."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path


def read_inventory(path: Path | str) -> tuple[Counter, str]:
    raw = Path(path).read_bytes()
    counts = Counter(c for c in raw.decode("utf-8-sig") if not c.isspace())
    if not counts:
        raise ValueError(f"Empty character inventory: {path}")
    for c in counts:
        if 0xFE00 <= ord(c) <= 0xFE0F or 0xE0100 <= ord(c) <= 0xE01EF:
            raise ValueError(f"Variation sequences require separate review (U+{ord(c):04X} in {path}). "
                             "Supply single codepoints.")
    return counts, sha256(raw).hexdigest()


def coverage_report(font_path, cmap, charset_path):
    counts, digest = read_inventory(charset_path)
    missing = [
        {"char": c, "codepoint": f"U+{ord(c):04X}", "occurrences": n}
        for c, n in counts.items() if cmap.get(ord(c)) in (None, ".notdef")
    ]
    return {
        "schema": "hanfont.coverage.v1",
        "font_sha256": file_sha256(Path(font_path)),
        "target_sha256": digest,
        "required": len(counts),
        "mapped": len(counts) - len(missing),
        "complete": not missing,
        "missing": missing,
    }


def file_sha256(path: Path) -> str:
    font_hash = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            font_hash.update(chunk)
    return font_hash.hexdigest()
