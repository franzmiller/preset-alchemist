# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recipe files: parsing, strictness, and the bundled recipes."""
import os
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.errors import PresetError, RecipeError
from preset_alchemist.products.pigments.recipe import (
    MAX_RECIPE_BYTES, MAX_STEPS, Recipe, builtin_recipes, resolve_recipe,
)

FULL = """
name = "Everything"
description = "one of each"
suffix = "_all"
pinned = true

[[step]]
op = "add"
modulator = "LFO 1"
target = "F1 Cutoff"
set_depth = 0.5

[[step]]
op = "remove"
modulator = "Velo"

[[step]]
op = "copy"
modulator = "AT"
to_target = "F2 Cutoff"
scale_depth = 0.5

[[step]]
op = "reroute"
modulator = "Macro 1"
to_modulator = "AT"
invert_depth = true

[[step]]
op = "depth"
min_depth = -0.5
max_depth = 0.5
"""

STEP = 'op = "remove"\nmodulator = "AT"\n'


class ParseTests(unittest.TestCase):
    def test_every_operation_parses(self):
        recipe = Recipe.from_toml(FULL)
        self.assertEqual([s.kind for s in recipe.steps], ["add", "remove", "copy", "reroute", "depth"])
        self.assertEqual((recipe.name, recipe.description, recipe.name_suffix, recipe.pinned), ("Everything", "one of each", "_all", True))
        self.assertEqual(recipe.steps[0].depth.set_depth, 0.5)
        self.assertEqual(recipe.steps[3].depth.scale_depth, -1.0)          # invert_depth
        self.assertEqual((recipe.steps[4].depth.min_depth, recipe.steps[4].depth.max_depth), (-0.5, 0.5))
        self.assertTrue(recipe.needs_targets)                              # add and to_target write knob names

    def test_defaults(self):
        recipe = Recipe.from_toml(f"[[step]]\n{STEP}")
        self.assertEqual((recipe.name_suffix, recipe.pinned, recipe.description), ("_PA", False, ""))
        self.assertFalse(recipe.needs_targets)

    def test_invert_combines_with_scale(self):
        recipe = Recipe.from_toml('[[step]]\nop="depth"\nscale_depth=0.5\ninvert_depth=true\n')
        self.assertEqual(recipe.steps[0].depth.scale_depth, -0.5)

    def test_malformed_recipes_rejected(self):
        bad = {
            "not toml": "this is = = not toml",
            "no steps": 'name = "x"',
            "steps not tables": "step = [1, 2]",
            "unknown top key": f"colour = 1\n[[step]]\n{STEP}",
            "unknown op": '[[step]]\nop="explode"\nmodulator="AT"\n',
            "old op names are gone": '[[step]]\nop="move"\nsource="AT"\ntarget="MW"\n',
            "missing op": '[[step]]\nmodulator="AT"\n',
            "unknown step key": f"[[step]]\n{STEP}speed = 2\n",
            "key from another op": '[[step]]\nop="remove"\nmodulator="AT"\nscale_depth=2\n',
            "add with depth key": '[[step]]\nop="add"\nmodulator="AT"\ntarget="F1 Cutoff"\nscale_depth=2\n',
            "remove everything": '[[step]]\nop="remove"\n',
            "reroute goes nowhere": '[[step]]\nop="reroute"\nmodulator="AT"\n',
            "reroute to itself": '[[step]]\nop="reroute"\nmodulator="AT"\nto_modulator="AT"\n',
            "depth without options": '[[step]]\nop="depth"\n',
            "bool depth": '[[step]]\nop="depth"\nscale_depth=true\n',
            "string depth": '[[step]]\nop="depth"\nscale_depth="2"\n',
            "nan depth": '[[step]]\nop="depth"\nscale_depth=nan\n',
            "inf depth": '[[step]]\nop="depth"\nshift_depth=inf\n',
            "out of range set": '[[step]]\nop="depth"\nset_depth=3\n',
            "set plus scale": '[[step]]\nop="depth"\nset_depth=0.1\nscale_depth=2\n',
            "invert not bool": '[[step]]\nop="depth"\ninvert_depth=1\n',
            "unknown modulator": '[[step]]\nop="remove"\nmodulator="Bogus"\n',
            "bad knob": '[[step]]\nop="remove"\ntarget="a_b"\n',
            "non-string modulator": '[[step]]\nop="remove"\nmodulator=3\n',
            "bad suffix": f'suffix="../x"\n[[step]]\n{STEP}',
            "non-string suffix": f"suffix=3\n[[step]]\n{STEP}",
            "non-bool pinned": f'pinned="yes"\n[[step]]\n{STEP}',
            "too many steps": ("[[step]]\n" + STEP) * (MAX_STEPS + 1),
        }
        for label, text in bad.items():
            with self.subTest(label), self.assertRaises(RecipeError):
                Recipe.from_toml(text)

    def test_oversized_file_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.toml"
            path.write_text("# " + "x" * MAX_RECIPE_BYTES + "\n")
            with self.assertRaisesRegex(RecipeError, "too large"):
                Recipe.from_file(path)

    def test_recipe_error_is_a_preset_error(self):
        self.assertTrue(issubclass(RecipeError, PresetError))


class BundledRecipeTests(unittest.TestCase):
    def test_bundled_recipes_parse_and_exactly_one_is_pinned(self):
        bundled = builtin_recipes()
        self.assertGreaterEqual(len(bundled), 2)
        for name, recipe in bundled.items():
            with self.subTest(name):
                self.assertGreaterEqual(len(recipe.steps), 1)
                self.assertTrue(recipe.description)
        self.assertEqual([n for n, r in bundled.items() if r.pinned], ["mpe-to-at"])

    def test_mpe_to_at_is_one_reroute_tagged_at(self):
        recipe = builtin_recipes()["mpe-to-at"]
        (step,) = recipe.steps
        self.assertEqual((step.kind, step.modulator, step.to_modulator), ("reroute", "Macro 1", "AT"))
        self.assertEqual(recipe.name_suffix, "_AT")
        self.assertFalse(recipe.needs_targets)

    def test_name_versus_path_resolution(self):
        self.assertEqual(resolve_recipe("mpe-to-at").name, "MPE to AT")
        with self.assertRaisesRegex(RecipeError, "No bundled recipe named 'nope'.*mpe-to-at"):
            resolve_recipe("nope")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "mpe-to-at").write_text("garbage")                      # must not shadow the bundled one
            (Path(tmp) / "mine.toml").write_text(f"[[step]]\n{STEP}")
            old = os.getcwd()
            os.chdir(tmp)
            try:
                self.assertEqual(resolve_recipe("mpe-to-at").name, "MPE to AT")
                self.assertEqual(len(resolve_recipe("./mine.toml").steps), 1)
                self.assertEqual(len(resolve_recipe("mine.toml").steps), 1)
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
