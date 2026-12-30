"""Rebuild the baseline and current trial in one environment. Run as python -m tools.proof."""
from __future__ import annotations

import argparse
import json
import os
import platform
from importlib.metadata import version
from pathlib import Path

from PIL import features

from hanfont.audit import AuditConfig, audit_font
from hanfont.compiler import compile_project
from hanfont.compose import RECIPES, compose
from hanfont.inspector import inspect_font
from hanfont.project import FontMetadata, FontProject, GlyphRecord
from hanfont.styles import STYLE_PRESETS, get_preset
from tools.quality import CLEARANCE, component_gap, hook_projections, raster_mismatches
from tools.sheets import render_sheets

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "tests/fixtures/4bb8db6.jsonl"


def baseline():
    glyphs = {}
    for line in BASE.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        char = row["char"]
        glyphs[char] = GlyphRecord(char, ord(char), strokes=row["strokes"],
                                   tags=["cjk", "composed", row["ids"]])
    if {c: g.tags[-1] for c, g in glyphs.items()} != RECIPES or len(glyphs) != 100:
        raise ValueError("Expected exactly the 100 baseline recipes")
    return glyphs


def measure(project, ttf, target):
    report = audit_font(ttf, AuditConfig(render_limit=len(RECIPES)))
    coverage = inspect_font(ttf, target)["coverage"]
    gaps = {c: component_gap(project.glyphs[c], project.style) for c in RECIPES}
    checks = report["checks"]
    complete = coverage["complete"] and all(
        v["status"] == "pass" and v["checked"] == len(RECIPES) for v in checks.values())
    result = dict(complete=complete, coverage=coverage, audit=report,
                  min_gap=round(min(gaps.values()), 3),
                  touching="".join(c for c, gap in gaps.items() if gap == 0),
                  below_threshold={c: round(g, 3) for c, g in gaps.items() if g < CLEARANCE})
    result["raster_mismatches"] = {str(n): raster_mismatches(ttf, n) for n in (24, 48, 96)}
    if project.style.preset == "songti":
        result["hook_px"] = {str(n): hook_projections(ttf, n) for n in (24, 48, 96)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "build/proof")
    parser.add_argument("--label-font", type=Path,
                        default=Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    parser.add_argument("--label-index", type=int, default=2, help="SC face in the Noto collection")
    args = parser.parse_args()
    os.environ["SOURCE_DATE_EPOCH"] = "1700000000"
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    target = ROOT / "examples/trial100.txt"
    if "".join(target.read_text(encoding="utf-8").split()) != "".join(RECIPES):
        raise ValueError("Trial inventory and recipes disagree")
    env = {pkg: version(pkg) for pkg in ("shapely", "Pillow", "fonttools")}
    env.update(python=platform.python_version(), freetype=features.version("freetype2"),
               SOURCE_DATE_EPOCH=os.environ["SOURCE_DATE_EPOCH"])
    try:
        import pathops
    except ImportError:
        pass
    else:
        env["pathops"] = pathops.__version__
    result = dict(environment=env, threshold=CLEARANCE, before={}, after={})
    fonts = {}
    passed = True
    for phase, glyphs in (("before", baseline()), ("after", {c: compose(c) for c in RECIPES})):
        for preset in STYLE_PRESETS:
            metadata = FontMetadata(family_name=f"HanZaoTrial{preset.title()}{phase.title()}",
                                    family_name_zh=f"汉造试拼 {preset} {phase}")
            project = FontProject(out, metadata, get_preset(preset), glyphs)
            ttf = compile_project(project, ["ttf"], out_dir=out / "fonts")["outputs"]["ttf"]["path"]
            fonts[phase, preset] = ttf
            data = measure(project, ttf, target)
            result[phase][preset] = data
            mismatches = {size: len(issues) for size, issues in data["raster_mismatches"].items()}
            print(phase, preset, "coverage + audit:", data["complete"], "min gap:", data["min_gap"],
                  "raster mismatches by px:", mismatches)
            if phase == "after" and (not data["complete"] or data["below_threshold"]
                                     or data["raster_mismatches"]["96"]):
                passed = False
    (out / "metrics.json").write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    if args.label_font.is_file():
        render_sheets(out, fonts, args.label_font, args.label_index)
    else:
        print("Metrics and fonts only. Supply --label-font and --label-index for captioned PNGs.")
    if not passed:
        raise SystemExit("Review failed checks in metrics.json")


if __name__ == "__main__":
    main()
