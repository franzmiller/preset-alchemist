# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from preset_alchemist.cli import main
from preset_alchemist.errors import PresetError, RecipeError, RouteConflict
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.recipe import MAX_RECIPE_BYTES, MAX_STEPS, Recipe, builtin_recipes
from preset_alchemist.products.pigments.rules import Rule
from test_converter import fixture
from test_packages import package

SOFT = """
name = "Soft"
suffix = "_soft"

[[step]]
op = "move"
source = "Macro 1"
target = "AT"
factor = 0.5

[[step]]
op = "scale"
source = "MW"
factor = 0.5
"""


def values(data):
    return {f.key: f.value for f in Preset.parse(data).fields}


def sample():
    return fixture([
        (b"Modulations_Cutoff_Macro 1_Amount", b"0.75"),
        (b"Modulations_Pan_AT_Amount", b"0.75"),        # pre-existing AT route elsewhere
        (b"Modulations_Pitch_MW_Amount", b"0.75"),
    ])


class ParseTests(unittest.TestCase):
    def test_valid_recipe(self):
        recipe = Recipe.from_toml(SOFT)
        self.assertEqual(recipe.name, "Soft")
        self.assertEqual(recipe.name_suffix, "_soft")
        self.assertEqual([(s.source, s.target, s.scale) for s in recipe.steps],
                         [("Macro 1", "AT", 0.5), ("MW", "MW", 0.5)])

    def test_default_suffix_is_pa_and_an_explicit_suffix_wins(self):
        two = Recipe.from_toml('[[step]]\nop="move"\nsource="LFO 1"\ntarget="LFO 2"\n')
        self.assertEqual(two.name_suffix, "_PA")
        one = Recipe.from_toml('[[step]]\nop="move"\nsource="Macro 1"\ntarget="AT"\n')
        self.assertEqual(one.name_suffix, "_PA")
        pinned = Recipe.from_toml('suffix="_AT"\n[[step]]\nop="move"\nsource="Macro 1"\ntarget="AT"\n')
        self.assertEqual(pinned.name_suffix, "_AT")

    def test_malformed_recipes_rejected(self):
        step = 'op="move"\nsource="Macro 1"\ntarget="AT"\n'
        bad = {
            "not toml": "this is = = not toml",
            "no steps": 'name = "x"',
            "steps not tables": "step = [1, 2]",
            "unknown top key": f"colour = 1\n[[step]]\n{step}",
            "unknown op": '[[step]]\nop="delete"\nsource="AT"\n',
            "missing op": '[[step]]\nsource="AT"\n',
            "unknown step key": f"[[step]]\n{step}speed = 2\n",
            "missing target": '[[step]]\nop="move"\nsource="AT"\n',
            "scale needs factor": '[[step]]\nop="scale"\nsource="AT"\n',
            "bool factor": '[[step]]\nop="scale"\nsource="AT"\nfactor=true\n',
            "string factor": '[[step]]\nop="scale"\nsource="AT"\nfactor="2"\n',
            "unknown source": '[[step]]\nop="move"\nsource="Bogus"\ntarget="AT"\n',
            "same source and target": '[[step]]\nop="move"\nsource="AT"\ntarget="AT"\n',
            "nan factor": '[[step]]\nop="scale"\nsource="AT"\nfactor=nan\n',
            "bad suffix": f'suffix="../x"\n[[step]]\n{step}',
            "non-string suffix": f"suffix=3\n[[step]]\n{step}",
            "too many steps": ("[[step]]\n" + step) * (MAX_STEPS + 1),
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


class ApplyTests(unittest.TestCase):
    def test_steps_apply_in_order_and_name_is_tagged_once(self):
        result, routes = Preset.parse(sample()).convert(Recipe.from_toml(SOFT))
        v = values(result)
        self.assertEqual(Preset.parse(result).name, b"Example_soft")
        self.assertEqual(v[b"Modulations_Cutoff_AT_Amount"], b"0.625")   # moved, then x0.5: +0.5 -> +0.25
        self.assertEqual(v[b"Modulations_Pitch_MW_Amount"], b"0.625")    # scaled in place
        self.assertEqual(v[b"Modulations_Pan_AT_Amount"], b"0.75")       # pre-existing AT untouched by move factor
        self.assertEqual(routes, ["Cutoff", "Pitch"])

    def test_move_factor_matches_two_manual_runs(self):
        recipe = Recipe((Rule("Macro 1", "AT", None, 0.5), Rule("MW", "MW", None, 0.5)))
        one_shot, _ = Preset.parse(sample()).convert(recipe)
        first, _ = Preset.parse(sample()).convert(Rule("Macro 1", "AT", scale=0.5))
        second, _ = Preset.parse(first).convert(Rule("MW", "MW", scale=0.5))
        a, b = values(one_shot), values(second)
        self.assertEqual({k: v for k, v in a.items()}, {k: v for k, v in b.items()})

    def test_step_with_nothing_to_do_is_skipped(self):
        data = fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.75")])   # no MW routes
        result, _ = Preset.parse(data).convert(Recipe.from_toml(SOFT))
        self.assertIn(b"Modulations_Cutoff_AT_Amount", values(result))

    def test_nothing_matches_means_no_output(self):
        result, why = Preset.parse(fixture()).convert(Recipe.from_toml(SOFT))
        self.assertIsNone(result)
        self.assertEqual(why, ["no matching routes"])

    def test_conflict_in_any_step_rejects_preset(self):
        data = fixture([
            (b"Modulations_Cutoff_Macro 1_Amount", b"0.75"),
            (b"Modulations_Cutoff_AT_Amount", b"0.6"),
        ])
        with self.assertRaises(RouteConflict):
            Preset.parse(data).convert(Recipe.from_toml(SOFT))

    def test_later_step_sees_earlier_output(self):
        recipe = Recipe.from_toml(
            '[[step]]\nop="move"\nsource="Macro 1"\ntarget="AT"\n'
            '[[step]]\nop="move"\nsource="AT"\ntarget="MW"\n')
        data = fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.75")])
        result, _ = Preset.parse(data).convert(recipe)
        v = values(result)
        self.assertIn(b"Modulations_Cutoff_MW_Amount", v)
        self.assertNotIn(b"Modulations_Cutoff_AT_Amount", v)

    def test_recipe_on_a_package_and_conflict_policy(self):
        good = ("Pigments/User/B/Good", sample())
        clash = ("Pigments/User/B/Clash", fixture([
            (b"Modulations_Cutoff_Macro 1_Amount", b"0.75"), (b"Modulations_Cutoff_AT_Amount", b"0.6")]))
        none = ("Pigments/User/B/None", fixture(name=b"None"))
        recipe = Recipe.from_toml(SOFT)
        with self.assertRaises(RouteConflict):
            convert_package(package([good, clash, none]), rule=recipe)
        result = convert_package(package([good, clash, none]), rule=recipe, skip_conflicts=True)
        with zipfile.ZipFile(io.BytesIO(result.data)) as z:
            self.assertEqual(z.namelist(), ["Pigments/User/B/Good_soft"])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main([str(a) for a in args])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_cli_recipe_and_suffix_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Example").write_bytes(sample())
            (root / "soft.toml").write_text(SOFT)
            code, out, _ = self.run_cli(root / "Example", "--recipe", root / "soft.toml", "--output-folder", root / "o")
            self.assertEqual(code, 0, out)
            self.assertTrue((root / "o" / "Example_soft").exists())
            code, _, _ = self.run_cli(root / "Example", "--recipe", root / "soft.toml", "--name-suffix", "_x", "--output-folder", root / "o2")
            self.assertEqual(code, 0)
            self.assertTrue((root / "o2" / "Example_x").exists())

    def test_cli_rejects_bad_combinations_and_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Example").write_bytes(sample())
            (root / "soft.toml").write_text(SOFT)
            (root / "bad.toml").write_text("colour = 1")
            for extra in (["--from-modulator", "AT"], ["--to-modulator", "AT"], ["--scale-depth", "2"]):
                with self.subTest(extra=extra):
                    code, _, err = self.run_cli(root / "Example", "--recipe", root / "soft.toml", *extra)
                    self.assertEqual(code, 2)
                    self.assertIn("cannot be combined", err)
            self.assertEqual(self.run_cli(root / "Example", "--recipe", root / "bad.toml")[0], 2)
            self.assertEqual(self.run_cli(root / "Example", "--recipe", root / "missing.toml")[0], 2)

    def test_bundled_recipes_parse_and_exactly_one_is_pinned(self):
        bundled = builtin_recipes()
        self.assertGreaterEqual(len(bundled), 2)
        self.assertIn("mpe-to-at", bundled)
        for name, recipe in bundled.items():
            with self.subTest(name):
                self.assertGreaterEqual(len(recipe.steps), 1)
                self.assertTrue(recipe.description)
        self.assertEqual([n for n, r in bundled.items() if r.pinned], ["mpe-to-at"])


if __name__ == "__main__":
    unittest.main()
