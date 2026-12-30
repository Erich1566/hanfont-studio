"""Whole-trial tests. Use real compiled TTFs and the unchanged audit thresholds."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hanfont.audit import AuditConfig, audit_font
from hanfont.compiler import compile_project
from hanfont.compose import RECIPES, compose
from hanfont.project import FontProject
from hanfont.styles import STYLE_PRESETS, get_preset
from tools.quality import CLEARANCE, component_gap, hook_projections, raster_mismatches


class TrialTests(unittest.TestCase):
    def test_ink_clearance_across_all_leaves(self):
        for preset in STYLE_PRESETS:
            style = get_preset(preset)
            for char in RECIPES:
                with self.subTest(preset=preset, char=char):
                    # Preserve the extra room for round caps above the proof screen.
                    gap = component_gap(compose(char), style)
                    self.assertGreaterEqual(gap, CLEARANCE + (4 if preset == "yuanti" else 0))

    def test_dense_components_keep_space_for_dots_and_counters(self):
        dot, middle, rise = compose("湖").strokes[:3]
        self.assertGreater(dot["p1"][0] - dot["p0"][0], 100)
        self.assertGreater(middle["p0"][1] - dot["p1"][1], 100)
        self.assertGreater(rise["p1"][1] - middle["p1"][1], 100)
        for char, stem in [("森", 1), ("晶", 0)]:
            strokes = compose(char).strokes
            top = strokes[stem]
            lower = strokes[stem + 4]
            height = top["p1"][1] - top["p0"][1]
            self.assertGreater(height, .75 * (lower["p1"][1] - lower["p0"][1]), char)
            self.assertLess(top["p1"][1], lower["p0"][1], char)

    def test_audit_six_faces_and_measure_moon_hooks(self):
        small = {}
        with TemporaryDirectory() as tmp:
            for preset in STYLE_PRESETS:
                with self.subTest(preset=preset):
                    project = FontProject.create(Path(tmp) / preset, preset=preset)
                    project.glyphs = {c: compose(c) for c in RECIPES}
                    ttf = compile_project(project, ["ttf"])["outputs"]["ttf"]["path"]
                    report = audit_font(ttf, AuditConfig(render_limit=100))
                    for name, check in report["checks"].items():
                        self.assertEqual(check["status"], "pass", (name, check))
                        self.assertEqual(check["checked"], 100, name)
                    small[preset] = raster_mismatches(ttf, 24)
                    self.assertEqual(raster_mismatches(ttf, 48), {})
                    self.assertEqual(raster_mismatches(ttf, 96), {})
                    if preset == "songti":
                        # Leave a pixel of rasterizer tolerance at display size.
                        hooks = hook_projections(ttf)
                        self.assertEqual(len(hooks), 6)
                        self.assertGreaterEqual(min(hooks.values()), 5, hooks)
        # Exact 24px counts vary with FreeType. Guard against falling back
        # to the 14 flagged combinations at 91dd8cf.
        self.assertLess(sum(map(len, small.values())), 14, small)

    def test_moon_sweep_and_crown_in_custom_ids(self):
        moon = compose("明", "⿰日月").strokes[-4:]
        self.assertEqual([s["type"] for s in moon], ["pie", "hengzhegou", "heng", "heng"])
        self.assertGreater(moon[0]["c2"][0] - moon[0]["p1"][0], 90)
        self.assertGreater(moon[1]["p2"][0] - moon[1]["hook"][0], 120)
        crown = compose("品").strokes[:3]
        self.assertGreater(crown[0]["p0"][0], 300)
        self.assertLess(crown[1]["p1"][0], 700)

    @patch.dict(os.environ, SOURCE_DATE_EPOCH="1700000000")
    def test_reproducible_build(self):
        with TemporaryDirectory() as tmp:
            project = FontProject.create(tmp)
            project.put_glyphs(compose(c) for c in "湖岩意困森")

            def build(proj):
                outputs = compile_project(proj)["outputs"]
                return {name: Path(v["path"]).read_bytes() for name, v in outputs.items()}

            self.assertEqual(build(project), build(FontProject.load(tmp)))
