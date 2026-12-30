"""Small independent outline fixtures for the quality gate."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from hanfont.audit import AuditConfig, audit_font
from hanfont.cli import main


def rectangle(width, height=500, x=0):
    return [(x, 0), (x, height), (x + width, height), (x + width, 0)]


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "fixture.ttf"

    def build(self, **shapes):
        fb = FontBuilder(1000, isTTF=True)
        outlines = {".notdef": [], "space": [], **shapes}
        fb.setupGlyphOrder(list(outlines))
        fb.setupCharacterMap({32: "space", **{ord(c): c for c in shapes}})
        glyphs = {}
        metrics = {}
        for name, points in outlines.items():
            pen = TTGlyphPen(None)
            if points:
                pen.moveTo(points[0])
                for p in points[1:]:
                    pen.lineTo(p)
                pen.closePath()
            glyphs[name] = pen.glyph()
            metrics[name] = (1000, min((x for x, _ in points), default=0))
        fb.setupGlyf(glyphs)
        fb.setupHorizontalMetrics(metrics)
        fb.setupHorizontalHeader(ascent=800, descent=-200)
        fb.setupNameTable({"familyName": "Fixture", "styleName": "Regular"})
        fb.setupOS2()
        # Fixture keys are Unicode characters, not PostScript glyph names.
        fb.setupPost(keepGlyphNames=False)
        fb.save(self.path)

    def cli(self, *flags):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["inspect", str(self.path), "--json", *flags])
        return code, json.loads(output.getvalue())

    def test_outline_checks(self):
        self.build(A=rectangle(400), B=[], C=[(0, 0), (0, 100)],
                   D=rectangle(1200, x=-100), E=rectangle(1, 1))
        report = audit_font(self.path)
        checks = report["checks"]
        self.assertEqual(report["exempt"], 1)
        self.assertEqual([i["char"] for i in checks["blank"]["issues"]], ["B"])
        defects = checks["degenerate"]["issues"]
        self.assertEqual([i["char"] for i in defects], ["C", "E"])
        self.assertIn("zero_width", defects[0]["reasons"])
        self.assertIn("too_few_points", defects[0]["reasons"])
        self.assertEqual(defects[1]["reasons"], ["tiny_area"])
        self.assertEqual(checks["overflow"]["issues"], [
            dict(codepoint="U+0044", char="D", reasons=["left", "right"])])
        self.assertEqual(checks["gray"]["status"], "insufficient")
        render = checks["render"]
        if render["status"] != "skipped":
            blanks = {i["char"]: i["reasons"] for i in render["issues"]}
            self.assertEqual(len(blanks["B"]), 3)
            self.assertNotIn("A", blanks)
            self.assertNotIn(" ", blanks)

    def test_issue_limit_and_unavailable_renderer(self):
        self.build(A=[], B=[])
        with patch.dict("sys.modules", {"PIL": None}):
            checks = audit_font(self.path, AuditConfig(issue_limit=1))["checks"]
        self.assertEqual(checks["blank"]["count"], 2)
        self.assertEqual(len(checks["blank"]["issues"]), 1)
        self.assertTrue(checks["blank"]["truncated"])
        self.assertEqual(checks["render"]["status"], "skipped")
        self.assertTrue(checks["render"]["reason"])

    def test_gray_distribution(self):
        self.build(**dict.fromkeys("ABCDE", rectangle(400)))
        uniform = audit_font(self.path)["checks"]["gray"]
        self.assertEqual(uniform["overall"]["cv"], 0)
        self.build(A=rectangle(100), B=rectangle(100), C=rectangle(400),
                   D=rectangle(900), E=rectangle(900))
        mixed = audit_font(self.path)["checks"]["gray"]
        self.assertEqual(mixed["status"], "fail")
        self.assertGreater(mixed["overall"]["cv"], uniform["overall"]["cv"])
        for band, n, avg in [("sparse", 2, .05), ("medium", 1, .2), ("dense", 2, .45)]:
            stats = mixed["groups"][band]
            self.assertEqual(stats["n"], n)
            self.assertAlmostEqual(stats["mean"], avg)
            self.assertEqual(stats["stddev"], 0 if n > 1 else None)
        self.assertEqual(self.cli("--strict", "--max-gray-cv", "1")[0], 0)

    def test_render_all_exceeds_default_sample_limit(self):
        chars = "".join(chr(0x4E00 + i) for i in range(100))
        self.build(**dict.fromkeys(chars, rectangle(400)))
        for flags, expected in [((), 64), (("--render-all",), 100)]:
            code, result = self.cli("--strict", *flags)
            self.assertEqual(code, 0)
            self.assertEqual(result["data"]["audit"]["checks"]["render"]["checked"], expected)

    def test_summary_collects_all_failures_in_both_modes(self):
        self.build(森=rectangle(1, 1), A=rectangle(1200, x=-100))
        target = self.path.with_suffix(".txt")
        target.write_text("森學學", encoding="utf-8")
        for mode, expected in [("--audit", 0), ("--strict", 1)]:
            flags = [mode, "--charset", str(target), "--render-all"]
            code, result = self.cli(*flags)
            data = result["data"]
            self.assertEqual(code, expected)
            self.assertEqual(result["ok"], code == 0)
            self.assertEqual(data["summary"]["strict"], mode == "--strict")
            self.assertFalse(data["summary"]["passed"])
            self.assertEqual(data["summary"]["eligible"], 2)  # space exempt
            failed = data["summary"]["failed_checks"]
            self.assertTrue({"degenerate", "overflow", "coverage"} <= set(failed))
            self.assertEqual(len(failed), len(set(failed)))
            self.assertEqual(data["audit"]["checks"]["degenerate"]["issues"][0]["codepoint"], "U+68EE")
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["inspect", str(self.path), *flags]), expected)
            self.assertIn("Failed checks: " + ", ".join(failed), out.getvalue())
            self.assertIn("U+68EE 森 tiny_area", out.getvalue())
            self.assertIn("U+5B78 學 × 2", out.getvalue())

    def test_incomplete_full_render_fails_even_if_sample_passed(self):
        self.build(A=rectangle(400), B=rectangle(400))
        with patch("hanfont.audit._render", return_value=dict(status="pass", checked=1)):
            code, result = self.cli("--strict", "--render-all")
            self.assertEqual(code, 1)
            self.assertFalse(result["ok"])
            self.assertEqual(result["data"]["summary"]["failed_checks"], ["render"])
            self.assertEqual(self.cli("--strict")[0], 0)

    def test_measurement_error_identifies_non_bmp_glyph(self):
        self.build(**{"𠀀": rectangle(400)})
        with patch("hanfont.audit._measure", side_effect=ValueError("bad outline")):
            code, result = self.cli("--audit")
        self.assertEqual(code, 1)
        self.assertFalse(result["ok"])
        self.assertNotIn("data", result)
        error = result["error"]
        self.assertEqual((error["check"], error["codepoint"], error["char"]), ("outline", "U+20000", "𠀀"))
        self.assertTrue(error["glyph"])
        self.assertIn("bad outline", error["message"])

    def test_cli_gate_and_errors(self):
        self.build(A=rectangle(400), B=[])
        code, result = self.cli("--strict")
        self.assertNotEqual(code, 0)
        self.assertFalse(result["ok"])
        self.assertEqual(result["data"]["audit"]["checks"]["blank"]["count"], 1)
        self.assertEqual(self.cli("--audit")[0], 0)
        self.assertNotIn("audit", self.cli()[1]["data"])
        self.build(**dict.fromkeys("ABCDE", rectangle(400)))
        code, result = self.cli("--strict")
        self.assertEqual(code, 0)
        self.assertTrue(result["ok"])
        self.assertTrue(result["data"]["audit"]["passed"])
        self.assertEqual(self.cli("--strict", "--min-contour-area", ".25")[0], 1)
        for bad in ("nan", "-1", "bad"):
            code, result = self.cli("--max-gray-cv", bad)
            self.assertNotEqual(code, 0)
            self.assertIn("error", result)
