import io
import json
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hanfont.cli import main
from hanfont.compiler import compile_project
from hanfont.compose import compose
from hanfont.inspector import inspect_font
from hanfont.project import FontProject, GlyphRecord


class CoverageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        project = FontProject.create(tmp.name)
        project.put_glyphs([compose("湖"), compose("𠀀", "⿰日月"), GlyphRecord("白", ord("白"))])
        self.ttf = Path(compile_project(project, ["ttf"], allow_blank=True)["outputs"]["ttf"]["path"])
        self.target = Path(tmp.name) / "字表.txt"

    def inspect(self, text, *flags, font=None):
        self.target.write_text(text, encoding="utf-8-sig")
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", "inspect", str(font or self.ttf), "--charset", str(self.target), *flags])
        return code, json.loads(out.getvalue())

    def test_bom_repetitions_non_bmp_and_blank_mapping(self):
        self.assertNotIn("coverage", inspect_font(self.ttf))
        code, res = self.inspect("湖𠀀湖\n𪚥 白\t學学學", "--audit")
        self.assertEqual(code, 0)
        cov = res["data"]["coverage"]
        self.assertEqual((cov["mapped"], cov["required"], cov["complete"]), (3, 6, False))
        self.assertEqual(cov["missing"], [
            {"char": "𪚥", "codepoint": "U+2A6A5", "occurrences": 1},
            {"char": "學", "codepoint": "U+5B78", "occurrences": 2},
            {"char": "学", "codepoint": "U+5B66", "occurrences": 1},
        ])
        self.assertEqual(cov["font_sha256"], sha256(self.ttf.read_bytes()).hexdigest())
        self.assertEqual(cov["target_sha256"], sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual(res["data"]["audit"]["checks"]["blank"]["count"], 1)
        self.assertEqual(self.inspect("白", "--strict")[0], 1)

    def test_strict_missing_and_full_render(self):
        project = FontProject.load(self.target.parent)
        project.delete_glyph("白")
        compile_project(project, ["ttf"])
        code, res = self.inspect("湖學", "--strict")
        self.assertEqual(code, 1)
        self.assertFalse(res["ok"])
        self.assertTrue(res["data"]["audit"]["passed"])
        self.assertFalse(res["data"]["coverage"]["complete"])
        self.assertEqual(res["data"]["summary"]["failed_checks"], ["coverage"])
        code, res = self.inspect("湖𠀀", "--strict", "--render-all")
        self.assertEqual(code, 0)
        self.assertEqual(res["data"]["summary"], dict(strict=True, render_all=True, eligible=2,
                                                    passed=True, failed_checks=[]))
        self.assertEqual(res["data"]["audit"]["checks"]["render"]["checked"], 2)
        with patch("hanfont.audit._render", return_value={"status": "skipped"}):
            code, res = self.inspect("湖", "--strict", "--render-all")
            self.assertEqual(code, 1)
            self.assertEqual(res["data"]["summary"]["failed_checks"], ["render"])
            self.assertEqual(self.inspect("湖", "--strict")[0], 0)

    def test_text_summary_reports_strict_failure_on_missing_target(self):
        project = FontProject.load(self.target.parent)
        project.delete_glyph("白")
        compile_project(project, ["ttf"])
        self.target.write_text("湖學學", encoding="utf-8")
        with redirect_stdout(io.StringIO()) as out:
            code = main(["inspect", str(self.ttf), "--charset", str(self.target), "--strict"])
        self.assertEqual(code, 1)
        self.assertIn("Strict inspection FAIL", out.getvalue())
        self.assertIn("Target coverage 1/2", out.getvalue())
        self.assertIn("U+5B78 學 × 2", out.getvalue())

    def test_full_render_and_non_bmp_inventory_across_formats(self):
        project = FontProject.load(self.target.parent)
        project.delete_glyph("白")
        outputs = compile_project(project)["outputs"]
        for fmt in ("ttf", "otf", "woff2"):
            with self.subTest(fmt=fmt):
                font = outputs[fmt]["path"]
                code, res = self.inspect("𠀀湖𠀀", "--strict", "--render-all", font=font)
                self.assertEqual(code, 0, res)
                data = res["data"]
                self.assertEqual((data["flavor"], data["glyph_count"]), (fmt, 3))
                self.assertEqual(data["coverage"]["mapped"], 2)
                self.assertTrue(data["summary"]["passed"])
                self.assertEqual(data["audit"]["checks"]["render"]["checked"], 2)

    def test_empty_or_variation_sequence_rejected(self):
        for text in (" \n", "湖\U000e0100", "日\ufe00"):
            code, res = self.inspect(text)
            self.assertNotEqual(code, 0)
            self.assertIn("error", res)
            if text.strip():
                self.assertIn(f"U+{ord(text[-1]):04X}", res["error"]["message"])
