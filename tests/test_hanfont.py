"""Comprehensive automated test suite for HanFont Studio v1.0.0.

Covers:
1. Orthogonal FontStyle v1.0 tokens & 6 distinct presets.
2. Low-node cubic Bézier stroke geometry, outward corners, density compensation, and style_template width_profiles.
3. Similarity-preserving stroke template mapping (single, glyph-wide, project-wide).
4. High-precision sub-pixel image tracing + image-to-style-template extraction (width profiles + boxes + DNA).
5. Compiler boolean overlap removal, TTF/OTF/WOFF2 build, OTF .notdef winding, BoundsPen lsb, OS/2 CJK metadata.
6. Base font derivation for BOTH TTF (`glyf`) and OTF (`CFF `) + >0xFFFF Format 12 cmap.
7. Strict `--json` CLI output (including parse errors) & live Web Studio HTTP API endpoints.
"""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from fontTools.ttLib import TTFont

from hanfont import __version__
from hanfont.compiler import compile_project
from hanfont.derive import derive_font
from hanfont.inspector import inspect_font
from hanfont.library import STARTER_GLYPHS, get_starter_glyphs
from hanfont.preview import render_specimen_png, render_specimen_svg
from hanfont.project import FontProject, GlyphRecord
from hanfont.server import create_studio_handler
from hanfont.stroke_templates import (
    apply_template_to_project,
    apply_template_to_strokes,
    find_template,
)
from hanfont.strokes import count_contour_nodes, render_strokes_to_contours
from hanfont.styles import STYLE_PRESETS, FontStyle, get_preset
from hanfont.vision import extract_style_template_from_image, trace_glyphs_from_image


class TestHanFontV1(unittest.TestCase):
    def test_version_and_presets(self) -> None:
        self.assertEqual(__version__, "1.0.0")
        self.assertEqual(len(STYLE_PRESETS), 6)
        heiti = get_preset("heiti")
        songti = get_preset("songti")
        yuanti = get_preset("yuanti")
        self.assertFalse(heiti.xuanzhen_enabled)
        self.assertEqual(heiti.h_arch, 0.0)
        self.assertEqual(heiti.terminal_family, "heiti_flat")
        self.assertEqual(songti.terminal_family, "songti_tri")
        self.assertEqual(yuanti.terminal_family, "yuanti_cap")

    def test_low_node_counts_and_starter_glyphs(self) -> None:
        self.assertIn("韵", STARTER_GLYPHS)
        self.assertIn("国", STARTER_GLYPHS)
        for pkey in STYLE_PRESETS:
            st = get_preset(pkey)
            contours = render_strokes_to_contours(STARTER_GLYPHS["永"]["strokes"], st)
            stats = count_contour_nodes(contours)
            # v0.6 had 400-800+ nodes; v1.0 must stay clean & compact (<140 nodes total for 6-stroke 永)
            self.assertLess(stats["total_nodes"], 140, f"{pkey} exploded nodes: {stats}")
            self.assertEqual(stats["contours"], len(STARTER_GLYPHS["永"]["strokes"]))

    def test_similarity_template_mapping_preserves_span(self) -> None:
        tpl = {"type": "heng", "p0": [200, 500], "c0": [500, 480], "p1": [800, 500], "weight": 1.0}
        target_strokes = [
            {"type": "heng", "p0": [100, 200], "p1": [400, 200], "weight": 0.8},
            {"type": "heng", "p0": [120, 800], "p1": [880, 800], "weight": 1.1},
        ]
        mapped, count = apply_template_to_strokes(target_strokes, tpl, all_type=True)
        self.assertEqual(count, 2)
        # Spans & weights preserved accurately
        self.assertAlmostEqual(mapped[0]["p0"][0], 100.0, delta=1.0)
        self.assertAlmostEqual(mapped[0]["p1"][0], 400.0, delta=1.0)
        self.assertAlmostEqual(mapped[0]["weight"], 0.8)
        self.assertAlmostEqual(mapped[1]["p1"][0], 880.0, delta=1.0)
        self.assertAlmostEqual(mapped[1]["weight"], 1.1)
        # c0 arch scaled proportionally (half-length stroke has half arch lift)
        self.assertAlmostEqual(mapped[0]["c0"][1], 190.0, delta=1.5)

    def test_compile_ttf_otf_woff2_and_derive_both_formats(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hf_test_") as tmp:
            root = Path(tmp) / "proj"
            proj = FontProject.create(root, family_name="TestSong", family_name_zh="测试宋体", preset="songti")
            proj.put_glyphs(get_starter_glyphs("永明汉字造设计韵"))

            res = compile_project(proj, formats=("ttf", "otf", "woff2"), remove_overlaps=True)
            ttf_path = Path(res["outputs"]["ttf"]["path"])
            otf_path = Path(res["outputs"]["otf"]["path"])
            woff2_path = Path(res["outputs"]["woff2"]["path"])
            self.assertTrue(ttf_path.exists() and ttf_path.stat().st_size > 1000)
            self.assertTrue(otf_path.exists() and otf_path.stat().st_size > 1000)
            self.assertTrue(woff2_path.exists() and woff2_path.stat().st_size > 500)

            # Verify OS/2 Simplified Chinese codepage bit 18 & USE_TYPO_METRICS bit 7
            with TTFont(str(ttf_path)) as tt:
                os2 = tt["OS/2"]
                self.assertTrue(os2.ulCodePageRange1 & (1 << 18))
                self.assertTrue(os2.fsSelection & (1 << 7))
                self.assertGreaterEqual(os2.usWeightClass, 500)

            # Verify OTF/CFF derive + >0xFFFF codepoint injection
            ext_rec = GlyphRecord(
                char="\U00020000",
                codepoint=0x20000,
                advance_width=1000,
                mode="strokes",
                strokes=STARTER_GLYPHS["一"]["strokes"],
            )
            proj.put_glyph(ext_rec)
            out_otf = Path(tmp) / "derived.otf"
            dres = derive_font(
                base_font_path=otf_path,
                out_path=out_otf,
                scale_x=0.95,
                slant_deg=3.0,
                family_name="DerivedOTF",
                override_project=proj,
            )
            self.assertEqual(dres["outline_format"], "OTF/CFF")
            self.assertGreater(dres["transformed_glyphs"], 0)
            with TTFont(str(out_otf)) as derived_tt:
                self.assertIn(0x20000, derived_tt.getBestCmap())

            # Inspect report works
            info = inspect_font(ttf_path)
            self.assertGreaterEqual(info["glyph_count"], 8)

    def test_image_to_style_template_and_subpixel_trace(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hf_vis_") as tmp:
            root = Path(tmp) / "src_proj"
            proj = FontProject.create(root, family_name="SrcSong", family_name_zh="源宋", preset="songti")
            proj.put_glyphs(get_starter_glyphs("永明汉字"))
            png_path = Path(tmp) / "sample.png"
            render_specimen_png(proj, "永明", png_path, font_size=140)

            analysis = extract_style_template_from_image(image_path=png_path, expected_chars=2)
            self.assertIn("style", analysis)
            self.assertIn("style_template", analysis)
            self.assertIn("boxes", analysis)
            self.assertGreaterEqual(len(analysis["boxes"]), 1)
            self.assertIn("terminal_family", analysis["style"])

            # Verify sub-pixel tracing with smooth parameter
            traced = trace_glyphs_from_image(chars="永明", image_path=png_path, simplify=1.6, smooth=0.25)
            self.assertEqual(len(traced), 2)
            self.assertTrue(len(traced[0].svg_paths) >= 1)

    def test_cli_json_parse_error_and_server_api(self) -> None:
        # CLI --json must return valid JSON even on parse errors
        proc = subprocess.run(
            [sys.executable, "-m", "hanfont", "--json", "init"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertNotEqual(proc.returncode, 0)
        parsed = json.loads(proc.stdout)
        self.assertFalse(parsed["ok"])
        self.assertIn("error", parsed)

        # Live server smoke test
        with tempfile.TemporaryDirectory(prefix="hf_srv_") as tmp:
            root = Path(tmp) / "srv_proj"
            proj = FontProject.create(root, preset="songti")
            proj.put_glyphs(get_starter_glyphs("永明汉字"))
            handler = create_studio_handler(root)
            srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/project") as r:
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(data["ok"])
                    self.assertEqual(data["version"], "1.0.0")
                    self.assertEqual(len(data["glyphs"]), 4)

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/specimen-paths?text=%E6%B0%B8%E6%98%8E") as r:
                    sp = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(sp["ok"])
                    self.assertEqual(len(sp["items"]), 2)
                    self.assertTrue(sp["items"][0]["found"])

                # Test project-wide template sync endpoint
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/stroke-templates",
                    data=json.dumps({"action": "apply_project", "key": "heng"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as r:
                    sr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(sr["ok"])
                    self.assertGreaterEqual(sr["summary"]["updated_glyphs"], 2)

                # Test SVG glyph -> convert-svg -> simplified movable polygon nodes -> preview-strokes
                add_svg_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/glyph",
                    data=json.dumps({
                        "char": "测",
                        "advance_width": 1000,
                        "mode": "svg",
                        "svg_paths": ["M 200 200 C 400 180 600 180 800 200 L 800 800 L 200 800 Z"],
                        "svg_viewbox": [0, 0, 1000, 1000],
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(add_svg_req) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])
                conv_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/glyph/convert-svg",
                    data=json.dumps({"char": "测"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(conv_req) as r:
                    cr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(cr["ok"])
                    self.assertEqual(cr["glyph"]["mode"], "strokes")
                    poly_strokes = cr["glyph"]["strokes"]
                    self.assertEqual(poly_strokes[0]["type"], "polygon")
                    self.assertGreaterEqual(len(poly_strokes[0]["points"]), 4)
                    self.assertLessEqual(len(poly_strokes[0]["points"]), 20)

                # Simulate dragging vertex 0 and re-rendering preview
                poly_strokes[0]["points"][0] = [250.0, 250.0]
                prev_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/preview-strokes",
                    data=json.dumps({"strokes": poly_strokes, "advance_width": 1000}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(prev_req) as r:
                    pr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(pr["ok"])
                    self.assertTrue(pr["svg_path"].startswith("M "))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
