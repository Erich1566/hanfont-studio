"""Agent-first CLI for HanFont (汉造字) Chinese Font Design System."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from hanfont import __version__
from hanfont.agent_skill import install_skill, skill_manifest, skill_text
from hanfont.compiler import MissingGlyphsError, compile_project
from hanfont.coverage import read_inventory
from hanfont.derive import derive_font
from hanfont.inspector import inspect_font
from hanfont.library import get_starter_glyphs, list_starter_chars
from hanfont.preview import glyph_to_svg_path_design, render_specimen_png, render_specimen_svg
from hanfont.project import FontProject, GlyphRecord
from hanfont.audit import AuditConfig, AuditGlyphError, audit_font
from hanfont.stroke_templates import (
    apply_template_to_glyph,
    delete_user_template,
    find_template,
    list_templates,
    save_user_template,
)
from hanfont.strokes import STROKE_DISPATCH
from hanfont.styles import STYLE_PRESETS, FontStyle, get_preset
from hanfont.svg_import import load_svg_file, parse_viewbox


def render_pdf_page(*args, **kwargs):
    # Pillow is optional for inspect, including the rendering probe.
    from hanfont.sources import render_pdf_page as render
    return render(*args, **kwargs)


def trace_glyphs_from_image_detailed(*args, **kwargs):
    # Keep OpenCV out of metadata and outline-only commands.
    from hanfont.vision import trace_glyphs_from_image_detailed as trace
    return trace(*args, **kwargs)


def _inspection_summary(result, strict, render_all):
    report = result["audit"]
    checks = report["checks"]
    eligible = result["mapped_codepoints"] - report["exempt"]
    failed = [name for name, check in checks.items() if check["status"] == "fail"]
    render = checks["render"]
    if render_all and "render" not in failed and (
            render["status"] != "pass" or render["checked"] != eligible):
        failed.append("render")
    if "coverage" in result and not result["coverage"]["complete"]:
        failed.append("coverage")
    if "metadata" in result and not result["metadata"]["passed"]:
        failed.append("metadata")
    return dict(strict=strict, render_all=render_all, eligible=eligible,
                passed=not failed, failed_checks=failed)


def _print_audit(report, summary):
    status = "PASS" if summary["passed"] else "FAIL"
    if summary["strict"]:
        print("Strict inspection", status)
    else:
        print("Font audit", status, "(report only)")
    if summary["failed_checks"]:
        print("  Failed checks:", ", ".join(summary["failed_checks"]))
    if summary["render_all"]:
        print(f"  Full rendering requested for {summary['eligible']} eligible codepoints")
    for name, check in report["checks"].items():
        print(f"  {name}  {check['status']}  {check['count']}/{check['checked']} flagged")
        if "reason" in check:
            print("    ", check["reason"])
        if name == "gray":
            stats = check["overall"]
            print(f"     mean ink={stats['mean']}  CV={stats['cv']}")
        for issue in check["issues"][:3]:
            print("    ", issue["codepoint"], issue["char"], ", ".join(issue["reasons"]))
        if check["count"] > 3:
            print(f"     {check['count'] - 3} more flagged")


def _parse_crop_arg(crop_str: Optional[str]) -> Optional[List[int]]:
    if not crop_str:
        return None
    parts = [int(round(float(x.strip()))) for x in crop_str.split(",") if x.strip()]
    if len(parts) != 4:
        raise ValueError("--crop must be 4 comma-separated numbers: x,y,w,h")
    return parts


def _parse_boxes_arg(boxes_json: Optional[str]) -> Optional[List[List[int]]]:
    if not boxes_json:
        return None
    raw = json.loads(boxes_json)
    if not isinstance(raw, list) or not all(isinstance(b, list) and len(b) == 4 for b in raw):
        raise ValueError("--boxes-json must be a JSON array of [x, y, w, h] boxes")
    return [[int(round(float(v))) for v in b] for b in raw]


def _parse_columns_arg(cols_str: Optional[str]) -> Optional[List[int]]:
    if not cols_str:
        return None
    cols = [int(x.strip()) for x in cols_str.split(",") if x.strip()]
    if not cols:
        raise ValueError("--columns must be comma-separated 1-based column indices, e.g. 1 or 1,2")
    return cols

def _emit(payload: Dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if not payload.get("ok"):
        err = payload.get("error", {})
        print(f"Error [{err.get('code', 'ERROR')}]: {err.get('message', '')}", file=sys.stderr)
        return
    print(json.dumps(payload.get("data", payload), ensure_ascii=False, indent=2))


def _compose_batch(proj, args, as_json):
    from hanfont.compose import RECIPES, plan_composition

    if args.charset is not None:
        counts, digest = read_inventory(args.charset)
    else:
        counts = Counter(RECIPES.keys() if args.chars is None else args.chars)
        if not counts:
            raise ValueError("Supply at least one character with --chars or omit it for all recipes")
        digest = None
    records, data = plan_composition(counts, proj.glyphs)
    blocked = not data["complete"] and not (args.dry_run or args.allow_partial)
    added = ""
    if records and not blocked and not args.dry_run:
        proj.put_glyphs(records)
        added = data["planned_chars"]
    data.update(target_sha256=digest, dry_run=args.dry_run, added_chars=added,
                added_count=len(added), total_glyphs=len(proj.glyphs))
    payload = dict(ok=not blocked, command="glyph.compose", data=data)
    if blocked:
        first = data["failures"][0]
        payload["error"] = dict(code="IncompleteComposition", message=(
            f"No writes: {len(data['failures'])} unresolved targets. "
            f"{first['codepoint']} {first['message']}. Review with --dry-run "
            "or use --allow-partial to add only successful glyphs."))
    if as_json or blocked or not (args.charset or args.dry_run or args.allow_partial):
        _emit(payload, as_json)
    else:
        failures = data["failures"]
        print(f"Targets {data['required']} | existing {data['skipped_count']} | "
              f"composable {data['planned_count']} | unresolved {len(failures)} | added {len(added)}")
        for item in failures[:5]:
            print(f"  {item['codepoint']} {item['char']} × {item['occurrences']}  {item['message']}")
        if len(failures) > 5:
            print(f"  {len(failures) - 5} more. Use hanfont --json glyph compose for all failures.")
    return int(blocked)


def _agent_schema() -> Dict[str, Any]:
    """Return machine-readable CLI schema for AI agent tool discovery."""
    return {
        "name": "hanfont",
        "version": __version__,
        "description": "Local intelligent Chinese font design system with image-to-master extraction, vector tracing, interactive stroke dragging Web Studio, and TTF/OTF/WOFF2 JSON CLI.",
        "global_flags": ["--json (emit structured {ok, command, data|error} JSON to stdout)"],
        "style_presets": {k: v["label_zh"] for k, v in STYLE_PRESETS.items()},
        "stroke_types": sorted(STROKE_DISPATCH.keys()),
        "starter_chars": list_starter_chars(),
        "commands": [
            {
                "name": "init",
                "usage": "hanfont --json init <project_dir> --name <en> --zh-name <zh> --preset <songti|heiti|yuanti|fangsong|kaishu|diaoban> [--seed]",
                "description": "Create a project with optional starter glyphs. Refuses existing project settings, templates or glyph files.",
            },
            {
                "name": "info",
                "usage": "hanfont --json info <project_dir>",
                "description": "Return project metadata, active style parameters, and glyph inventory.",
            },
            {
                "name": "master from-image",
                "usage": "hanfont --json master from-image <project_dir> --image sample.png [--expected-chars N] [--dry-run]",
                "description": "Analyze a Chinese text/calligraphy image to automatically infer typography master parameters (stroke weights, contrast, serif, corner roundness, tilt, slant, face ratio, center of gravity) and apply them as the project master.",
            },
            {
                "name": "style preset",
                "usage": "hanfont --json style preset <project_dir> <preset_name>",
                "description": "Apply a built-in Chinese typography preset (songti, heiti, yuanti, fangsong, kaishu, diaoban).",
            },
            {
                "name": "style set",
                "usage": "hanfont --json style set <project_dir> --h-weight 42 --v-weight 98 --serif-size 60 ...",
                "description": "Update one or more parametric typography tokens.",
            },
            {
                "name": "glyph add",
                "usage": "hanfont --json glyph add <project_dir> --char 中 --strokes-json '[{\"type\":\"heng\",...}]' [--strokes-file file.json]",
                "description": "Create or update a Chinese glyph using parametric stroke primitives.",
            },
            {
                "name": "glyph add-svg",
                "usage": "hanfont --json glyph add-svg <project_dir> --char 龙 (--svg-file glyph.svg | --svg-path 'M ... Z')",
                "description": "Import a custom glyph from an SVG file or raw SVG path string.",
            },
            {
                "name": "glyph from-image",
                "usage": "hanfont --json glyph from-image <project_dir> --image chars.png --chars '龙凤' [--simplify 2.4] [--smooth 0.22]",
                "description": "Segment and trace Chinese character(s) from an image into smooth cubic Bézier vector glyphs in the project.",
            },
            {
                "name": "glyph compose",
                "usage": "hanfont --json glyph compose <project_dir> [--chars 休宋湖意回 | --charset FILE] [--dry-run | --allow-partial]",
                "description": "Plan or add missing editable glyphs from 100 local recipes. Unresolved targets block writes and exit 1 by default. Check data.complete and data.failures even on success.",
            },
            {
                "name": "glyph list|get|delete|seed",
                "usage": "hanfont --json glyph list <project_dir>",
                "description": "List, inspect, delete, or seed starter Chinese glyphs.",
            },
            {
                "name": "build",
                "usage": "hanfont --json build <project_dir> [--formats ttf,otf,woff2] [--out dist_dir] [--stem NAME] [--charset FILE]",
                "description": "Compile TTF, OTF and WOFF2 with SOURCE_DATE_EPOCH (default 0) and report each file's SHA-256. Use --stem for the filename only and --out for directories. Reject conflicting codepoints, empty visible glyphs and missing --charset targets before exporting.",
            },
            {
                "name": "preview",
                "usage": "hanfont --json preview <project_dir> --text '汉字造字设计' --out specimen.svg [--png specimen.png] [--no-grid]",
                "description": "Render an SVG specimen sheet (with optional 米字格 grid) and optional Pillow TTF-verified PNG.",
            },
            {
                "name": "derive",
                "usage": "hanfont --json derive --base base.ttf --out custom.ttf [--text '...'] [--project proj_dir] [--scale-x 0.94] [--slant 5]",
                "description": "Subset, parametrically transform, and override glyphs on any existing CJK TTF/OTF font.",
            },
            {
                "name": "inspect",
                "usage": "hanfont --json inspect <font_file> [--audit] [--strict] [--charset FILE] [--check-metadata PROJECT] [--render-all] [--min-contour-area EM2] [--max-gray-cv CV]",
                "description": "Inspect TTF/OTF/WOFF2 tables, metrics, names, CJK coverage and SHA-256. Audit with --audit or --render-all. --charset checks non-whitespace UTF-8 codepoints. --check-metadata compares name, head, hhea and OS/2 against project.json. --strict implies audit and exits 1 on failed checks, missing targets, metadata mismatches or unavailable requested full rendering. See data.summary.failed_checks.",
            },
            {
                "name": "serve",
                "usage": "hanfont serve <project_dir> [--port 8765]",
                "description": "Launch the local interactive Chinese Font Design Studio (supports stroke dragging & image-to-master).",
            },
            {
                "name": "template list|show|save|delete|apply",
                "usage": (
                    "hanfont --json template list [project_dir] | "
                    "hanfont --json template show <project_dir> --key na | "
                    "hanfont --json template save <project_dir> --key my-na --from-glyph 永 --stroke-index 6 | "
                    "hanfont --json template apply <project_dir> --key na --char 永 --stroke-index 6 | "
                    "hanfont --json template apply <project_dir> --key heng --char 王 --all-type | "
                    "hanfont --json template apply <project_dir> --key heng --apply-all-glyphs --all-type"
                ),
                "description": (
                    "Basic-stroke skeleton templates (13 builtin: heng/shu/pie/na/dian/ti/hengzhe/shuzhe/"
                    "shugou/henggou/hengzhegou/shuwangou/xiegou with full gesture nodes c0/c1/c2/foot/shoulder/hook). "
                    "Save tuned strokes as user templates, then apply to replace one stroke, unify every stroke "
                    "of the same type (统一调整), or font-wide via --apply-all-glyphs."
                ),
            },
            {
                "name": "pdf info|render|detect|extract-chars|extract-style",
                "usage": (
                    "hanfont --json pdf info <file.pdf> | "
                    "hanfont --json pdf detect <file.pdf> --page 1 --layout vertical_rtl --overlay-out overlay.png | "
                    "hanfont --json pdf extract-chars <project_dir> --pdf <file.pdf> --page 1 --columns 1,2 --chars '天地玄黄' --verify-out verify.png | "
                    "hanfont --json pdf extract-style <project_dir> --pdf <file.pdf> --page 1 --columns 1"
                ),
                "description": (
                    "Deterministic, column-first PDF character extraction & synchronous multi-char vectorization. "
                    "Eliminates ad-hoc cropping scripts: suppresses ancient-book rulers/borders, protects CJK radicals, "
                    "auto-expands border-touching strokes, and emits completeness diagnostics + verification sheets."
                ),
            },
            {
                "name": "web capture",
                "usage": "hanfont --json web capture <url> --out page.png [--width 1440] [--height 1080] [--full-page]",
                "description": "Capture a high-DPI PNG screenshot of a webpage for style extraction or multi-char vectorization.",
            },
            {
                "name": "skill install|print|manifest",
                "usage": (
                    "hanfont --json skill manifest | "
                    "hanfont skill install ~/.hanfont-skill | "
                    "hanfont skill print"
                ),
                "description": (
                    "Access the bundled Agent Skill guide (AGENT_SKILL.md). In the packaged exe the skill is "
                    "embedded inside hanfont.exe; `skill install` extracts it to a visible directory so agents "
                    "can read it, `skill print` dumps it to stdout."
                ),
            },
        ],
    }


class _CLIParseError(Exception):
    pass


class _JsonSafeArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise _CLIParseError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _JsonSafeArgumentParser(
        prog="hanfont",
        description="HanFont (汉造字) — Local Intelligent Chinese Font Design System & Agent CLI",
    )
    parser.add_argument("--json", action="store_true", help="Output structured JSON for AI agents")
    parser.add_argument("--version", action="version", version=f"hanfont {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # schema
    sub.add_parser("schema", help="Output machine-readable CLI & stroke schema for agents")

    # init
    p_init = sub.add_parser("init", help="Initialize a new Chinese font project")
    p_init.add_argument("project_dir", help="Directory without project.json, style_template.json or glyphs/*.json")
    p_init.add_argument("--name", default="HanFont Song", help="English font family name")
    p_init.add_argument("--zh-name", default="汉造宋体", help="Chinese font family name")
    p_init.add_argument("--preset", default="songti", choices=list(STYLE_PRESETS.keys()))
    p_init.add_argument("--designer", default="HanFont Studio")
    p_init.add_argument("--seed", action="store_true", help="Seed built-in starter Chinese glyphs")

    # info
    p_info = sub.add_parser("info", help="Show project summary and glyph list")
    p_info.add_argument("project_dir")

    # master (image-to-master)
    p_master = sub.add_parser("master", help="Configure font style master from reference text images")
    m_sub = p_master.add_subparsers(dest="master_cmd", required=True)
    p_m_img = m_sub.add_parser("from-image", help="Extract parametric font master from a Chinese text image")
    p_m_img.add_argument("project_dir")
    p_m_img.add_argument("--image", required=True, help="Path to reference Chinese text image (.png/.jpg/.webp)")
    p_m_img.add_argument("--expected-chars", type=int, help="Optional hint for number of characters in image")
    p_m_img.add_argument("--layout", default="auto", choices=["auto", "vertical_rtl", "vertical_ltr", "horizontal_ltr"])
    p_m_img.add_argument("--crop", help="Optional ROI box x,y,w,h")
    p_m_img.add_argument("--boxes-json", help="Optional explicit JSON array of [x,y,w,h] boxes")
    p_m_img.add_argument("--no-remove-rulers", action="store_true", help="Disable page border/ruler suppression")
    p_m_img.add_argument("--dry-run", action="store_true", help="Analyze image without saving to project")

    # style
    p_style = sub.add_parser("style", help="Inspect or update parametric font style")
    style_sub = p_style.add_subparsers(dest="style_cmd", required=True)

    p_st_get = style_sub.add_parser("get", help="Get active style parameters")
    p_st_get.add_argument("project_dir")

    p_st_pre = style_sub.add_parser("preset", help="Apply a named Chinese typography preset")
    p_st_pre.add_argument("project_dir")
    p_st_pre.add_argument("preset_name", choices=list(STYLE_PRESETS.keys()))

    p_st_set = style_sub.add_parser("set", help="Set individual parametric style tokens")
    p_st_set.add_argument("project_dir")
    p_st_set.add_argument("--h-weight", type=float)
    p_st_set.add_argument("--v-weight", type=float)
    p_st_set.add_argument("--serif-size", type=float)
    p_st_set.add_argument("--corner-radius", type=float)
    p_st_set.add_argument("--tilt-deg", type=float)
    p_st_set.add_argument("--slant-deg", type=float)
    p_st_set.add_argument("--face-ratio", type=float)
    p_st_set.add_argument("--center-of-gravity", type=float)
    p_st_set.add_argument("--contrast-taper", type=float)
    p_st_set.add_argument("--stroke-press", type=float)
    p_st_set.add_argument("--tracking", type=float)
    p_st_set.add_argument("--terminal-family", type=str)
    p_st_set.add_argument("--corner-family", type=str)
    p_st_set.add_argument("--hook-style", type=str)
    p_st_set.add_argument("--h-arch", type=float)
    p_st_set.add_argument("--v-bow", type=float)
    p_st_set.add_argument("--waist-thinning", type=float)
    p_st_set.add_argument("--center-tightness", type=float)
    p_st_set.add_argument("--aspect-ratio", type=float)
    p_st_set.add_argument("--shoulder-outset", type=float)
    p_st_set.add_argument("--density-compensation", type=float)
    p_st_set.add_argument("--xuanzhen-enabled", type=str)

    # glyph
    p_glyph = sub.add_parser("glyph", help="Manage glyphs (parametric strokes, SVG, or traced from image)")
    g_sub = p_glyph.add_subparsers(dest="glyph_cmd", required=True)

    p_gl = g_sub.add_parser("list", help="List glyphs in project")
    p_gl.add_argument("project_dir")

    p_gg = g_sub.add_parser("get", help="Get glyph definition and rendered SVG path")
    p_gg.add_argument("project_dir")
    p_gg.add_argument("--char", required=True)

    p_ga = g_sub.add_parser("add", help="Add or update a glyph from parametric stroke JSON")
    p_ga.add_argument("project_dir")
    p_ga.add_argument("--char", required=True)
    p_ga.add_argument("--strokes-json", help="JSON array of stroke objects")
    p_ga.add_argument("--strokes-file", help="Path to JSON file containing stroke array")
    p_ga.add_argument("--advance-width", type=int, default=1000)

    p_gsvg = g_sub.add_parser("add-svg", help="Add or update a glyph from an SVG file or path")
    p_gsvg.add_argument("project_dir")
    p_gsvg.add_argument("--char", required=True)
    p_gsvg.add_argument("--svg-file", help="Path to SVG file")
    p_gsvg.add_argument("--svg-path", help="Raw SVG path d string")
    p_gsvg.add_argument("--viewbox", default="0,0,1000,1000", help="x,y,w,h viewBox for --svg-path")
    p_gsvg.add_argument("--advance-width", type=int, default=1000)

    p_gimg = g_sub.add_parser("from-image", help="Segment and vectorize Chinese glyph(s) from an image")
    p_gimg.add_argument("project_dir")
    p_gimg.add_argument("--image", required=True, help="Path to character image (.png/.jpg/.webp)")
    p_gimg.add_argument("--chars", required=True, help="Character(s) shown in the image in reading order")
    p_gimg.add_argument("--simplify", type=float, default=1.6, help="Max cubic Bézier fitting error in UPM units (default 1.6; smaller=tighter, larger=smoother)")
    p_gimg.add_argument("--corner-angle", type=float, default=40.0, help="Corner preservation threshold in degrees (default 40.0)")
    p_gimg.add_argument("--smooth", type=float, default=0.22, help="Cubic Bézier smoothness (0..0.5, default 0.22)")
    p_gimg.add_argument("--layout", default="auto", choices=["auto", "vertical_rtl", "vertical_ltr", "horizontal_ltr"], help="Reading order (column-first recommended: vertical_rtl)")
    p_gimg.add_argument("--crop", help="Optional ROI box x,y,w,h")
    p_gimg.add_argument("--boxes-json", help="Optional explicit JSON array of [x,y,w,h] boxes")
    p_gimg.add_argument("--columns", help="Optional 1-based column indices to extract synchronously, e.g. 1 or 1,2")
    p_gimg.add_argument("--no-remove-rulers", action="store_true", help="Disable page border/ruler suppression")
    p_gimg.add_argument("--no-auto-expand", action="store_true", help="Disable border-touch stroke protection expansion")
    p_gimg.add_argument("--verify-out", help="Optional path to save a cropped-character verification contact sheet PNG")

    p_gd = g_sub.add_parser("delete", help="Delete a glyph")
    p_gd.add_argument("project_dir")
    p_gd.add_argument("--char", required=True)

    p_gs = g_sub.add_parser("seed", help="Seed built-in starter Chinese glyphs")
    p_gs.add_argument("project_dir")
    p_gs.add_argument("--chars", help="Optional subset of starter characters to add")

    p_gc = g_sub.add_parser("compose", help="Compose missing glyphs from local recipes",
                            description="Keep existing glyphs. Unresolved targets block all writes by default.",
                            epilog="Example: hanfont --json glyph compose demo --charset sample.txt --dry-run")
    p_gc.add_argument("project_dir")
    targets = p_gc.add_mutually_exclusive_group()
    targets.add_argument("--chars", help="Literal characters (default all 100 recipes)")
    targets.add_argument("--charset", metavar="FILE", help="UTF-8 target text, ignoring whitespace")
    mode = p_gc.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Report planned glyphs and failures without writing")
    mode.add_argument("--allow-partial", action="store_true", help="Add successful glyphs even if some targets fail")

    # build
    p_build = sub.add_parser("build", help="Compile project to TTF, OTF, and/or WOFF2",
                             description="Check glyphs before writing. All requested formats must encode successfully.",
                             epilog="Example: hanfont build demo --formats ttf --charset sample.txt --stem review")
    p_build.add_argument("project_dir")
    p_build.add_argument("--formats", default="ttf,otf,woff2", help="Comma-separated: ttf,otf,woff2")
    p_build.add_argument("--out", help="Output directory (default: <project_dir>/dist)")
    p_build.add_argument("--stem", help="Output filename stem only (use --out for directories)")
    p_build.add_argument("--charset", metavar="FILE", help="Require every non-whitespace UTF-8 target before export")

    # preview
    p_prev = sub.add_parser("preview", help="Render SVG and optional PNG specimen sheet")
    p_prev.add_argument("project_dir")
    p_prev.add_argument("--text", default="汉字造字设计山水明月", help="Chinese text to render")
    p_prev.add_argument("--out", required=True, help="Output SVG path")
    p_prev.add_argument("--png", help="Optional output PNG path rendered from compiled TTF")
    p_prev.add_argument("--cols", type=int, default=6)
    p_prev.add_argument("--no-grid", action="store_true", help="Hide 米字格 guides")

    # derive
    p_der = sub.add_parser("derive", help="Subset, transform, and override a base TTF/OTF font")
    p_der.add_argument("--base", required=True, help="Path to base .ttf/.otf font")
    p_der.add_argument("--out", required=True, help="Output .ttf or .woff2 path")
    p_der.add_argument("--text", help="Subset characters")
    p_der.add_argument("--text-file", help="File containing subset characters")
    p_der.add_argument("--project", help="Optional HanFont project whose glyphs override the base font")
    p_der.add_argument("--scale-x", type=float, default=1.0)
    p_der.add_argument("--scale-y", type=float, default=1.0)
    p_der.add_argument("--slant", type=float, default=0.0)
    p_der.add_argument("--offset-y", type=float, default=0.0)
    p_der.add_argument("--tracking", type=int, default=0)
    p_der.add_argument("--family-name", help="New font family name")

    # inspect
    p_ins = sub.add_parser("inspect", help="Inspect a compiled TTF/OTF/WOFF2 font file")
    p_ins.add_argument("font_file")
    p_ins.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    p_ins.add_argument("--audit", action="store_true", help="Check outlines, ink and rendering")
    p_ins.add_argument("--strict", action="store_true", help="Run audit and exit 1 on failed checks")
    p_ins.add_argument("--charset", metavar="FILE", help="Check UTF-8 target text, fail on missing mappings with --strict")
    p_ins.add_argument("--check-metadata", metavar="PROJECT",
                       help="Compare name, head, hhea and OS/2 with the project directory's project.json, fail on mismatch with --strict")
    p_ins.add_argument("--render-all", action="store_true", help="Audit and render all eligible mappings at each size")
    p_ins.add_argument("--min-contour-area", type=float, help="Audit minimum area in em² (default 0.000004)")
    p_ins.add_argument("--max-gray-cv", type=float, help="Audit maximum ink CV (default 0.65)")

    # serve
    p_srv = sub.add_parser("serve", help="Start local interactive HanFont Web Studio")
    p_srv.add_argument("project_dir")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)

    # template (basic-stroke skeleton templates)
    p_tpl = sub.add_parser("template", help="Manage basic-stroke skeleton templates")
    t_sub = p_tpl.add_subparsers(dest="template_cmd", required=True)

    p_t_list = t_sub.add_parser("list", help="List builtin + user stroke templates")
    p_t_list.add_argument("project_dir", nargs="?", help="Optional project (for user templates)")

    p_t_show = t_sub.add_parser("show", help="Show one template's full stroke JSON")
    p_t_show.add_argument("project_dir", nargs="?")
    p_t_show.add_argument("--key", required=True, help="Template key, e.g. heng / na / my-slash")

    p_t_save = t_sub.add_parser("save", help="Save a stroke (JSON) as a user template")
    p_t_save.add_argument("project_dir")
    p_t_save.add_argument("--key", required=True, help="Template key to store under")
    p_t_save.add_argument("--name-zh", help="Chinese display name (default: key)")
    p_t_save.add_argument(
        "--stroke-json",
        help="Stroke object JSON; omit to copy from --from-glyph at --stroke-index",
    )
    p_t_save.add_argument(
        "--from-glyph",
        help="Copy the stroke from this glyph instead of --stroke-json",
    )
    p_t_save.add_argument("--stroke-index", type=int, default=-1, help="Stroke index for --from-glyph (default: selected/last)")

    p_t_del = t_sub.add_parser("delete", help="Delete a user template")
    p_t_del.add_argument("project_dir")
    p_t_del.add_argument("--key", required=True)

    p_t_apply = t_sub.add_parser(
        "apply",
        help="Apply a template onto a glyph: replace one stroke, unify all of same type, or append",
    )
    p_t_apply.add_argument("project_dir")
    p_t_apply.add_argument("--key", required=True, help="Template key to apply")
    p_t_apply.add_argument("--char", help="Target glyph character (required unless --apply-all-glyphs)")
    p_t_apply.add_argument("--stroke-index", type=int, help="Replace this single stroke")
    p_t_apply.add_argument(
        "--all-type",
        action="store_true",
        help="Replace ALL strokes of the template's type (unified gesture adjustment)",
    )
    p_t_apply.add_argument(
        "--apply-all-glyphs",
        action="store_true",
        help="Apply to EVERY strokes-mode glyph in the project (font-wide unification)",
    )

    # pdf (deterministic column-first PDF preview, detection & multi-char extraction)
    p_pdf = sub.add_parser("pdf", help="Deterministic PDF inspection, column-first detection, and multi-char vectorization")
    pdf_sub = p_pdf.add_subparsers(dest="pdf_cmd", required=True)

    p_pdf_info = pdf_sub.add_parser("info", help="Inspect PDF page count and page dimensions")
    p_pdf_info.add_argument("pdf_path", help="Path to input .pdf file")

    p_pdf_ren = pdf_sub.add_parser("render", help="Render a PDF page to high-DPI PNG")
    p_pdf_ren.add_argument("pdf_path", help="Path to input .pdf file")
    p_pdf_ren.add_argument("--page", type=int, default=1, help="1-based page number (default 1)")
    p_pdf_ren.add_argument("--dpi", type=int, default=250, help="Render DPI (default 250)")
    p_pdf_ren.add_argument("--out", required=True, help="Output PNG path")

    p_pdf_det = pdf_sub.add_parser("detect", help="Detect columns and character boxes on a PDF page (column-first)")
    p_pdf_det.add_argument("pdf_path", help="Path to input .pdf file")
    p_pdf_det.add_argument("--page", type=int, default=1, help="1-based page number (default 1)")
    p_pdf_det.add_argument("--dpi", type=int, default=250, help="Render DPI (default 250)")
    p_pdf_det.add_argument("--layout", default="vertical_rtl", choices=["vertical_rtl", "vertical_ltr", "horizontal_ltr", "auto"])
    p_pdf_det.add_argument("--crop", help="Optional ROI box x,y,w,h (in rendered pixel coords)")
    p_pdf_det.add_argument("--no-remove-rulers", action="store_true", help="Disable page border/ruler suppression")
    p_pdf_det.add_argument("--overlay-out", help="Optional path to save annotated detection overlay PNG")

    p_pdf_ext = pdf_sub.add_parser("extract-chars", help="Column-first synchronous multi-character vectorization from a PDF page")
    p_pdf_ext.add_argument("project_dir", help="Target HanFont project directory")
    p_pdf_ext.add_argument("--pdf", required=True, help="Path to input .pdf file")
    p_pdf_ext.add_argument("--page", type=int, default=1, help="1-based page number (default 1)")
    p_pdf_ext.add_argument("--dpi", type=int, default=250, help="Render DPI (default 250)")
    p_pdf_ext.add_argument("--chars", required=True, help="Characters in reading order for the selected column(s)/boxes")
    p_pdf_ext.add_argument("--layout", default="vertical_rtl", choices=["vertical_rtl", "vertical_ltr", "horizontal_ltr", "auto"])
    p_pdf_ext.add_argument("--columns", help="1-based column indices to extract synchronously, e.g. 1 or 1,2")
    p_pdf_ext.add_argument("--crop", help="Optional ROI box x,y,w,h")
    p_pdf_ext.add_argument("--boxes-json", help="Optional explicit JSON array of [x,y,w,h] boxes")
    p_pdf_ext.add_argument("--simplify", type=float, default=1.6)
    p_pdf_ext.add_argument("--smooth", type=float, default=0.22)
    p_pdf_ext.add_argument("--corner-angle", type=float, default=40.0)
    p_pdf_ext.add_argument("--no-remove-rulers", action="store_true")
    p_pdf_ext.add_argument("--no-auto-expand", action="store_true")
    p_pdf_ext.add_argument("--verify-out", help="Optional path to save cropped-character verification contact sheet PNG")

    p_pdf_st = pdf_sub.add_parser("extract-style", help="Extract font style template directly from a PDF page / column")
    p_pdf_st.add_argument("project_dir", help="Target HanFont project directory")
    p_pdf_st.add_argument("--pdf", required=True, help="Path to input .pdf file")
    p_pdf_st.add_argument("--page", type=int, default=1, help="1-based page number (default 1)")
    p_pdf_st.add_argument("--dpi", type=int, default=250, help="Render DPI (default 250)")
    p_pdf_st.add_argument("--layout", default="vertical_rtl", choices=["vertical_rtl", "vertical_ltr", "horizontal_ltr", "auto"])
    p_pdf_st.add_argument("--columns", help="Optional 1-based column indices to sample")
    p_pdf_st.add_argument("--crop", help="Optional ROI box x,y,w,h")
    p_pdf_st.add_argument("--boxes-json", help="Optional explicit JSON array of [x,y,w,h] boxes")
    p_pdf_st.add_argument("--no-remove-rulers", action="store_true")
    p_pdf_st.add_argument("--dry-run", action="store_true")

    # web (deterministic webpage screenshot capture)
    p_web = sub.add_parser("web", help="Capture webpage screenshots for style extraction or vectorization")
    web_sub = p_web.add_subparsers(dest="web_cmd", required=True)
    p_web_cap = web_sub.add_parser("capture", help="Capture a high-DPI PNG screenshot of a webpage")
    p_web_cap.add_argument("url", help="Target http:// or https:// webpage URL")
    p_web_cap.add_argument("--out", required=True, help="Output PNG path")
    p_web_cap.add_argument("--width", type=int, default=1440)
    p_web_cap.add_argument("--height", type=int, default=1080)
    p_web_cap.add_argument("--full-page", action="store_true")
    p_web_cap.add_argument("--wait-ms", type=int, default=1500)

    # skill (embedded AGENT_SKILL.md for frozen exe / agent onboarding)
    p_skill = sub.add_parser("skill", help="Access the bundled Agent Skill guide")
    s_sub = p_skill.add_subparsers(dest="skill_cmd", required=True)

    p_s_inst = s_sub.add_parser("install", help="Extract bundled AGENT_SKILL.md + README.md to a visible dir")
    p_s_inst.add_argument("dest_dir", help="Destination directory, e.g. ~/.hanfont-skill")

    s_sub.add_parser("print", help="Print the bundled AGENT_SKILL.md content to stdout")
    s_sub.add_parser("manifest", help="Show what skill files are embedded in this build")

    return parser


def _force_utf8_stdio() -> None:
    """Force UTF-8 on stdout/stderr (Windows defaults to a legacy charmap codepage,
    which crashes on CJK JSON output). Harmless no-op when streams are already UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass


def main(argv: Optional[List[str]] = None) -> int:
    _force_utf8_stdio()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in raw_argv
    parser = build_parser()
    args = None

    try:
        args = parser.parse_args(raw_argv)
        as_json = bool(args.json)
        cmd = args.command
        if cmd == "schema":
            _emit({"ok": True, "command": "schema", "data": _agent_schema()}, as_json=True)
            return 0

        if cmd == "init":
            proj = FontProject.create(
                args.project_dir,
                family_name=args.name,
                family_name_zh=args.zh_name,
                preset=args.preset,
                designer=args.designer,
            )
            if args.seed:
                proj.put_glyphs(get_starter_glyphs())
            _emit({"ok": True, "command": "init", "data": proj.summary()}, as_json)
            return 0

        if cmd == "info":
            proj = FontProject.load(args.project_dir)
            _emit({"ok": True, "command": "info", "data": proj.summary()}, as_json)
            return 0

        if cmd == "master":
            from hanfont.vision import extract_master_from_image
            proj = FontProject.load(args.project_dir)
            if args.master_cmd == "from-image":
                analysis = extract_master_from_image(
                    image_path=args.image,
                    expected_chars=args.expected_chars,
                    crop=_parse_crop_arg(args.crop),
                    boxes=_parse_boxes_arg(args.boxes_json),
                    layout=args.layout,
                    remove_rulers=not args.no_remove_rulers,
                )
                applied = False
                if not args.dry_run:
                    proj.style = FontStyle.from_dict(analysis["style"])
                    proj.set_style_template(analysis.get("style_template"))
                    applied = True
                data = {"applied": applied, **analysis}
                _emit({"ok": True, "command": "master.from-image", "data": data}, as_json)
                return 0
            raise ValueError(f"Unknown master subcommand: {args.master_cmd}")

        if cmd == "style":
            proj = FontProject.load(args.project_dir)
            if args.style_cmd == "get":
                data = {"style": proj.style.to_dict(), "presets": list(STYLE_PRESETS.keys())}
            elif args.style_cmd == "preset":
                proj.style = get_preset(args.preset_name)
                proj.save()
                data = {"style": proj.style.to_dict()}
            elif args.style_cmd == "set":
                updates = {}
                for field in (
                    "h_weight", "v_weight", "serif_size", "corner_radius",
                    "tilt_deg", "slant_deg", "face_ratio", "center_of_gravity",
                    "contrast_taper", "stroke_press", "tracking",
                    "terminal_family", "corner_family", "hook_style",
                    "h_arch", "v_bow", "waist_thinning", "center_tightness",
                    "aspect_ratio", "shoulder_outset", "density_compensation",
                    "xuanzhen_enabled",
                ):
                    val = getattr(args, field)
                    if val is not None:
                        updates[field] = val
                if not updates:
                    raise ValueError("Provide at least one style parameter flag to update.")
                proj.style = proj.style.updated(**updates)
                proj.save()
                data = {"style": proj.style.to_dict()}
            else:
                raise ValueError(f"Unknown style subcommand: {args.style_cmd}")
            _emit({"ok": True, "command": f"style.{args.style_cmd}", "data": data}, as_json)
            return 0

        if cmd == "glyph":
            proj = FontProject.load(args.project_dir)
            if args.glyph_cmd == "list":
                items = [
                    {
                        "char": r.char,
                        "unicode": f"U+{r.codepoint:04X}",
                        "mode": r.mode,
                        "advance_width": r.advance_width,
                        "stroke_count": len(r.strokes),
                    }
                    for r in sorted(proj.glyphs.values(), key=lambda x: x.codepoint)
                ]
                data = {"count": len(items), "glyphs": items}
            elif args.glyph_cmd == "get":
                rec = proj.glyphs.get(args.char)
                if rec is None:
                    raise KeyError(f"Glyph '{args.char}' not found in project")
                data = {"glyph": rec.to_dict(), "svg_path": glyph_to_svg_path_design(proj, rec)}
            elif args.glyph_cmd == "add":
                if len(args.char) != 1:
                    raise ValueError("--char must be a single character")
                if args.strokes_file:
                    strokes = json.loads(Path(args.strokes_file).read_text(encoding="utf-8"))
                elif args.strokes_json:
                    strokes = json.loads(args.strokes_json)
                else:
                    raise ValueError("Provide either --strokes-json or --strokes-file")
                if not isinstance(strokes, list):
                    raise ValueError("Strokes payload must be a JSON array")
                rec = GlyphRecord(
                    char=args.char,
                    codepoint=ord(args.char),
                    advance_width=args.advance_width,
                    mode="strokes",
                    strokes=strokes,
                )
                svg_d = glyph_to_svg_path_design(proj, rec)
                proj.put_glyph(rec)
                data = {"glyph": rec.to_dict(), "svg_path": svg_d}
            elif args.glyph_cmd == "add-svg":
                if len(args.char) != 1:
                    raise ValueError("--char must be a single character")
                if args.svg_file:
                    paths, viewbox = load_svg_file(args.svg_file)
                elif args.svg_path:
                    paths = [args.svg_path]
                    viewbox = parse_viewbox(args.viewbox)
                else:
                    raise ValueError("Provide either --svg-file or --svg-path")
                rec = GlyphRecord(
                    char=args.char,
                    codepoint=ord(args.char),
                    advance_width=args.advance_width,
                    mode="svg",
                    svg_paths=paths,
                    svg_viewbox=viewbox,
                )
                svg_d = glyph_to_svg_path_design(proj, rec)
                proj.put_glyph(rec)
                data = {"glyph": rec.to_dict(), "svg_path": svg_d}
            elif args.glyph_cmd == "from-image":
                detailed = trace_glyphs_from_image_detailed(
                    chars=args.chars,
                    image_path=args.image,
                    simplify=args.simplify,
                    smooth=args.smooth,
                    corner_angle_deg=args.corner_angle,
                    layout=args.layout,
                    crop=_parse_crop_arg(args.crop),
                    boxes=_parse_boxes_arg(args.boxes_json),
                    columns=_parse_columns_arg(args.columns),
                    remove_rulers=not args.no_remove_rulers,
                    auto_expand=not args.no_auto_expand,
                    verify_out=args.verify_out,
                )
                proj.put_glyphs(detailed["records"])
                added = []
                for rec in detailed["records"]:
                    added.append(
                        {
                            "char": rec.char,
                            "unicode": f"U+{rec.codepoint:04X}",
                            "contour_count": len(rec.svg_paths),
                        }
                    )
                data = {
                    "added_count": len(added),
                    "added": added,
                    "total_glyphs": len(proj.glyphs),
                    "layout_detected": detailed["layout_detected"],
                    "boxes": detailed["boxes"],
                    "completeness": detailed["completeness"],
                    "verify_path": detailed["verify_path"],
                }
            elif args.glyph_cmd == "delete":
                removed = proj.delete_glyph(args.char)
                data = {"char": args.char, "deleted": removed}
            elif args.glyph_cmd == "compose":
                return _compose_batch(proj, args, as_json)
            elif args.glyph_cmd == "seed":
                records = get_starter_glyphs(args.chars)
                proj.put_glyphs(records)
                added = [rec.char for rec in records]
                data = {"added_count": len(added), "added_chars": "".join(added), "total_glyphs": len(proj.glyphs)}
            else:
                raise ValueError(f"Unknown glyph subcommand: {args.glyph_cmd}")
            _emit({"ok": True, "command": f"glyph.{args.glyph_cmd}", "data": data}, as_json)
            return 0

        if cmd == "build":
            proj = FontProject.load(args.project_dir)
            fmts = [f.strip() for f in args.formats.split(",") if f.strip()]
            res = compile_project(proj, formats=fmts, out_dir=args.out, stem=args.stem, charset_path=args.charset)
            _emit({"ok": True, "command": "build", "data": res}, as_json)
            return 0

        if cmd == "preview":
            proj = FontProject.load(args.project_dir)
            svg_text = render_specimen_svg(proj, text=args.text, show_grid=not args.no_grid, cols=args.cols)
            out_svg = Path(args.out)
            out_svg.parent.mkdir(parents=True, exist_ok=True)
            out_svg.write_text(svg_text, encoding="utf-8")
            data = {"svg_path": str(out_svg.resolve()), "text": args.text}
            if args.png:
                data["png"] = render_specimen_png(proj, text=args.text, out_png=args.png)
            _emit({"ok": True, "command": "preview", "data": data}, as_json)
            return 0

        if cmd == "derive":
            text = args.text
            if args.text_file:
                text = (text or "") + Path(args.text_file).read_text(encoding="utf-8")
            override_proj = FontProject.load(args.project) if args.project else None
            res = derive_font(
                base_font_path=args.base,
                out_path=args.out,
                text=text,
                scale_x=args.scale_x,
                scale_y=args.scale_y,
                slant_deg=args.slant,
                offset_y=args.offset_y,
                tracking=args.tracking,
                family_name=args.family_name,
                override_project=override_proj,
            )
            _emit({"ok": True, "command": "derive", "data": res}, as_json)
            return 0

        if cmd == "inspect":
            res = inspect_font(args.font_file, args.charset, check_metadata=args.check_metadata)
            coverage = res.get("coverage")
            ok = True
            if (args.audit or args.strict or args.render_all or args.min_contour_area is not None
                    or args.max_gray_cv is not None):
                cfg = AuditConfig(
                    render_limit=max(1, res["mapped_codepoints"]) if args.render_all else AuditConfig.render_limit,
                    min_area=AuditConfig.min_area if args.min_contour_area is None else args.min_contour_area,
                    max_gray_cv=AuditConfig.max_gray_cv if args.max_gray_cv is None else args.max_gray_cv,
                )
                report = audit_font(args.font_file, cfg)
                res["audit"] = report
                summary = _inspection_summary(res, args.strict, args.render_all)
                res["summary"] = summary
                ok = not args.strict or summary["passed"]
                if not as_json:
                    _print_audit(report, summary)
                    if coverage:
                        print(f"Target coverage {coverage['mapped']}/{coverage['required']}")
                        for item in coverage["missing"]:
                            print("  missing", item["codepoint"], item["char"], "×", item["occurrences"])
                    if "metadata" in res:
                        metadata = res["metadata"]
                        print("Project metadata", "PASS" if metadata["passed"] else "FAIL")
                        for issue in metadata["issues"]:
                            print(f"  {issue['table']}.{issue['field']}  expected {issue['expected']!r}, "
                                  f"got {issue['actual']!r}")
                    return 0 if ok else 1
            _emit({"ok": ok, "command": "inspect", "data": res}, as_json)
            return 0 if ok else 1

        if cmd == "serve":
            from hanfont.server import serve_studio
            serve_studio(args.project_dir, host=args.host, port=args.port)
            return 0

        if cmd == "template":
            proj = FontProject.load(args.project_dir) if args.project_dir else None
            if args.template_cmd == "list":
                data = list_templates(proj)
            elif args.template_cmd == "show":
                data = find_template(proj, args.key)
            elif args.template_cmd == "save":
                if args.stroke_json:
                    stroke = json.loads(args.stroke_json)
                    if not isinstance(stroke, dict):
                        raise ValueError("--stroke-json must be a JSON object")
                elif args.from_glyph:
                    rec = proj.glyphs.get(args.from_glyph)
                    if rec is None:
                        raise KeyError(f"Glyph '{args.from_glyph}' not found")
                    if rec.mode != "strokes" or not rec.strokes:
                        raise ValueError(f"Glyph '{args.from_glyph}' has no editable strokes")
                    idx = args.stroke_index if args.stroke_index >= 0 else len(rec.strokes) - 1
                    if idx >= len(rec.strokes):
                        raise ValueError(f"stroke_index {idx} out of range")
                    stroke = json.loads(json.dumps(rec.strokes[idx], ensure_ascii=False))
                else:
                    raise ValueError("Provide --stroke-json or --from-glyph")
                entry = save_user_template(proj, args.key, args.name_zh or "", stroke)
                data = {"saved": entry, "templates_file": str((proj.root / "templates.json").resolve())}
            elif args.template_cmd == "delete":
                removed = delete_user_template(proj, args.key)
                data = {"key": args.key, "deleted": removed}
            elif args.template_cmd == "apply":
                if not args.char and not args.apply_all_glyphs:
                    raise ValueError("Provide --char or --apply-all-glyphs")
                tpl = find_template(proj, args.key)
                tpl_stroke = tpl["stroke"]
                targets = [args.char] if not args.apply_all_glyphs else sorted(proj.glyphs.keys())
                applied = []
                changed = []
                total = 0
                for ch in targets:
                    rec = proj.glyphs.get(ch)
                    if rec is None:
                        if not args.apply_all_glyphs:
                            raise ValueError(f"Glyph '{ch}' not found")
                        continue
                    if args.apply_all_glyphs and rec.mode != "strokes":
                        continue
                    try:
                        new_strokes, n = apply_template_to_glyph(
                            rec, tpl_stroke,
                            stroke_index=args.stroke_index,
                            all_type=args.all_type,
                        )
                    except ValueError:
                        if not args.apply_all_glyphs:
                            raise
                        continue  # e.g. unify mode found no matching type in this glyph
                    if rec.strokes != new_strokes:
                        rec.strokes = new_strokes
                        changed.append(rec)
                    applied.append({"char": ch, "replaced": n, "stroke_count": len(new_strokes)})
                    total += n or 1
                proj.put_glyphs(changed)
                data = {
                    "template": args.key,
                    "mode": (
                        "replace-one" if args.stroke_index is not None
                        else "unify-all-type" if args.all_type
                        else "append"
                    ),
                    "applied": applied,
                    "total_strokes_replaced": total,
                }
            else:
                raise ValueError(f"Unknown template subcommand: {args.template_cmd}")
            _emit({"ok": True, "command": f"template.{args.template_cmd}", "data": data}, as_json)
            return 0

        if cmd == "pdf":
            from hanfont.sources import inspect_pdf
            from hanfont.vision import detect_image_layout, extract_master_from_image
            if args.pdf_cmd == "info":
                data = inspect_pdf(pdf_path=args.pdf_path)
            elif args.pdf_cmd == "render":
                rendered = render_pdf_page(pdf_path=args.pdf_path, page=args.page, dpi=args.dpi)
                out_p = Path(args.out)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_bytes(rendered["png_bytes"])
                data = {
                    "pdf_path": str(Path(args.pdf_path).resolve()),
                    "page": rendered["page"],
                    "page_count": rendered["page_count"],
                    "dpi": rendered["dpi"],
                    "image_size": [rendered["width"], rendered["height"]],
                    "out_path": str(out_p.resolve()),
                    "backend": rendered["backend"],
                }
            elif args.pdf_cmd == "detect":
                rendered = render_pdf_page(pdf_path=args.pdf_path, page=args.page, dpi=args.dpi)
                info = detect_image_layout(
                    image_bytes=rendered["png_bytes"],
                    layout=args.layout,
                    crop=_parse_crop_arg(args.crop),
                    remove_rulers=not args.no_remove_rulers,
                    overlay_out=args.overlay_out,
                )
                data = {
                    "pdf_path": str(Path(args.pdf_path).resolve()),
                    "page": rendered["page"],
                    "page_count": rendered["page_count"],
                    "dpi": rendered["dpi"],
                    **info,
                }
            elif args.pdf_cmd == "extract-chars":
                proj = FontProject.load(args.project_dir)
                rendered = render_pdf_page(pdf_path=args.pdf, page=args.page, dpi=args.dpi)
                detailed = trace_glyphs_from_image_detailed(
                    chars=args.chars,
                    image_bytes=rendered["png_bytes"],
                    simplify=args.simplify,
                    smooth=args.smooth,
                    corner_angle_deg=args.corner_angle,
                    layout=args.layout,
                    crop=_parse_crop_arg(args.crop),
                    boxes=_parse_boxes_arg(args.boxes_json),
                    columns=_parse_columns_arg(args.columns),
                    remove_rulers=not args.no_remove_rulers,
                    auto_expand=not args.no_auto_expand,
                    verify_out=args.verify_out,
                )
                proj.put_glyphs(detailed["records"])
                added = []
                for rec in detailed["records"]:
                    added.append(
                        {
                            "char": rec.char,
                            "unicode": f"U+{rec.codepoint:04X}",
                            "contour_count": len(rec.svg_paths),
                        }
                    )
                data = {
                    "pdf_path": str(Path(args.pdf).resolve()),
                    "page": rendered["page"],
                    "dpi": rendered["dpi"],
                    "added_count": len(added),
                    "added": added,
                    "total_glyphs": len(proj.glyphs),
                    "layout_detected": detailed["layout_detected"],
                    "boxes": detailed["boxes"],
                    "completeness": detailed["completeness"],
                    "verify_path": detailed["verify_path"],
                }
            elif args.pdf_cmd == "extract-style":
                proj = FontProject.load(args.project_dir)
                rendered = render_pdf_page(pdf_path=args.pdf, page=args.page, dpi=args.dpi)
                sel_boxes = _parse_boxes_arg(args.boxes_json)
                sel_cols = _parse_columns_arg(args.columns)
                if sel_cols and not sel_boxes:
                    det = detect_image_layout(
                        image_bytes=rendered["png_bytes"],
                        layout=args.layout,
                        crop=_parse_crop_arg(args.crop),
                        remove_rulers=not args.no_remove_rulers,
                    )
                    col_map = {int(c["col_index"]): c for c in det["columns"]}
                    sel_boxes = []
                    for ci in sel_cols:
                        if ci not in col_map:
                            raise ValueError(f"Column {ci} not found (available: {sorted(col_map.keys())})")
                        sel_boxes.extend(col_map[ci]["boxes"])
                analysis = extract_master_from_image(
                    image_bytes=rendered["png_bytes"],
                    crop=_parse_crop_arg(args.crop) if not sel_boxes else None,
                    boxes=sel_boxes,
                    layout=args.layout,
                    remove_rulers=not args.no_remove_rulers,
                )
                applied = False
                if not args.dry_run:
                    proj.style = FontStyle.from_dict(analysis["style"])
                    proj.set_style_template(analysis.get("style_template"))
                    applied = True
                data = {
                    "pdf_path": str(Path(args.pdf).resolve()),
                    "page": rendered["page"],
                    "dpi": rendered["dpi"],
                    "applied": applied,
                    **analysis,
                }
            else:
                raise ValueError(f"Unknown pdf subcommand: {args.pdf_cmd}")
            _emit({"ok": True, "command": f"pdf.{args.pdf_cmd}", "data": data}, as_json)
            return 0

        if cmd == "web":
            if args.web_cmd == "capture":
                from hanfont.sources import capture_webpage_screenshot
                cap = capture_webpage_screenshot(
                    url=args.url,
                    width=args.width,
                    height=args.height,
                    full_page=args.full_page,
                    wait_ms=args.wait_ms,
                )
                out_p = Path(args.out)
                out_p.parent.mkdir(parents=True, exist_ok=True)
                out_p.write_bytes(cap["png_bytes"])
                data = {
                    "url": cap["url"],
                    "engine": cap["engine"],
                    "image_size": [cap["width"], cap["height"]],
                    "out_path": str(out_p.resolve()),
                }
                _emit({"ok": True, "command": "web.capture", "data": data}, as_json)
                return 0
            raise ValueError(f"Unknown web subcommand: {args.web_cmd}")

        if cmd == "skill":
            if args.skill_cmd == "install":
                data = install_skill(args.dest_dir)
            elif args.skill_cmd == "print":
                text = skill_text()
                if as_json:
                    _emit({"ok": True, "command": "skill.print", "data": {"content": text}}, True)
                else:
                    print(text)
                return 0
            else:  # manifest
                data = skill_manifest()
            _emit({"ok": True, "command": f"skill.{args.skill_cmd}", "data": data}, as_json)
            return 0

        raise ValueError(f"Unhandled command: {cmd}")
    except Exception as exc:
        error = {"code": type(exc).__name__, "message": str(exc)}
        if isinstance(exc, AuditGlyphError):
            error.update(exc.location)
        if isinstance(exc, MissingGlyphsError):
            error["missing"] = exc.missing
        _emit(
            {
                "ok": False,
                "command": getattr(args, "command", None),
                "error": error,
            },
            as_json=as_json,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
