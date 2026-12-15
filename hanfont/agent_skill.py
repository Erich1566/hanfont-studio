"""Embedded Agent Skill (AGENT_SKILL.md) access for source runs and frozen exe.

The skill guide is bundled into the PyInstaller exe via `hanfont.spec` datas;
at runtime we locate it either in the package directory or in `sys._MEIPASS`.
Agents can then install it to a visible directory with
`hanfont skill install <dir>` and read it with `hanfont skill print`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

SKILL_FILENAME = "AGENT_SKILL.md"

# Files bundled with the exe that carry agent-facing knowledge.
_SKILL_FILES = (SKILL_FILENAME, "README.md")


def _candidate_dirs() -> List[Path]:
    cands: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cands.append(Path(meipass))
    pkg_dir = Path(__file__).parent
    cands.append(pkg_dir / "skills")  # hanfont/skills/AGENT_SKILL.md (wheel layout)
    cands.append(pkg_dir)          # hanfont/AGENT_SKILL.md (pip install layout)
    cands.append(pkg_dir.parent)   # repo root AGENT_SKILL.md (source layout)
    return cands


def _locate(name: str) -> Path | None:
    for d in _candidate_dirs():
        p = d / name
        if p.exists():
            return p
    return None


def skill_available() -> bool:
    return _locate(SKILL_FILENAME) is not None


def skill_manifest() -> Dict[str, Any]:
    files: List[Dict[str, Any]] = []
    for name in _SKILL_FILES:
        p = _locate(name)
        if p is None:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        files.append(
            {
                "name": name,
                "bytes": p.stat().st_size,
                "lines": text.count("\n") + 1,
                "sha256_first8": __import__("hashlib").sha256(text.encode("utf-8")).hexdigest()[:8],
            }
        )
    return {
        "skill_name": "hanfont-agent-skill",
        "version": __import__("hanfont", fromlist=["__version__"]).__version__,
        "available": bool(files),
        "files": files,
        "install_usage": "hanfont skill install <dest_dir>",
        "print_usage": "hanfont skill print",
    }


def skill_text() -> str:
    p = _locate(SKILL_FILENAME)
    if p is None:
        raise FileNotFoundError(
            "AGENT_SKILL.md not bundled (run from source repo root, or reinstall the exe)"
        )
    return p.read_text(encoding="utf-8")


def install_skill(dest_dir: Path | str) -> Dict[str, Any]:
    """Write the embedded skill files to a visible directory for agent use."""
    dest = Path(dest_dir).expanduser().resolve()
    dest.mkdir(parents=True, exist_ok=True)
    written: List[str] = []
    for name in _SKILL_FILES:
        p = _locate(name)
        if p is None:
            continue
        (dest / name).write_bytes(p.read_bytes())
        written.append(name)
    if not written:
        raise FileNotFoundError("No embedded skill files found in this build")
    manifest = skill_manifest()
    manifest["installed_to"] = str(dest)
    manifest["written"] = written
    return manifest
