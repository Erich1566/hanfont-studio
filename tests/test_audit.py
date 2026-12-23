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
        fb.setupPost()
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
