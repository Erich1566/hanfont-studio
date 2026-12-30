"""Check the saved binaries independently of the compiler's metadata helpers."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fontTools.ttLib import TTFont

from hanfont.cli import main
from hanfont.compiler import compile_project
from hanfont.compose import compose
from hanfont.inspector import inspect_font
from hanfont.project import FontProject


class MetadataTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = FontProject.create(self.root, "Han Trial", "汉造试拼", designer="林")
        self.project.metadata.version = "2.123"
        self.project.style.v_weight = 80
        self.project.put_glyph(compose("湖"))

    def cli(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", *map(str, args)])
        result = json.loads(out.getvalue())
        self.assertEqual(result["ok"], code == 0, result)
        return code, result

    def ttf(self):
        return Path(compile_project(self.project, ["ttf"])["outputs"]["ttf"]["path"])

    @patch.dict(os.environ)
    def test_default_time_and_bytes_independent_of_clock_and_directory(self):
        os.environ.pop("SOURCE_DATE_EPOCH", None)
        with patch("time.time", return_value=1500000000):
            first = compile_project(self.project)
        with patch("time.time", return_value=1800000000):
            second = compile_project(FontProject.load(self.root), out_dir=self.root / "again")
        self.assertEqual(first["source_date_epoch"], 0)
        for fmt, item in first["outputs"].items():
            with self.subTest(fmt=fmt):
                self.assertEqual(Path(item["path"]).read_bytes(),
                                 Path(second["outputs"][fmt]["path"]).read_bytes())
                data = inspect_font(item["path"])
                self.assertNotIn("metadata", data)
                self.assertEqual((data["head"]["created_unix"], data["head"]["modified_unix"]), (0, 0))

    @patch.dict(os.environ, SOURCE_DATE_EPOCH="1700000000")
    def test_build_hash_names_and_metrics_round_trip_all_formats(self):
        code, result = self.cli("build", self.root, "--formats", "ttf,otf,woff2")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["data"]["source_date_epoch"], 1700000000)
        target = self.root / "target.txt"
        target.write_text("湖", encoding="utf-8")
        outputs = result["data"]["outputs"]
        self.assertEqual(set(outputs), {"ttf", "otf", "woff2"})
        for fmt, info in outputs.items():
            with self.subTest(fmt=fmt):
                path = Path(info["path"])
                digest = sha256(path.read_bytes()).hexdigest()
                self.assertEqual(info["sha256"], digest)
                self.assertEqual(inspect_font(path)["font_sha256"], digest)
                code, result = self.cli("inspect", path, "--check-metadata", self.root,
                                        "--strict", "--charset", target)
                self.assertEqual(code, 0, result)
                data = result["data"]
                self.assertEqual(data["font_sha256"], digest)
                self.assertEqual(data["coverage"]["font_sha256"], digest)
                self.assertTrue(data["metadata"]["passed"])
                self.assertEqual(data["metadata"]["issues"], [])
                self.assertEqual(data["head"], dict(fontRevision=round(2.123 * 65536) / 65536,
                                                    created_unix=1700000000, modified_unix=1700000000))
                self.assertEqual(data["names"]["id6_lang0x0409"], "HanTrial-Regular")
                self.assertEqual(data["names"]["id9_lang0x0409"], "林")
                self.assertEqual(data["names"]["id16_lang0x0804"], "汉造试拼")
                self.assertEqual(data["os2"]["usWeightClass"], 500)
                self.assertEqual(data["os2"]["usWinDescent"], 120)
                self.assertEqual(data["metrics"]["descender"], -120)

    def test_timestamp_boundary_and_invalid_input_before_export(self):
        with patch.dict(os.environ, SOURCE_DATE_EPOCH="2212122495"):
            path = self.ttf()
            self.assertEqual(inspect_font(path)["head"]["modified_unix"], 2212122495)
        previous = path.read_bytes()
        for value in ("", "1.5", "-1", " 12", "０", "2212122496", "9" * 100):
            with self.subTest(value=value), patch.dict(os.environ, SOURCE_DATE_EPOCH=value):
                code, result = self.cli("build", self.root)
                self.assertEqual(code, 1)
                self.assertIn("SOURCE_DATE_EPOCH", result["error"]["message"])
                self.assertEqual(list(path.parent.iterdir()), [path])
                self.assertEqual(path.read_bytes(), previous)

    def test_version_labels_preserved_when_head_cannot_encode_them(self):
        for label in ("1.2-beta", "32767.999999", "32768"):
            with self.subTest(label=label):
                self.project.metadata.version = label
                self.project.save()
                info = inspect_font(self.ttf(), check_metadata=self.root)
                self.assertTrue(info["metadata"]["passed"])
                self.assertEqual(info["head"]["fontRevision"], 1.0)
                self.assertEqual(info["names"]["id3_lang0x0409"], f"{label};HanTrial-Regular")
                self.assertEqual(info["names"]["id5_lang0x0409"], f"Version {label}")

    def test_wrong_locale_and_changed_binary_fields_are_located(self):
        path = self.ttf()
        altered = self.root / "altered.ttf"
        with TTFont(path) as font:
            names = font["name"]
            # A matching string in a different Windows encoding must not mask a missing record.
            names.getName(1, 3, 1, 0x0804).platEncID = 10
            names.setName("Old name", 1, 3, 1, 0x0409)
            font["head"].fontRevision = 3.0
            font["hhea"].ascent = 900
            font["OS/2"].usWeightClass = 700
            font.save(altered)
        result = inspect_font(altered, check_metadata=self.root)["metadata"]
        self.assertFalse(result["passed"])
        issues = {(i["table"], i["field"]): i for i in result["issues"]}
        self.assertEqual(issues["name", "id1_lang0x0804"],
                         dict(table="name", field="id1_lang0x0804", language="0x0804",
                              name_id=1, expected="汉造试拼", actual=None))
        self.assertEqual(issues["name", "id1_lang0x0409"]["actual"], "Old name")
        self.assertEqual(issues["head", "fontRevision"]["actual"], 3.0)
        self.assertEqual(issues["hhea", "ascent"]["actual"], 900)
        self.assertEqual(issues["OS/2", "usWeightClass"]["actual"], 700)

    def test_missing_tables_reported_in_metadata_only_mode(self):
        path = self.ttf()
        for table in ("name", "head", "hhea", "OS/2"):
            with self.subTest(table=table), TTFont(path, recalcTimestamp=False) as font:
                del font[table]
                altered = self.root / "missing.ttf"
                font.save(altered)
                report = inspect_font(altered, check_metadata=self.root)["metadata"]
                self.assertEqual(report["issues"], [
                    dict(table=table, field="table", expected="present", actual=None)])

    def test_saved_settings_only_and_cli_strict_summary(self):
        path = self.ttf()
        self.project.metadata.designer = "李"
        self.project.save()
        self.project.glyph_file(ord("湖")).write_bytes(b"invalid glyph")
        args = ["inspect", str(path), "--check-metadata", str(self.root)]
        code, result = self.cli(*args)
        self.assertEqual(code, 0)
        self.assertNotIn("audit", result["data"])
        self.assertFalse(result["data"]["metadata"]["passed"])
        for flag, expected in (("--audit", 0), ("--strict", 1)):
            code, result = self.cli(*args, flag)
            self.assertEqual(code, expected)
            self.assertTrue(result["data"]["audit"]["passed"])
            self.assertEqual(result["data"]["summary"]["failed_checks"], ["metadata"])
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main([*args, "--strict"]), 1)
        self.assertIn("Strict inspection FAIL", out.getvalue())
        self.assertIn("name.id9_lang0x0409  expected '李', got '林'", out.getvalue())
        target = self.root / "target.txt"
        target.write_text("湖學", encoding="utf-8")
        code, result = self.cli(*args, "--strict", "--charset", target)
        self.assertEqual(code, 1)
        self.assertEqual(result["data"]["summary"]["failed_checks"], ["coverage", "metadata"])

    def test_missing_project_is_an_execution_error(self):
        code, result = self.cli("inspect", self.ttf(), "--check-metadata", self.root / "missing")
        self.assertEqual(code, 1)
        self.assertIn("project.json", result["error"]["message"])
