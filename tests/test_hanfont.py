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
import urllib.error
import urllib.request
from contextlib import contextmanager, redirect_stdout
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fontTools.ttLib import TTFont

from hanfont import __version__
from hanfont.compiler import compile_project
from hanfont.derive import derive_font
from hanfont.inspector import inspect_font
from hanfont.library import STARTER_GLYPHS, get_starter_glyphs
from hanfont.preview import render_specimen_png, render_specimen_svg
from hanfont.project import FontProject, GlyphRecord, _atomic_write_text
from hanfont.server import create_studio_handler
from hanfont.stroke_templates import (
    apply_template_to_project,
    apply_template_to_strokes,
    find_template,
)
from hanfont.strokes import count_contour_nodes, render_strokes_to_contours
from hanfont.styles import STYLE_PRESETS, FontStyle, get_preset
from hanfont.vision import extract_style_template_from_image, trace_glyphs_from_image


@contextmanager
def _studio_server(root: Path):
    handler = create_studio_handler(root)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    except PermissionError:
        # Restricted runners can forbid sockets. Keep the real HTTP request and
        # response parsers, replacing only the transport with byte streams.
        class MemoryConnection(HTTPConnection):
            def connect(self):
                request = io.BytesIO()

                def read_response(mode):
                    request.seek(0)
                    response = io.BytesIO()
                    peer = SimpleNamespace(makefile=lambda *args: request, sendall=response.write)
                    handler(peer, ("127.0.0.1", 0), None)
                    response.seek(0)
                    return response

                self.sock = SimpleNamespace(sendall=request.write, makefile=read_response, close=request.close)

        class MemoryHandler(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(MemoryConnection, req)

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), MemoryHandler)
        yield 80, opener.open
        return

    with server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1], urllib.request.urlopen
        finally:
            server.shutdown()
            thread.join()


class TestHanFontV1(unittest.TestCase):
    def test_multi_format_reuses_outlines_and_preserves_single_format_output(self) -> None:
        from hanfont import compiler

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.put_glyphs(get_starter_glyphs("永明一 "))
            proj.put_glyph(GlyphRecord("回", ord("回"), mode="svg", svg_paths=[
                "M100 100H900V900H100Z M300 300V700H700V300Z",
            ]))
            for merge in (True, False):
                with self.subTest(merge=merge), patch.object(
                    compiler, "glyph_to_upm_contours", wraps=compiler.glyph_to_upm_contours
                ) as render, patch.object(
                    compiler, "remove_contour_overlaps", wraps=compiler.remove_contour_overlaps
                ) as union:
                    outputs = compile_project(proj, remove_overlaps=merge)["outputs"]
                    self.assertCountEqual([c.args[1].char for c in render.call_args_list], proj.glyphs)
                    self.assertEqual(union.call_count, len(proj.glyphs) - 1 if merge else 0)

                for fmt in ("ttf", "otf", "woff2"):
                    single = compile_project(proj, (fmt,), stem="single", remove_overlaps=merge)["outputs"]
                    with TTFont(outputs[fmt]["path"]) as multi, TTFont(single[fmt]["path"]) as one:
                        table = "CFF " if fmt == "otf" else "glyf"
                        self.assertEqual(multi.getTableData(table), one.getTableData(table))
                        self.assertEqual(multi["hmtx"].metrics, one["hmtx"].metrics)
                        self.assertEqual(multi.getBestCmap(), one.getBestCmap())

    def test_invalid_python_formats_rejected_before_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            out = Path(tmp) / "output"
            for formats in ((), ("ttf", "bad"), "ttf", ["otf", None]):
                with self.subTest(formats=formats), self.assertRaisesRegex(ValueError, "formats"):
                    compile_project(proj, formats, out_dir=out)
            self.assertFalse(out.exists())

    def test_style_template_written_only_when_changed(self) -> None:
        from hanfont.stroke_templates import save_style_template

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            template = {"width_profiles": {"heng": [1, 2]}}
            path = proj.root / proj.STYLE_TEMPLATE_FILE
            with patch("hanfont.project._atomic_write_text", wraps=_atomic_write_text) as write:
                save_style_template(proj, template)
                self.assertEqual(proj.style_template, template)
                proj.set_style_template(template)
                proj = FontProject.load(tmp)
                proj.put_glyphs(get_starter_glyphs("一二"))
                proj.delete_glyph("二")
                proj.save()
                self.assertEqual([c.args[0] for c in write.call_args_list].count(path), 1)
                proj.style_template["width_profiles"]["heng"][1] = 3
                proj.save()
                self.assertEqual([c.args[0] for c in write.call_args_list].count(path), 2)
                self.assertEqual(FontProject.load(tmp).style_template, proj.style_template)
                path.unlink()
                proj.save()
                self.assertTrue(path.exists())
                proj.set_style_template(None)
                self.assertFalse(path.exists())
                self.assertIsNone(FontProject.load(tmp).style_template)
                self.assertFalse(json.loads((proj.root / proj.PROJECT_FILE).read_text("utf-8"))["has_style_template"])

    def test_cli_batches_glyph_and_template_writes(self) -> None:
        from hanfont.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.set_style_template({"width_profiles": {}})
            traced = {
                "records": [GlyphRecord(ch, ord(ch), mode="svg", svg_paths=["M0 0H10V10Z"]) for ch in "水火"],
                "layout_detected": "auto", "boxes": [], "completeness": [], "verify_path": None,
            }
            for args in (
                ["glyph", "seed", tmp, "--chars", "一二"],
                ["template", "apply", tmp, "--key", "shu", "--apply-all-glyphs"],
                ["glyph", "from-image", tmp, "--image", "x.png", "--chars", "水火"],
                ["pdf", "extract-chars", tmp, "--pdf", "x.pdf", "--chars", "水火"],
            ):
                with self.subTest(args=args), patch("hanfont.cli.trace_glyphs_from_image_detailed", return_value=traced), \
                        patch("hanfont.cli.render_pdf_page", return_value={"page": 1, "dpi": 250, "png_bytes": b""}), \
                        patch("hanfont.project._atomic_write_text", wraps=_atomic_write_text) as write, \
                        redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(["--json", *args]), 0, output.getvalue())
                    self.assertTrue(json.loads(output.getvalue())["ok"])
                    paths = [c.args[0] for c in write.call_args_list]
                    self.assertEqual(paths.count(proj.root / proj.PROJECT_FILE), 1)
                    self.assertNotIn(proj.root / proj.STYLE_TEMPLATE_FILE, paths)
                    self.assertEqual(len(paths), 3)
            saved = FontProject.load(tmp)
            self.assertEqual(saved.glyphs["一"].strokes[-1]["type"], "shu")
            self.assertEqual(saved.glyphs["火"].mode, "svg")
            for ch, reason in (("无", "not found"), ("火", "svg mode"), ("二", "out of range")):
                with redirect_stdout(io.StringIO()) as output:
                    code = main(["--json", "template", "apply", tmp, "--char", ch, "--key", "heng", "--stroke-index", "99"])
                    self.assertNotEqual(code, 0)
                    self.assertIn(reason, json.loads(output.getvalue())["error"]["message"])

    def test_reapplying_same_template_skips_unchanged_glyphs(self) -> None:
        from hanfont.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.put_glyphs(get_starter_glyphs("永明"))
            stroke = find_template(proj, "heng")["stroke"]
            first = apply_template_to_project(proj, stroke)
            self.assertEqual(first["updated_glyphs"], 2)
            with patch("hanfont.project._atomic_write_text", wraps=_atomic_write_text) as write:
                self.assertEqual(apply_template_to_project(proj, stroke), first)
                with redirect_stdout(io.StringIO()):
                    code = main(["--json", "template", "apply", tmp, "--key", "heng", "--apply-all-glyphs", "--all-type"])
                    self.assertEqual(code, 0)
                write.assert_not_called()

    def test_web_template_batch_validates_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.put_glyphs(get_starter_glyphs("一二"))
            with _studio_server(proj.root) as (port, urlopen):
                base = f"http://127.0.0.1:{port}/api"

                def apply(chars, **options):
                    return urlopen(urllib.request.Request(
                        base + "/stroke-templates",
                        data=json.dumps({"action": "apply", "key": "shu", "chars": chars, **options}).encode(),
                        headers={"Content-Type": "application/json"},
                    ))

                with urlopen(base + "/project") as response:
                    before = json.load(response)["glyphs"]
                with self.assertRaises(urllib.error.HTTPError) as error:
                    apply(["一", "无"])
                error.exception.close()
                self.assertEqual(FontProject.load(tmp).glyphs, proj.glyphs)
                with urlopen(base + "/project") as response:
                    self.assertEqual(json.load(response)["glyphs"], before)
                with patch("hanfont.project._atomic_write_text", wraps=_atomic_write_text) as write, apply(["一", "二"]) as response:
                    results = json.load(response)["results"]
                    self.assertEqual([c.args[0].name for c in write.call_args_list].count("project.json"), 1)
                with urlopen(base + "/project") as response:
                    after = json.load(response)["glyphs"]
                self.assertEqual([g["svg_path"] for g in after], [r["svg_path"] for r in results])
                self.assertEqual([g["stroke_count"] for g in after], [2, 3])
                with patch("hanfont.project._atomic_write_text", wraps=_atomic_write_text) as write:
                    with apply(["一", "二"], all_type=True) as response:
                        self.assertTrue(json.load(response)["ok"])
                    write.assert_not_called()

    def test_svg_path_diagnostics_and_valid_compact_syntax(self) -> None:
        from hanfont.svg_import import parse_svg_path_d, svg_paths_to_design_rings

        for path, message in (
            ("", "non-empty"), ("10 10", "start with M"), ("L0 0", "start with M"),
            ("M1", "'M'.*2 numbers.*end"), ("M0 0 c1 2 3Z", "'c'.*6 numbers.*3.*'Z'"),
            ("M0 0 12", "'L'.*2 numbers"), ("M0 0 Z 5", "after Z"),
            ("M0 0A1 2 3 0 0 5 6", "Unsupported.*'A'.*character 5.*Convert"),
            ("M0 0s2 4 6 8", "Unsupported.*'s'"), ("M1@2", "@.*character 3"),
            ("M0,,1", "comma"), ("M1 2,", "comma"), ("M1e999 0", "finite"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, message):
                parse_svg_path_d(path)
        contours = parse_svg_path_d("m.5,-2e1 1.+4h5v-2q1 2 3 4z l1 2z")
        self.assertEqual(contours[0][1], ("L", [(1.5, -16.0)]))
        self.assertEqual(contours[0][-2][1][-1], (9.5, -14.0))
        self.assertEqual(contours[1][:2], [("M", [(0.5, -20.0)]), ("L", [(1.5, -18.0)])])
        with self.assertRaisesRegex(ValueError, "Path #2.*'Q'"):
            svg_paths_to_design_rings(["M0 0L1 2Z", "M0 0Q1"], [0, 0, 100, 100])

    def test_svg_import_errors_preserve_existing_glyph(self) -> None:
        from hanfont.cli import main
        from hanfont.svg_import import load_svg_file

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.put_glyphs(get_starter_glyphs("一"))
            svg = Path(tmp) / "bad.svg"
            for xml, message in (
                ("<svg>", "bad.svg.*line 1"),
                ('<svg viewBox="0 0 4"/>', "bad.svg.*viewBox"),
                ('<svg width="-4px"/>', "positive"),
                ("<svg><rect/></svg>", "Convert shapes"),
            ):
                svg.write_text(xml, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    load_svg_file(svg)
            svg.write_text('<svg><path d="M1 2Z"/><path d="M0 0L5"/></svg>', encoding="utf-8")
            for args, message in (
                (["--svg-file", str(svg)], "Path #2.*'L'.*2 numbers"),
                (["--svg-path", "M0 0Z", "--viewbox", "0,0,abc,100"], "viewBox"),
                (["--svg-path", "M0 0Z", "--viewbox", "0,0,0,100"], "positive"),
            ):
                with redirect_stdout(io.StringIO()) as output:
                    code = main(["--json", "glyph", "add-svg", tmp, "--char", "一", *args])
                    self.assertNotEqual(code, 0)
                    self.assertRegex(json.loads(output.getvalue())["error"]["message"], message)
            with _studio_server(proj.root) as (port, urlopen):
                for payload, message in (
                    ({"svg_paths": ["M0 0T1 2"]}, "Path #1.*Unsupported.*'T'"),
                    ({"svg_paths": []}, "non-empty"),
                    ({"svg_paths": "M0 0Z"}, "list.*svg_paths"),
                    ({"svg_paths": ["M0 0Z"], "svg_viewbox": None}, "viewBox"),
                ):
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/glyph",
                        data=json.dumps({"char": "一", "mode": "svg", **payload}).encode(),
                        headers={"Content-Type": "application/json"},
                    )
                    with self.assertRaises(urllib.error.HTTPError) as error:
                        urlopen(req)
                    with error.exception as response:
                        self.assertEqual(response.code, 400)
                        self.assertRegex(json.load(response)["error"], message)
            self.assertEqual(FontProject.load(tmp).glyphs, proj.glyphs)
            proj.put_glyph(GlyphRecord("坏", ord("坏"), mode="svg", svg_paths=["M0 0H"]))
            with self.assertRaisesRegex(ValueError, "Glyph '坏'.*Path #1.*'H'.*1 number"):
                compile_project(proj)

    def test_ink_component_filter_and_ruler_masks(self) -> None:
        import cv2
        import numpy as np
        from hanfont.layout import suppress_page_rulers
        from hanfont.vision import _binarize_ink

        gray = np.full((500, 500), 255, dtype=np.uint8)
        gray[30:32, 30:32] = 0
        gray[100:140, 120:145] = 0
        gray[200:240, 200:225] = 0
        ink, _, _ = _binarize_ink(gray)
        self.assertEqual(ink.dtype, np.uint8)
        self.assertFalse(ink[:80].any())
        self.assertEqual(ink[110, 130], 255)
        self.assertEqual(ink[220, 210], 255)
        expected = ink.copy()
        ink[50:450, 50:52] = ink[50:450, 400:402] = 255
        ink[60:62, 60:390] = ink[420:422, 60:390] = 255
        ink[350:353, 350:353] = 255
        with patch("hanfont.layout.cv2.dilate", wraps=cv2.dilate) as dilate:
            np.testing.assert_array_equal(suppress_page_rulers(ink), expected)
            self.assertEqual(dilate.call_count, 2)
        self.assertEqual(ink[80, 50], 255)

    def test_starter_strokes_are_independent(self) -> None:
        first, second = get_starter_glyphs("一一")
        original = second.strokes[0]["p0"][0]
        first.strokes[0]["p0"][0] += 10
        self.assertEqual(second.strokes[0]["p0"][0], original)
        self.assertEqual(get_starter_glyphs("一")[0].strokes[0]["p0"][0], original)

    def test_truetype_bearings_after_compile_and_derive(self) -> None:
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        with tempfile.TemporaryDirectory() as tmp:
            proj = FontProject.create(tmp)
            proj.put_glyphs(get_starter_glyphs("永一"))
            proj.put_glyph(GlyphRecord(" ", 32, advance_width=500))
            outputs = compile_project(proj, formats=(".TTF", "woff2"))["outputs"]
            base = outputs["ttf"]["path"]
            # The composite precedes its component in glyph order.
            composite = Path(tmp) / "composite.ttf"
            with TTFont(base) as font:
                cmap = font.getBestCmap()
                parent, component = cmap[ord("一")], cmap[ord("永")]
                pen = TTGlyphPen(font.getGlyphSet())
                pen.addComponent(component, (1, 0, 0, 1, 100, 0))
                font["glyf"][parent] = pen.glyph()
                font["hmtx"][parent] = (1000, font["glyf"][component].xMin + 100)
                font.save(composite)

            derived = Path(tmp) / "scaled.ttf"
            overrides = FontProject.create(Path(tmp) / "overrides")
            overrides.put_glyphs(get_starter_glyphs("十"))
            derive_font(composite, derived, scale_x=0.75, override_project=overrides)

            for path in (base, outputs["woff2"]["path"], derived):
                with self.subTest(path=path), TTFont(path) as font:
                    cmap = font.getBestCmap()
                    self.assertEqual(font["hmtx"][cmap[32]][1], 0)
                    for ch in ("永一十" if path == derived else "永一"):
                        name = cmap[ord(ch)]
                        xmin = font["glyf"][name].xMin
                        self.assertGreater(xmin, 0)
                        self.assertEqual(font["hmtx"][name][1], xmin)

    def test_invalid_build_formats_cli_and_web(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            FontProject.create(root)
            proc = subprocess.run(
                [sys.executable, "-m", "hanfont", "--json", "build", tmp, "--formats", "ttf,otff"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("otff", json.loads(proc.stdout)["error"]["message"])
            with _studio_server(root) as (port, urlopen):
                for formats in ([], ["otff"], ["ttf", None], "ttf"):
                    with self.subTest(formats=formats):
                        req = urllib.request.Request(
                            f"http://127.0.0.1:{port}/api/build",
                            data=json.dumps({"formats": formats}).encode(),
                            headers={"Content-Type": "application/json"},
                        )
                        with self.assertRaises(urllib.error.HTTPError) as error:
                            urlopen(req)
                        with error.exception as response:
                            self.assertEqual(response.code, 400)
                            self.assertIn("formats", json.load(response)["error"])
            self.assertFalse(list((root / FontProject.BUILD_DIR).iterdir()))

    def test_failed_glyph_preview_preserves_saved_glyph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = FontProject.create(root)
            proj.put_glyphs(get_starter_glyphs("一"))
            with _studio_server(root) as (port, urlopen):
                base = f"http://127.0.0.1:{port}/api"
                with urlopen(base + "/project") as response:
                    before = json.load(response)["glyphs"]
                req = urllib.request.Request(
                    base + "/glyph",
                    data=json.dumps({"char": "一", "strokes": [{"type": "invalid"}]}).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urlopen(req)
                with error.exception as response:
                    self.assertEqual(response.code, 400)
                    self.assertIn("invalid", json.load(response)["error"])
                self.assertEqual(FontProject.load(root).glyphs["一"], proj.glyphs["一"])
                with urlopen(base + "/project") as response:
                    self.assertEqual(json.load(response)["glyphs"], before)

    def test_subpixel_contours_preserve_hole_and_interpolation(self) -> None:
        import numpy as np
        from hanfont.vision import _extract_subpixel_contours

        field = np.zeros((48, 48), dtype=np.float32)
        field[4:44, 4:44] = 1.0
        field[10:38, 10:38] = 0.0
        outer, hole = _extract_subpixel_contours(field, level=0.25)
        self.assertFalse(outer[1])
        self.assertTrue(hole[1])
        for (points, _), size, low, high in ((outer, 160, 3.25, 43.75), (hole, 112, 9.75, 37.25)):
            self.assertEqual(len(points), size)
            np.testing.assert_array_equal(points.min(axis=0), [low, low])
            np.testing.assert_array_equal(points.max(axis=0), [high, high])

    def test_version_and_presets(self) -> None:
        self.assertEqual(__version__, "1.2.2")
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
            with _studio_server(root) as (port, urlopen):
                with urlopen(f"http://127.0.0.1:{port}/api/project") as r:
                    data = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(data["ok"])
                    self.assertEqual(data["version"], "1.2.2")
                    self.assertEqual(len(data["glyphs"]), 4)

                with urlopen(f"http://127.0.0.1:{port}/api/specimen-paths?text=%E6%B0%B8%E6%98%8E") as r:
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
                with urlopen(req) as r:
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
                with urlopen(add_svg_req) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])
                conv_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/glyph/convert-svg",
                    data=json.dumps({"char": "测"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(conv_req) as r:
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
                with urlopen(prev_req) as r:
                    pr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(pr["ok"])
                    self.assertTrue(pr["svg_path"].startswith("M "))



    def test_v11_pdf_column_first_detection_snap_and_batch_api(self) -> None:
        from PIL import Image, ImageDraw, ImageFont
        from hanfont.sources import inspect_pdf, render_pdf_page
        from hanfont.vision import detect_image_layout, snap_crop_box

        with tempfile.TemporaryDirectory(prefix="hf_v11_") as tmp:
            tmp_p = Path(tmp)
            # 1. Compile a real TTF from starter glyphs so we can render crisp multi-column Chinese PDF
            src_proj = FontProject.create(tmp_p / "src", family_name="PdfSrc", preset="songti")
            src_proj.put_glyphs(get_starter_glyphs("永明汉字造设计韵"))
            bres = compile_project(src_proj, formats=("ttf",))
            ttf_path = Path(bres["outputs"]["ttf"]["path"])
            pil_font = ImageFont.truetype(str(ttf_path), size=110)

            # Build a 2-column vertical RTL page with ancient-book thin vertical divider lines (界栏)
            W, H = 900, 1000
            page_im = Image.new("RGB", (W, H), (255, 255, 255))
            draw = ImageDraw.Draw(page_im)
            # Thin outer frame + column divider (界栏)
            draw.rectangle([90, 60, 810, 920], outline=(20, 20, 20), width=3)
            draw.line([(450, 60), (450, 920)], fill=(20, 20, 20), width=3)

            col1_chars = "永明汉字"  # Right column (col 1 in vertical_rtl)
            col2_chars = "造设计韵"  # Left column (col 2 in vertical_rtl)
            for idx, ch in enumerate(col1_chars):
                draw.text((575, 110 + idx * 190), ch, fill=(10, 10, 10), font=pil_font)
            for idx, ch in enumerate(col2_chars):
                draw.text((215, 110 + idx * 190), ch, fill=(10, 10, 10), font=pil_font)

            pdf_path = tmp_p / "ancient_sample.pdf"
            page_im.save(str(pdf_path), "PDF", resolution=150.0)

            # 2. Inspect & render PDF
            info = inspect_pdf(pdf_path=pdf_path)
            self.assertEqual(info["page_count"], 1)
            rendered = render_pdf_page(pdf_path=pdf_path, page=1, dpi=200)
            self.assertGreater(rendered["width"], 400)

            # 3. Column-first detection with ruler suppression & radical protection
            overlay_png = tmp_p / "overlay.png"
            det = detect_image_layout(
                image_bytes=rendered["png_bytes"],
                layout="vertical_rtl",
                remove_rulers=True,
                overlay_out=overlay_png,
            )
            self.assertEqual(det["layout_detected"], "vertical_rtl")
            self.assertEqual(len(det["columns"]), 2)
            self.assertEqual(det["columns"][0]["char_count"], 4)
            self.assertEqual(det["columns"][1]["char_count"], 4)
            self.assertEqual(len(det["boxes"]), 8)
            self.assertTrue(overlay_png.exists() and overlay_png.stat().st_size > 1000)

            # 4. Border-touch auto-expand test (intentionally clip right 18% of first box)
            bx, by, bw, bh = det["boxes"][0]
            clipped_box = [bx, by, max(10, int(bw * 0.82)), bh]
            snapped = snap_crop_box(box=clipped_box, image_bytes=rendered["png_bytes"], auto_expand=True)
            self.assertGreaterEqual(snapped["box"][2], bw)
            self.assertEqual(snapped["diagnostics"]["clipped_edges"], [])

            # 5. CLI deterministic PDF pipeline: info -> detect -> extract-style -> extract-chars
            dst_dir = tmp_p / "dst_proj"
            FontProject.create(dst_dir, family_name="PdfOut", preset="songti")
            verify_png = tmp_p / "verify.png"

            p_info = subprocess.run(
                [sys.executable, "-m", "hanfont", "--json", "pdf", "info", str(pdf_path)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_info.returncode, 0, p_info.stdout + p_info.stderr)
            self.assertEqual(json.loads(p_info.stdout)["data"]["page_count"], 1)

            p_ext = subprocess.run(
                [
                    sys.executable, "-m", "hanfont", "--json",
                    "pdf", "extract-chars", str(dst_dir),
                    "--pdf", str(pdf_path), "--page", "1", "--dpi", "200",
                    "--layout", "vertical_rtl", "--columns", "1,2",
                    "--chars", "永明汉字造设计韵",
                    "--verify-out", str(verify_png),
                ],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p_ext.returncode, 0, p_ext.stdout + p_ext.stderr)
            ext_data = json.loads(p_ext.stdout)["data"]
            self.assertEqual(ext_data["added_count"], 8)
            self.assertTrue(ext_data["completeness"]["all_ok"])
            self.assertTrue(verify_png.exists() and verify_png.stat().st_size > 1000)

            # 6. Web Studio /api/vision/* endpoints
            with _studio_server(dst_dir) as (port, urlopen):
                pdf_b64 = "data:application/pdf;base64," + base64.b64encode(pdf_path.read_bytes()).decode("ascii")
                req_pdf = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/vision/load-pdf",
                    data=json.dumps({"pdf_base64": pdf_b64, "page": 1, "dpi": 200}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req_pdf) as r:
                    pr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(pr["ok"])
                    self.assertEqual(pr["page_count"], 1)
                    img_b64 = pr["image_base64"]
                    pdf_id = pr["pdf_id"]

                # Re-fetch via cached pdf_id
                req_pdf2 = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/vision/load-pdf",
                    data=json.dumps({"pdf_id": pdf_id, "page": 1, "dpi": 180}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req_pdf2) as r:
                    self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

                # Detect layout via API
                req_det = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/vision/detect-layout",
                    data=json.dumps({"image_base64": img_b64, "layout": "vertical_rtl"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req_det) as r:
                    dr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(dr["ok"])
                    self.assertEqual(len(dr["columns"]), 2)
                    col1_bbox = dr["columns"][0]["bbox"]

                # Multi-char synchronous vectorization via items (1 whole column box -> 4 chars!)
                req_tr = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/glyph/from-image",
                    data=json.dumps({
                        "image_base64": img_b64,
                        "layout": "vertical_rtl",
                        "items": [{"box": col1_bbox, "chars": "永明汉字"}],
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req_tr) as r:
                    tr = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(tr["ok"])
                    self.assertEqual(len(tr["added"]), 4)
                    self.assertTrue(tr["completeness"]["all_ok"])

                # Style extraction from selected column box
                req_st = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/master/extract-template",
                    data=json.dumps({
                        "image_base64": img_b64,
                        "layout": "vertical_rtl",
                        "boxes": [col1_bbox],
                        "apply": True,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req_st) as r:
                    st_r = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(st_r["ok"])
                    self.assertGreaterEqual(st_r["analysis"]["segmented_char_count"], 4)



    def test_v11_low_node_polygon_convert_and_simplify(self) -> None:
        from hanfont.svg_import import simplify_polygon_ring, svg_paths_to_design_rings

        with tempfile.TemporaryDirectory(prefix="hf_nodes_") as tmp:
            root = Path(tmp) / "proj"
            proj = FontProject.create(root, preset="songti")
            proj.put_glyphs(get_starter_glyphs("永"))
            png_path = Path(tmp) / "yong.png"
            render_specimen_png(proj, "永", png_path, font_size=180)
            traced = trace_glyphs_from_image(chars="永", image_path=png_path, simplify=1.6, smooth=0.22)
            rings = svg_paths_to_design_rings(traced[0].svg_paths, traced[0].svg_viewbox)
            self.assertGreaterEqual(len(rings), 1)
            total_nodes = sum(len(r) for r in rings)
            # Default high-fidelity conversion preserves ancient-book detail while remaining editable
            self.assertGreaterEqual(total_nodes, 40)
            self.assertLess(total_nodes, 300, f"Unexpected node count for traced 永: {total_nodes}")

            # Verify on-demand simplification further reduces nodes cleanly via HTTP API
            with _studio_server(root) as (port, urlopen):
                poly_strokes = [{"type": "polygon", "points": [[x, y] for x, y in r], "weight": 1.0} for r in rings]
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/glyph/simplify-nodes",
                    data=json.dumps({
                        "strokes": poly_strokes,
                        "tolerance": 16.0,
                        "min_edge": 24.0,
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req) as r:
                    res = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(res["ok"])
                    self.assertLessEqual(res["after_nodes"], res["before_nodes"])
                    self.assertTrue(res["svg_path"].startswith("M "))


    def test_v11_yellow_paper_dark_margin_no_black_box_and_exact_crop(self) -> None:
        """Regression: scanned ancient-book PDF with dark border + yellowed paper must NOT produce a black background outline, and auto_expand=False must respect exact user box."""
        import cv2
        import numpy as np
        from hanfont.svg_import import parse_svg_path_d
        from hanfont.vision import trace_glyphs_from_image_detailed

        with tempfile.TemporaryDirectory(prefix="hf_ancient_") as tmp:
            # Synthesize a scanned ancient-book page:
            # - 30px black scanner border around the outside (gray=15)
            # - Yellowed/aged paper interior (gray=185) + white outer strip on left (gray=250)
            # - Dark ink character (gray=30) inside box (120, 120, 120, 120)
            # - Adjacent character right next to it at x=252 to test auto_expand=False doesn't swallow it
            page = np.full((420, 420), 185, dtype=np.uint8)
            page[:30, :] = 15
            page[-30:, :] = 15
            page[:, :30] = 15
            page[:, -30:] = 15
            page[30:390, 30:70] = 250  # bright white scan margin that pushes global Otsu up

            # Draw a crisp '+' character inside [120, 120, 120, 120]
            cv2.rectangle(page, (145, 172), (215, 188), 28, -1)
            cv2.rectangle(page, (172, 140), (188, 220), 28, -1)
            # Adjacent ink just outside the box
            cv2.rectangle(page, (244, 150), (262, 210), 28, -1)

            img_path = Path(tmp) / "ancient_scan.png"
            cv2.imwrite(str(img_path), page)

            user_box = [120, 120, 120, 120]
            res = trace_glyphs_from_image_detailed(
                items=[{"box": user_box, "chars": "十"}],
                image_path=img_path,
                auto_expand=False,
                remove_rulers=True,
            )
            # 1. Exact box preserved (no auto-expansion / over-cropping)
            self.assertEqual(res["boxes"][0], user_box)

            # 2. No solid black rectangular background outline:
            #    parsed contour bbox should match the inner '+' (roughly 58%-70% of 1000 UPM), NOT ~860x860 full crop box
            rec = res["records"][0]
            self.assertEqual(len(rec.svg_paths), 1, f"Expected single '+' outer contour, got {len(rec.svg_paths)}")
            xs, ys = [], []
            for d in rec.svg_paths:
                for ct in parse_svg_path_d(d):
                    for _op, pts in ct:
                        for px, py in pts:
                            xs.append(px)
                            ys.append(py)
            span_x = max(xs) - min(xs)
            span_y = max(ys) - min(ys)
            self.assertLess(span_x, 750.0, f"Spurious background box detected (span_x={span_x:.1f})")
            self.assertLess(span_y, 750.0, f"Spurious background box detected (span_y={span_y:.1f})")
            self.assertGreater(span_x, 350.0)
            self.assertGreater(span_y, 350.0)


    def test_v11_single_column_multi_char_with_radicals_and_broken_ruler(self) -> None:
        """Regression: single-column multi-char segmentation on yellowed ancient-book scan with broken vertical ruler + left-right & top-bottom split radicals."""
        import cv2
        import numpy as np
        from hanfont.vision import detect_image_layout, trace_glyphs_from_image_detailed

        with tempfile.TemporaryDirectory(prefix="hf_col_") as tmp:
            page = np.full((760, 480), 188, dtype=np.uint8)
            page[:25, :] = 18
            page[-25:, :] = 18
            page[:, :25] = 18
            page[:, -25:] = 18
            page[25:735, 25:75] = 252  # bright white edge to skew global Otsu

            # Column box around x=180..300, y=70..690
            col_x0, col_y0, col_w, col_h = 180, 70, 120, 620
            # Broken vertical ruler line inside left edge of column box (x=184)
            for seg_y in range(80, 670, 55):
                cv2.line(page, (184, seg_y), (184, min(680, seg_y + 42)), 40, 2)

            # 5 characters stacked vertically at y centers: 130, 250, 370, 490, 610 (each ~82x82)
            expected_centers_y = []
            for idx in range(5):
                cy = 130 + idx * 120
                expected_centers_y.append(cy)
                if idx in (0, 3):
                    # Left-right split radical character (like 明/汉)
                    cv2.rectangle(page, (205, cy - 38), (232, cy + 38), 26, -1)
                    cv2.rectangle(page, (250, cy - 38), (282, cy + 38), 26, -1)
                elif idx in (1, 4):
                    # Top-bottom split radical character (like 字/思/古) with internal horizontal gap
                    cv2.rectangle(page, (206, cy - 38), (280, cy - 8), 26, -1)
                    cv2.rectangle(page, (206, cy + 8), (280, cy + 38), 26, -1)
                else:
                    # Single connected character (cross)
                    cv2.rectangle(page, (205, cy - 10), (282, cy + 10), 26, -1)
                    cv2.rectangle(page, (234, cy - 38), (254, cy + 38), 26, -1)

            img_path = Path(tmp) / "single_col.png"
            cv2.imwrite(str(img_path), page)

            col_box = [col_x0, col_y0, col_w, col_h]
            info = detect_image_layout(
                image_path=img_path,
                layout="vertical_rtl",
                crop=col_box,
                remove_rulers=True,
                expected_count=5,
            )
            self.assertEqual(len(info["columns"]), 1, f"Single column should not split into {len(info['columns'])} columns")
            self.assertEqual(len(info["boxes"]), 5)
            for idx, (bx, by, bw, bh) in enumerate(info["boxes"]):
                mid_y = by + bh / 2.0
                self.assertAlmostEqual(mid_y, expected_centers_y[idx], delta=12.0, msg=f"Char #{idx+1} misaligned: {(bx, by, bw, bh)}")
                self.assertGreaterEqual(bw, 65, f"Char #{idx+1} width clipped (left-right radical split?): {bw}")
                self.assertGreaterEqual(bh, 65, f"Char #{idx+1} height clipped (top-bottom radical split?): {bh}")

            traced = trace_glyphs_from_image_detailed(
                items=[{"box": col_box, "chars": "天地玄黄宇"}],
                image_path=img_path,
                layout="vertical_rtl",
                remove_rulers=True,
                auto_expand=False,
            )
            self.assertEqual(len(traced["records"]), 5)
            self.assertEqual("".join(r.char for r in traced["records"]), "天地玄黄宇")


    def test_v12_polygon_as_basic_stroke_template_and_custom_node_count(self) -> None:
        """v1.2.0: save vectorized polygon outline as a basic stroke template & resample strokes to exact custom node counts."""
        from hanfont.stroke_templates import (
            apply_template_to_glyph,
            apply_template_to_project,
            save_user_template,
        )
        from hanfont.strokes import stroke_outline_rings

        with tempfile.TemporaryDirectory(prefix="hf_v12_") as tmp:
            root = Path(tmp) / "proj"
            proj = FontProject.create(root, preset="songti")
            proj.put_glyphs(get_starter_glyphs("一二三十"))

            # 1. Custom node count resampling on parametric strokes & polygon strokes
            sample_heng = {"type": "heng", "p0": [200, 500], "p1": [800, 500], "weight": 1.0, "serif": True}
            for target_n in (8, 20, 48):
                rings = stroke_outline_rings(sample_heng, style=proj.style, samples_per_ring=target_n)
                self.assertEqual(len(rings), 1)
                self.assertEqual(len(rings[0]), target_n, f"Expected exact {target_n} nodes, got {len(rings[0])}")

            # 2. Save a vectorized polygon outline as a 'heng' basic stroke template
            traced_heng_poly = {
                "type": "polygon",
                "points": [[180, 470], [500, 462], [820, 455], [840, 515], [500, 518], [180, 520]],
                "weight": 1.0,
            }
            saved = save_user_template(
                proj,
                key="ancient_heng_1",
                name_zh="古籍长横",
                stroke=traced_heng_poly,
                target_type="heng",
            )
            self.assertEqual(saved["target_type"], "heng")
            self.assertEqual(saved["node_count"], 6)
            self.assertTrue(saved["preview_svg"].startswith("M "))
            self.assertIn("p0", saved["stroke"])
            self.assertIn("p1", saved["stroke"])
            self.assertEqual(saved["stroke"]["base_type"], "heng")

            # 3. Sync that vectorized polygon template across ALL 'heng' strokes in the project
            summary = apply_template_to_project(proj, saved["stroke"])
            self.assertGreaterEqual(summary["updated_glyphs"], 4)
            self.assertGreaterEqual(summary["updated_strokes"], 7)
            # Verify '一' now has a polygon stroke tagged base_type='heng' mapped to its span
            yi_st = proj.glyphs["一"].strokes[0]
            self.assertEqual(yi_st["type"], "polygon")
            self.assertEqual(yi_st["base_type"], "heng")
            self.assertEqual(len(yi_st["points"]), 6)

            # 4. Verify HTTP API endpoints: /api/stroke/resample-nodes & /api/stroke-templates (save + insert)
            with _studio_server(root) as (port, urlopen):
                # Resample parametric stroke to 32 nodes
                req1 = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/stroke/resample-nodes",
                    data=json.dumps({"stroke": sample_heng, "node_count": 32}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req1) as r:
                    r1 = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(r1["ok"])
                    self.assertEqual(r1["node_count"], 32)
                    self.assertEqual(r1["stroke"]["type"], "polygon")
                    self.assertEqual(r1["stroke"]["base_type"], "heng")
                    self.assertEqual(len(r1["stroke"]["points"]), 32)

                # Downsample that 32-node polygon to 12 nodes
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/stroke/resample-nodes",
                    data=json.dumps({"stroke": r1["stroke"], "node_count": 12}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req2) as r:
                    r2 = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(r2["ok"])
                    self.assertEqual(r2["node_count"], 12)
                    self.assertEqual(len(r2["stroke"]["points"]), 12)

                # Insert saved polygon template into glyph '十'
                before_cnt = len(proj.glyphs["十"].strokes)
                req3 = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/stroke-templates",
                    data=json.dumps({"action": "insert", "key": "ancient_heng_1", "char": "十"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req3) as r:
                    r3 = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(r3["ok"])
                    self.assertEqual(len(r3["glyph"]["strokes"]), before_cnt + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
