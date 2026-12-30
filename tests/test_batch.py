import io
import json
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hanfont.cli import main
from hanfont.compose import RECIPES, compose
from hanfont.project import FontProject


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / "字表.txt"
        self.target.write_text("明湖湖 休\n學𪚥學，宋", encoding="utf-8-sig")
        self.project = FontProject.create(self.root)
        self.project.put_glyphs([compose("明", "⿰日月"), compose("休", "⿰木木")])

    def batch(self, *flags):
        with redirect_stdout(io.StringIO()) as out:
            code = main(["--json", "glyph", "compose", str(self.root), "--charset", str(self.target), *flags])
        result = json.loads(out.getvalue())
        self.assertEqual(result["ok"], code == 0)
        return code, result

    def snapshot(self):
        return {f: f.read_bytes() for f in self.root.rglob("*.json")}

    def test_dry_run_and_blocked_batch_write_nothing(self):
        before = self.snapshot()
        code, preview = self.batch("--dry-run")
        self.assertEqual(code, 0)
        plan = preview["data"]
        self.assertFalse(plan["complete"])
        self.assertEqual(plan["target_sha256"], sha256(self.target.read_bytes()).hexdigest())
        self.assertEqual((plan["required"], plan["skipped_chars"], plan["planned_chars"]), (7, "明休", "湖宋"))
        self.assertEqual(plan["failure_counts"], {"no_recipe": 3})
        self.assertEqual([(f["codepoint"], f["occurrences"]) for f in plan["failures"]],
                         [("U+5B78", 2), ("U+2A6A5", 1), ("U+FF0C", 1)])
        code, blocked = self.batch()
        self.assertEqual(code, 1)
        self.assertIn("--dry-run", blocked["error"]["message"])
        self.assertEqual(blocked["data"], dict(plan, dry_run=False))
        self.assertEqual(plan["added_count"], 0)
        self.assertEqual(before, self.snapshot())

    def test_partial_writes_only_planned_records_once(self):
        before = self.snapshot()
        with patch("hanfont.compose.compose", wraps=compose) as render:
            code, partial = self.batch("--allow-partial")
            self.assertEqual([c.args[0] for c in render.call_args_list], list("湖學𪚥，宋"))
        self.assertEqual(code, 0)
        self.assertFalse(partial["data"]["complete"])
        self.assertEqual(partial["data"]["added_chars"], "湖宋")
        self.assertEqual(partial["data"]["total_glyphs"], 4)
        for path, raw in before.items():
            if path.parent.name == "glyphs":
                self.assertEqual(path.read_bytes(), raw)
        after = self.snapshot()
        self.assertEqual(self.batch("--allow-partial")[1]["data"]["added_count"], 0)
        self.assertEqual(after, self.snapshot())
        self.target.write_text("明宋回", encoding="utf-8")
        code, complete = self.batch()
        self.assertEqual(code, 0)
        self.assertTrue(complete["data"]["complete"])
        self.assertEqual(complete["data"]["added_chars"], "回")

    def test_recipe_failures_include_target_ids_and_token(self):
        self.target.write_text("押床林湖", encoding="utf-8")
        with patch.dict(RECIPES, {"押": "⿰扌甲", "床": "⿸广木", "林": "⿰木"}):
            code, result = self.batch("--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(result["data"]["planned_chars"], "湖")
        self.assertEqual([(f["char"], f["ids"], f["reason"], f["token"]) for f in result["data"]["failures"]],
                         [("押", "⿰扌甲", "unknown_component", "甲"),
                          ("床", "⿸广木", "unsupported_structure", "⿸"),
                          ("林", "⿰木", "invalid_ids", None)])

    def test_invalid_inputs_never_write_even_in_partial_mode(self):
        before = self.snapshot()
        for flags in (["--chars", "湖"], ["--dry-run", "--allow-partial"]):
            self.assertEqual(self.batch(*flags)[0], 1)
        for text in ("\n ", "湖\U000e0100"):
            self.target.write_text(text, encoding="utf-8")
            self.assertEqual(self.batch("--allow-partial")[0], 1)
        self.assertEqual(before, self.snapshot())

    def test_500_targets_keep_all_json_failures_and_limit_terminal_output(self):
        unknown = "".join(chr(0x20000 + i) for i in range(494))
        self.target.write_text("明湖朋森品岩" + unknown, encoding="utf-8")
        plan = self.batch("--dry-run")[1]["data"]
        self.assertEqual((plan["required"], plan["skipped_count"], plan["planned_count"]), (500, 1, 5))
        self.assertEqual("".join(f["char"] for f in plan["failures"]), unknown)
        with redirect_stdout(io.StringIO()) as out:
            code = main(["glyph", "compose", str(self.root), "--charset", str(self.target), "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("Targets 500 | existing 1 | composable 5 | unresolved 494 | added 0", out.getvalue())
        self.assertIn("489 more", out.getvalue())
        self.assertNotIn(unknown[5], out.getvalue())

    def test_batch_options_in_help_and_schema(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--json", "schema"]), 0)
        usage = {c["name"]: c["usage"] for c in json.loads(out.getvalue())["data"]["commands"]}
        for name, flags in (("glyph compose", ["--charset", "--chars", "--dry-run", "--allow-partial"]),
                            ("build", ["--formats", "--charset", "--out", "--stem"])):
            with redirect_stdout(io.StringIO()) as help_text, self.assertRaises(SystemExit) as exit_code:
                main([*name.split(), "--help"])
            self.assertEqual(exit_code.exception.code, 0)
            for flag in flags:
                self.assertIn(flag, usage[name])
                self.assertIn(flag, help_text.getvalue())
