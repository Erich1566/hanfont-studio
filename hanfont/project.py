"""Font project persistence, metadata, atomic storage, and glyph records."""

from __future__ import annotations

import json
import os
import threading
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from hanfont.styles import FontStyle, get_preset


def _atomic_write_text(path: Path, text: str) -> None:
    """Write text atomically via a sibling temp file + os.replace()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


@dataclass
class FontMetadata:
    family_name: str = "HanFont Song"
    family_name_zh: str = "汉造宋体"
    style_name: str = "Regular"
    version: str = "1.000"
    designer: str = "HanFont Studio"
    copyright: str = "Created with HanFont Studio"
    upm: int = 1000
    ascender: int = 880
    descender: int = -120
    default_advance: int = 1000

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FontMetadata":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class GlyphRecord:
    """Single glyph stored either as parametric strokes or raw SVG paths."""

    char: str
    codepoint: int
    advance_width: int = 1000
    mode: str = "strokes"  # "strokes" | "svg"
    strokes: List[Dict[str, Any]] = field(default_factory=list)
    svg_paths: List[str] = field(default_factory=list)
    svg_viewbox: List[float] = field(default_factory=lambda: [0.0, 0.0, 1000.0, 1000.0])
    tags: List[str] = field(default_factory=list)

    @property
    def glyph_name(self) -> str:
        if self.codepoint < 0x10000:
            return f"uni{self.codepoint:04X}"
        return f"u{self.codepoint:X}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "char": self.char,
            "codepoint": self.codepoint,
            "unicode": f"U+{self.codepoint:04X}",
            "glyph_name": self.glyph_name,
            "advance_width": self.advance_width,
            "mode": self.mode,
            "strokes": self.strokes,
            "svg_paths": self.svg_paths,
            "svg_viewbox": self.svg_viewbox,
            "tags": self.tags,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GlyphRecord":
        ch = data["char"]
        cp = int(data.get("codepoint", ord(ch)))
        return cls(
            char=ch,
            codepoint=cp,
            advance_width=int(data.get("advance_width", 1000)),
            mode=data.get("mode", "strokes"),
            strokes=list(data.get("strokes", [])),
            svg_paths=list(data.get("svg_paths", [])),
            svg_viewbox=list(data.get("svg_viewbox", [0.0, 0.0, 1000.0, 1000.0])),
            tags=list(data.get("tags", [])),
        )


class FontProject:
    """Directory-backed Chinese font design project with atomic writes & thread safety."""

    PROJECT_FILE = "project.json"
    STYLE_TEMPLATE_FILE = "style_template.json"
    GLYPHS_DIR = "glyphs"
    BUILD_DIR = "dist"

    def __init__(
        self,
        root: Path,
        metadata: FontMetadata,
        style: FontStyle,
        glyphs: Optional[Dict[str, GlyphRecord]] = None,
        style_template: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.root = Path(root)
        self.metadata = metadata
        self.style = style
        self.glyphs: Dict[str, GlyphRecord] = glyphs or {}
        self.style_template: Optional[Dict[str, Any]] = style_template
        self._saved_template: Optional[Dict[str, Any]] = None
        self._lock = threading.RLock()

    @classmethod
    def create(
        cls,
        root: Path | str,
        family_name: str = "HanFont Song",
        family_name_zh: str = "汉造宋体",
        preset: str = "songti",
        designer: str = "HanFont Studio",
    ) -> "FontProject":
        root_path = Path(root)
        root_path.mkdir(parents=True, exist_ok=True)
        (root_path / cls.GLYPHS_DIR).mkdir(exist_ok=True)
        (root_path / cls.BUILD_DIR).mkdir(exist_ok=True)
        meta = FontMetadata(
            family_name=family_name,
            family_name_zh=family_name_zh,
            designer=designer,
        )
        style = get_preset(preset)
        proj = cls(root_path, meta, style, {})
        proj.save()
        return proj

    @classmethod
    def load(cls, root: Path | str) -> "FontProject":
        root_path = Path(root)
        proj_file = root_path / cls.PROJECT_FILE
        if not proj_file.exists():
            raise FileNotFoundError(f"Not a HanFont project (missing {proj_file})")
        raw = json.loads(proj_file.read_text(encoding="utf-8"))
        meta = FontMetadata.from_dict(raw.get("metadata", {}))
        style = FontStyle.from_dict(raw.get("style", {}))

        style_tpl: Optional[Dict[str, Any]] = None
        st_file = root_path / cls.STYLE_TEMPLATE_FILE
        if st_file.exists():
            try:
                loaded_tpl = json.loads(st_file.read_text(encoding="utf-8"))
                if isinstance(loaded_tpl, dict):
                    style_tpl = loaded_tpl
            except (json.JSONDecodeError, OSError):
                style_tpl = None

        glyphs: Dict[str, GlyphRecord] = {}
        glyphs_dir = root_path / cls.GLYPHS_DIR
        if glyphs_dir.exists():
            for gf in sorted(glyphs_dir.glob("*.json")):
                if gf.name.startswith("."):
                    continue
                gdata = json.loads(gf.read_text(encoding="utf-8"))
                rec = GlyphRecord.from_dict(gdata)
                glyphs[rec.char] = rec
        project = cls(root_path, meta, style, glyphs, style_template=style_tpl)
        project._saved_template = deepcopy(style_tpl)
        return project

    def save(self) -> None:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / self.GLYPHS_DIR).mkdir(exist_ok=True)
            (self.root / self.BUILD_DIR).mkdir(exist_ok=True)
            # Keep a snapshot so edits to nested width profiles are also detected.
            st_file = self.root / self.STYLE_TEMPLATE_FILE
            if self.style_template is not None:
                if self.style_template != self._saved_template or not st_file.exists():
                    _atomic_write_text(st_file, json.dumps(self.style_template, ensure_ascii=False, indent=2))
                    self._saved_template = deepcopy(self.style_template)
            elif self._saved_template is not None:
                st_file.unlink(missing_ok=True)
                self._saved_template = None
            payload = {
                "schema_version": "2.0",
                "metadata": self.metadata.to_dict(),
                "style": self.style.to_dict(),
                "glyph_count": len(self.glyphs),
                "has_style_template": self.style_template is not None,
            }
            _atomic_write_text(
                self.root / self.PROJECT_FILE,
                json.dumps(payload, ensure_ascii=False, indent=2),
            )

    def set_style_template(self, template: Optional[Dict[str, Any]]) -> None:
        with self._lock:
            self.style_template = template
            if template is None and self._saved_template is None:
                # An unreadable template may have been ignored during load.
                (self.root / self.STYLE_TEMPLATE_FILE).unlink(missing_ok=True)
            self.save()

    def glyph_file(self, codepoint: int) -> Path:
        return self.root / self.GLYPHS_DIR / f"U+{codepoint:04X}.json"

    def put_glyph(self, record: GlyphRecord) -> GlyphRecord:
        with self._lock:
            self.glyphs[record.char] = record
            (self.root / self.GLYPHS_DIR).mkdir(exist_ok=True)
            _atomic_write_text(
                self.glyph_file(record.codepoint),
                json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
            )
            self.save()
            return record

    def put_glyphs(self, records: Iterable[GlyphRecord]) -> int:
        """Batch-write multiple glyphs and update project.json once."""
        with self._lock:
            (self.root / self.GLYPHS_DIR).mkdir(exist_ok=True)
            count = 0
            for record in records:
                self.glyphs[record.char] = record
                _atomic_write_text(
                    self.glyph_file(record.codepoint),
                    json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
                )
                count += 1
            if count > 0:
                self.save()
            return count

    def delete_glyph(self, char: str) -> bool:
        with self._lock:
            rec = self.glyphs.pop(char, None)
            if rec is None:
                return False
            gf = self.glyph_file(rec.codepoint)
            if gf.exists():
                gf.unlink()
            self.save()
            return True

    def summary(self) -> Dict[str, Any]:
        cjk_count = sum(
            1 for rec in self.glyphs.values()
            if 0x4E00 <= rec.codepoint <= 0x9FFF or 0x3400 <= rec.codepoint <= 0x4DBF
        )
        return {
            "project_dir": str(self.root.resolve()),
            "metadata": self.metadata.to_dict(),
            "style": self.style.to_dict(),
            "has_style_template": self.style_template is not None,
            "glyph_count": len(self.glyphs),
            "cjk_glyph_count": cjk_count,
            "chars": "".join(
                rec.char for rec in sorted(self.glyphs.values(), key=lambda r: r.codepoint)
            ),
        }
