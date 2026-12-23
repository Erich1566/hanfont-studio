import io
import unittest
from collections import Counter
from contextlib import redirect_stdout
from tempfile import TemporaryDirectory

from hanfont.cli import main
from hanfont.compose import ARITY, RECIPES, Component, Composer, compose
from hanfont.library import STARTER_GLYPHS
from hanfont.project import FontProject


def bounds(strokes, axis):
    coords = [s[k][axis] for s in strokes for k in ("p0", "p1", "p2", "hook", "foot") if k in s]
    return min(coords), max(coords)


class CompositionTests(unittest.TestCase):
    def test_inventory(self):
        self.assertFalse(RECIPES.keys() & STARTER_GLYPHS.keys())
        self.assertEqual(Counter(v[0] for v in RECIPES.values()),
                         dict(zip("⿰⿱⿲⿳⿴", [60, 25, 4, 4, 7])))
        self.assertEqual(set(ARITY), set("⿰⿱⿲⿳⿴"))
        for char in RECIPES:
            rec = compose(char)
            self.assertEqual((rec.char, rec.codepoint, rec.mode), (char, ord(char), "strokes"))
            for axis in (0, 1):
                low, high = bounds(rec.strokes, axis)
                self.assertTrue(0 < low < high < 1000, char)

    def test_narrow_left_and_short_roof(self):
        for char, split, axis in [("休", 2, 0), ("宋", 3, 1)]:
            strokes = compose(char).strokes
            a, b = bounds(strokes[:split], axis)
            c, d = bounds(strokes[split:], axis)
            self.assertLess(b, c)
            self.assertLess(b - a, d - c)

    def test_three_slots(self):
        for char, i, j, axis in [("湖", 3, 8, 0), ("意", 5, 9, 1)]:
            strokes = compose(char).strokes
            first, middle, last = strokes[:i], strokes[i:j], strokes[j:]
            self.assertLess(bounds(first, axis)[1], bounds(middle, axis)[0])
            self.assertLess(bounds(middle, axis)[1], bounds(last, axis)[0])

    def test_frame_and_closing_stroke(self):
        s = compose("困").strokes
        self.assertEqual(s[-1]["type"], "heng")
        for axis in (0, 1):
            a, b = bounds(s[:2] + s[-1:], axis)
            c, d = bounds(s[2:-1], axis)
            self.assertTrue(a < c < d < b)

    def test_nested_reuse(self):
        strokes = compose("森").strokes
        self.assertEqual([s["type"] for s in strokes[3::4]], ["na", "dian", "na"])
        strokes[3]["foot"][0] = -1
        self.assertGreater(compose("森").strokes[3]["foot"][0], 0)
        self.assertNotEqual(strokes[2]["c1"], strokes[10]["c1"])

    def test_registration_and_flat_axis(self):
        engine = Composer()
        part = Component([{"type": "heng", "p0": [0, 0], "p1": [10, 0]}])
        engine.register("甲", part)
        part.strokes.clear()
        stroke = engine.compose("押", "⿰扌甲").strokes[-1]
        self.assertEqual(stroke["p0"][1], 500)
        self.assertLess(stroke["p0"][0], stroke["p1"][0])
        with self.assertRaisesRegex(ValueError, "Unknown component"):
            compose("押", "⿰扌甲")

    def test_bad_recipes(self):
        for ids, message in [(None, "No recipe"), ("⿰木龙", "Unknown component"),
                             ("⿸木木", "Unsupported structure"), ("⿱木", "Missing"),
                             ("⿱木木木", "Extra"), ("⿴木木", "frame")]:
            with self.assertRaisesRegex(ValueError, message):
                compose("龙", ids)

    def test_cli_preserves_existing_edits(self):
        with TemporaryDirectory() as root, redirect_stdout(io.StringIO()):
            project = FontProject.create(root)
            project.put_glyph(compose("休", "⿰木木"))
            args = ["--json", "glyph", "compose", root, "--chars"]
            self.assertNotEqual(main(args + ["宋龙"]), 0)
            self.assertNotIn("宋", FontProject.load(root).glyphs)
            self.assertEqual(main(args + ["休宋宋"]), 0)
            glyphs = FontProject.load(root).glyphs
            self.assertEqual(set(glyphs), set("休宋"))
            self.assertEqual(glyphs["休"].tags[-1], "⿰木木")
