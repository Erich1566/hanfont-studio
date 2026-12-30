import io
import json
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fontTools.ttLib import TTFont

from hanfont.cli import main
from hanfont.compiler import compile_project
from hanfont.compose import compose
from hanfont.project import FontProject, GlyphRecord


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = FontProject.create(self.root)
        self.out = self.root / "导出"

    def build(self, *flags, stem="试拼"):
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", "build", str(self.root), "--out", str(self.out), "--stem", stem, *flags])
        result = json.loads(out.getvalue())
        self.assertEqual(result["ok"], code == 0)
        return code, result

    def test_stem_cannot_redirect_output_or_overwrite_another_file(self):
        self.project.put_glyph(compose("湖"))
        previous = self.root / "试拼.ttf"
        previous.write_bytes(b"previous ttf")
        for stem in ("../试拼", str(self.root / "试拼"), r"..\试拼", r"C:试拼",
                     "sub/name", "", "  ", ".", "..", " .. ", "试\0拼"):
            with self.subTest(stem=stem):
                code, result = self.build("--formats", "ttf", stem=stem)
                self.assertEqual(code, 1)
                self.assertEqual(result["error"]["code"], "ValueError")
                self.assertRegex(result["error"]["message"], "--stem.*--out")
                self.assertEqual(previous.read_bytes(), b"previous ttf")
                self.assertFalse(self.out.exists())

    def test_filename_stem_preserves_unicode_spaces_and_dots(self):
        self.project.put_glyph(compose("湖"))
        result = compile_project(self.project, ["ttf"], out_dir=self.out, stem="试拼 v1.2")
        expected = self.out / "试拼 v1.2.ttf"
        self.assertEqual(Path(result["outputs"]["ttf"]["path"]), expected.resolve())
        self.assertTrue(expected.is_file())

    def test_missing_before_render_and_successful_retry(self):
        self.project.put_glyph(compose("湖"))
        target = self.root / "目标.txt"
        target.write_text("湖\n𠀀學學", encoding="utf-8-sig")
        flags = ("--charset", str(target), "--formats", "ttf")
        with patch("hanfont.compiler.glyph_to_upm_contours") as render:
            code, result = self.build(*flags)
            render.assert_not_called()
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["missing"], [
            dict(char="𠀀", codepoint="U+20000", occurrences=1),
            dict(char="學", codepoint="U+5B78", occurrences=2)])
        self.assertFalse(self.out.exists())
        target.write_text("湖\n𠀀", encoding="utf-8")
        self.project.put_glyphs([compose("𠀀", "⿰日月"), GlyphRecord(" ", 32)])
        code, result = self.build(*flags)
        self.assertEqual(code, 0, result)
        with TTFont(result["data"]["outputs"]["ttf"]["path"]) as font:
            self.assertEqual(set(font.getBestCmap()), {32, ord("湖"), 0x20000})

    def test_empty_project_and_empty_outlines_are_blocked(self):
        self.assertIn("Empty project", self.build()[1]["error"]["message"])
        self.project.put_glyph(compose("湖"))
        for glyph in (GlyphRecord("白", ord("白")), GlyphRecord("白", ord("白"), mode="svg"),
                      GlyphRecord("白", ord("白"), mode="svg", svg_paths=["M20 30H500Z"])):
            self.project.put_glyph(glyph)
            for fmt in ("ttf", "otf", "woff2"):
                with self.subTest(glyph=glyph, fmt=fmt):
                    code, result = self.build("--formats", fmt)
                    self.assertEqual(code, 1)
                    expected = "non-empty list" if glyph.mode == "svg" and not glyph.svg_paths else "empty outline"
                    self.assertRegex(result["error"]["message"], rf"白.*U\+767D.*{expected}")
                    self.assertFalse(self.out.exists())

    def test_ttf_rounding_can_collapse_nonempty_svg(self):
        self.project.put_glyph(GlyphRecord("白", ord("白"), mode="svg",
                                           svg_paths=["M500 500h0.01v0.01h-0.01Z"]))
        code, result = self.build("--formats", "ttf")
        self.assertEqual(code, 1)
        self.assertIn("empty outline after rounding", result["error"]["message"])
        self.assertFalse(self.out.exists())

    def test_duplicate_files_and_mismatched_codepoints(self):
        self.project.put_glyph(compose("湖"))
        source = self.project.glyph_file(ord("湖"))
        duplicate = source.with_name("backup.json")
        duplicate.write_bytes(source.read_bytes())
        message = self.build()[1]["error"]["message"]
        for part in ("Duplicate", source.name, duplicate.name, "U+6E56"):
            self.assertIn(part, message)
        data = json.loads(source.read_bytes())
        data["char"] = "宋"
        duplicate.write_text(json.dumps(data), encoding="utf-8")
        message = self.build()[1]["error"]["message"]
        for part in ("conflict", duplicate.name, "U+6E56", "U+5B8B"):
            self.assertIn(part, message)
        self.assertFalse(self.out.exists())

    def test_invalid_codes_do_not_overwrite_glyph_files_or_reach_encoder(self):
        self.project.put_glyph(compose("湖"))
        source = self.project.glyph_file(ord("湖"))
        before = source.read_bytes()
        for bad in (GlyphRecord("宋", ord("湖")), GlyphRecord("\ud800", 0xD800), GlyphRecord("宋", 0x110000)):
            with self.assertRaises(ValueError):
                self.project.put_glyphs([compose("森"), bad])
            self.assertNotIn("森", self.project.glyphs)
            self.assertEqual(source.read_bytes(), before)
            self.project.glyphs[bad.char] = bad
            with self.assertRaises(ValueError):
                compile_project(self.project, ["ttf"], out_dir=self.out)
            del self.project.glyphs[bad.char]
        self.assertFalse(self.out.exists())

    def test_encoder_writing_partial_bytes_cannot_replace_previous_files(self):
        self.project.put_glyph(compose("湖"))
        self.out.mkdir()
        old = self.out / "试拼.ttf"
        old.write_bytes(b"previous ttf")
        save = TTFont.save

        def fail_woff(font, path):
            if font.flavor == "woff2":
                Path(path).write_bytes(b"partial")
                raise OSError("disk full")
            save(font, path)

        with patch.object(TTFont, "save", fail_woff):
            code, result = self.build()
        self.assertEqual(code, 1)
        self.assertRegex(result["error"]["message"], "试拼.woff2.*disk full")
        self.assertEqual(list(self.out.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b"previous ttf")

    def test_last_replace_failure_restores_overwrites_and_removes_new_outputs(self):
        self.project.put_glyph(compose("湖"))
        self.out.mkdir()
        old = self.out / "试拼.ttf"
        old.write_bytes(b"previous ttf")
        replace = os.replace

        def fail_otf(source, dest):
            if Path(dest).suffix == ".otf":
                raise PermissionError("locked otf")
            replace(source, dest)

        with patch("hanfont.compiler.os.replace", fail_otf):
            code, result = self.build()
        self.assertEqual(code, 1)
        self.assertIn("locked otf", result["error"]["message"])
        self.assertEqual(list(self.out.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b"previous ttf")
        self.assertEqual(self.build()[0], 0)
        self.assertEqual({p.name for p in self.out.iterdir()}, {"试拼.ttf", "试拼.otf", "试拼.woff2"})
        self.assertNotEqual(old.read_bytes(), b"previous ttf")

    def test_misfiled_record_cannot_be_overwritten_by_composition(self):
        self.project.put_glyph(compose("湖"))
        wrong = self.project.glyph_file(ord("宋"))
        self.project.glyph_file(ord("湖")).rename(wrong)
        before = wrong.read_bytes()
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", "glyph", "compose", str(self.root), "--chars", "宋"])
        self.assertEqual(code, 1)
        self.assertRegex(json.loads(out.getvalue())["error"]["message"], r"U\+5B8B.json.*U\+6E56")
        self.assertEqual(wrong.read_bytes(), before)
