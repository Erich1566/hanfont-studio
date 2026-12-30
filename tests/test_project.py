import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hanfont.cli import main
from hanfont.compose import compose
from hanfont.library import get_starter_glyphs
from hanfont.project import FontProject


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_repeat_init_with_seed_preserves_project_and_edited_glyph(self):
        project = FontProject.create(self.root, family_name="Original", preset="heiti")
        glyph = get_starter_glyphs("永")[0]
        glyph.advance_width = 920
        project.put_glyph(glyph)
        project.set_style_template({"name": "original"})

        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", "init", str(self.root), "--seed"])
        result = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "FileExistsError")
        self.assertIn("project.json", result["error"]["message"])
        self.assertIn("hanfont info", result["error"]["message"])
        self.assertEqual(snapshot(), before)

    def test_incomplete_project_is_protected_before_creating_directories(self):
        for name in ("project.json", "style_template.json", "glyphs/old.json"):
            with self.subTest(name=name):
                root = self.root / Path(name).stem
                existing = root / name
                existing.parent.mkdir(parents=True)
                existing.write_bytes(b"unreadable")
                before = set(root.rglob("*"))
                with self.assertRaises(FileExistsError) as error:
                    FontProject.create(root)
                self.assertIn(str(existing), str(error.exception))
                self.assertEqual(set(root.rglob("*")), before)
                self.assertEqual(existing.read_bytes(), b"unreadable")

    def test_init_allows_unrelated_files_and_empty_glyph_directory(self):
        (self.root / "glyphs").mkdir()
        sample = self.root / "sample.txt"
        sample.write_text("湖", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--json", "init", str(self.root), "--seed"]), 0)
        self.assertIn("永", FontProject.load(self.root).glyphs)
        self.assertEqual(sample.read_text(encoding="utf-8"), "湖")

    def renamed_glyph(self):
        project = FontProject.create(self.root)
        project.put_glyph(compose("湖"))
        path = project.glyph_file(ord("湖"))
        return path.rename(path.with_name("湖.json"))

    def test_batch_edit_reuses_loaded_filename_and_round_trips(self):
        source = self.renamed_glyph()
        project = FontProject.load(self.root)
        replacement = compose("湖")
        replacement.advance_width = 960
        project.put_glyphs([replacement, compose("森")])
        self.assertEqual(set(source.parent.glob("*.json")), {source, source.parent / "U+68EE.json"})
        self.assertEqual(project.glyph_file(ord("湖")), source)
        loaded = FontProject.load(self.root)
        self.assertEqual(loaded.glyphs["湖"].advance_width, 960)
        self.assertIn("森", loaded.glyphs)

    def test_delete_removes_loaded_file_and_forgets_its_name(self):
        source = self.renamed_glyph()
        project = FontProject.load(self.root)
        self.assertTrue(project.delete_glyph("湖"))
        self.assertFalse(source.exists())
        self.assertNotIn("湖", FontProject.load(self.root).glyphs)
        project.put_glyph(compose("湖"))
        self.assertTrue((source.parent / "U+6E56.json").is_file())
        self.assertFalse(source.exists())

    def test_failed_delete_can_retry_with_same_filename(self):
        source = self.renamed_glyph()
        project = FontProject.load(self.root)
        with patch.object(Path, "unlink", side_effect=PermissionError), self.assertRaises(PermissionError):
            project.delete_glyph("湖")
        self.assertIn("湖", project.glyphs)
        self.assertEqual(project.glyph_file(ord("湖")), source)
        self.assertTrue(project.delete_glyph("湖"))
        self.assertFalse(source.exists())
