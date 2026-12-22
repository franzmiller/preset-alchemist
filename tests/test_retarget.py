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
from preset_alchemist.products.pigments.destinations import list_destinations, load_destinations
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.recipe import Recipe
from preset_alchemist.products.pigments.rules import Retarget
from test_converter import fixture
from test_packages import package

ALLOWED = frozenset({"F1 Cutoff", "F2 Cutoff", "F1 Resonance", "Dry/Wet"})


def values(data):
    return {f.key: f.value for f in Preset.parse(data).fields}


def sample():
    return fixture([
        (b"Modulations_F1 Cutoff_LFO 1_Amount", b"0.75"),
        (b"Modulations_F1 Cutoff_LFO 1_SideChain", b"0.56666666"),
        (b"Modulations_F1 Cutoff_MW_Amount", b"0.625"),
        (b"Modulations_F1 Resonance_AT_Amount", b"0.6"),
    ])


class RetargetRuleTests(unittest.TestCase):
    def test_moves_every_source_to_the_new_destination(self):
        result, info = Preset.parse(sample()).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)
        v = values(result)
        self.assertEqual(info, ["F1 Cutoff -> F2 Cutoff"])
        self.assertEqual(v[b"Modulations_F2 Cutoff_LFO 1_Amount"], b"0.75")
        self.assertEqual(v[b"Modulations_F2 Cutoff_LFO 1_SideChain"], b"0.56666666")
        self.assertEqual(v[b"Modulations_F2 Cutoff_MW_Amount"], b"0.625")
        self.assertEqual(v[b"Modulations_F1 Resonance_AT_Amount"], b"0.6")     # other destination untouched
        self.assertFalse([k for k in v if k.startswith(b"Modulations_F1 Cutoff_")])
        self.assertEqual(Preset.parse(result).name, b"Example_PA")

    def test_source_filter_moves_only_that_source(self):
        result, _ = Preset.parse(sample()).convert(Retarget("F1 Cutoff", "F2 Cutoff", source="MW"), ALLOWED)
        v = values(result)
        self.assertIn(b"Modulations_F2 Cutoff_MW_Amount", v)
        self.assertIn(b"Modulations_F1 Cutoff_LFO 1_Amount", v)
        self.assertNotIn(b"Modulations_F1 Cutoff_MW_Amount", v)

    def test_requires_an_allowlist_and_a_listed_target(self):
        preset = Preset.parse(sample())
        with self.assertRaisesRegex(PresetError, "allow-list"):
            preset.convert(Retarget("F1 Cutoff", "F2 Cutoff"))
        with self.assertRaisesRegex(PresetError, "not in the allow-list"):
            preset.convert(Retarget("F1 Cutoff", "Bogus Param"), ALLOWED)

    def test_conflict_when_source_already_routes_to_new_destination(self):
        data = fixture([
            (b"Modulations_F1 Cutoff_MW_Amount", b"0.7"),
            (b"Modulations_F2 Cutoff_MW_Amount", b"0.6"),
        ])
        with self.assertRaises(RouteConflict):
            Preset.parse(data).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)
        # a different source on the new destination is not a conflict
        data = fixture([
            (b"Modulations_F1 Cutoff_MW_Amount", b"0.7"),
            (b"Modulations_F2 Cutoff_AT_Amount", b"0.6"),
        ])
        result, _ = Preset.parse(data).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)
        self.assertEqual(values(result)[b"Modulations_F2 Cutoff_MW_Amount"], b"0.7")

    def test_nothing_to_move_means_no_output(self):
        result, why = Preset.parse(fixture()).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)
        self.assertIsNone(result)
        self.assertEqual(why, ["no routes to F1 Cutoff"])

    def test_unknown_route_property_for_the_destination_fails_closed(self):
        data = fixture([(b"Modulations_F1 Cutoff_MW_Weird", b"1")])
        with self.assertRaises(PresetError):
            Preset.parse(data).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)

    def test_rule_validation(self):
        for args in [("F1 Cutoff", "F1 Cutoff"), ("bad_name", "F2 Cutoff"), ("F1 Cutoff", "x\ny"),
                     ("F1 Cutoff", ""), ("F1 Cutoff", "F2 Cutoff", "Bogus")]:
            with self.subTest(args=args), self.assertRaises(PresetError):
                Retarget(*args)

    def test_binary_payload_untouched(self):
        data = sample()
        result, _ = Preset.parse(data).convert(Retarget("F1 Cutoff", "F2 Cutoff"), ALLOWED)
        a, b = Preset.parse(data), Preset.parse(result)
        self.assertEqual(data[a.binary_start:], result[b.binary_start:])


class RecipeRetargetTests(unittest.TestCase):
    TEXT = """
[[step]]
op = "retarget"
from = "F1 Cutoff"
to = "F2 Cutoff"
source = "LFO 1"

[[step]]
op = "scale"
source = "LFO 1"
factor = 0.5
"""

    def test_parse_and_apply(self):
        recipe = Recipe.from_toml(self.TEXT)
        self.assertTrue(recipe.needs_destinations)
        result, _ = Preset.parse(sample()).convert(recipe, ALLOWED)
        v = values(result)
        self.assertEqual(v[b"Modulations_F2 Cutoff_LFO 1_Amount"], b"0.625")   # moved, then halved
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")      # MW stayed on F1

    def test_bad_retarget_steps(self):
        for body in ('from = "F1 Cutoff"', 'to = "F2 Cutoff"', 'from = "F1 Cutoff"\nto = "F1 Cutoff"',
                     'from = 3\nto = "F2 Cutoff"', 'from = "a_b"\nto = "F2 Cutoff"',
                     'from = "F1 Cutoff"\nto = "F2 Cutoff"\nfactor = 2'):
            with self.subTest(body), self.assertRaises(RecipeError):
                Recipe.from_toml(f'[[step]]\nop = "retarget"\n{body}\n')

    def test_package_level(self):
        data = package([("Pigments/User/B/One", sample()), ("Pigments/User/B/Two", fixture(name=b"Two"))])
        result = convert_package(data, rule=Retarget("F1 Cutoff", "F2 Cutoff"), destinations=ALLOWED)
        with zipfile.ZipFile(io.BytesIO(result.data)) as z:
            self.assertEqual(z.namelist(), ["Pigments/User/B/One_PA"])
        self.assertEqual(len(result.skipped), 1)


class DestinationListTests(unittest.TestCase):
    def test_list_and_load_roundtrip(self):
        data = package([("Pigments/User/B/One", sample())])
        self.assertEqual(list_destinations(data), {"F1 Cutoff", "F1 Resonance"})
        self.assertEqual(list_destinations(sample()), {"F1 Cutoff", "F1 Resonance"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dest.txt"
            path.write_text("# my list\nF1 Cutoff\n\n  F2 Cutoff  \n")
            self.assertEqual(load_destinations(path), frozenset({"F1 Cutoff", "F2 Cutoff"}))
            for bad in ("", "# only comments\n", "good\nbad_name\n", "x" * 100 + "\n"):
                path.write_text(bad)
                with self.subTest(bad[:20]), self.assertRaises(PresetError):
                    load_destinations(path)
            path.write_text("a\n" * 600_000)
            with self.assertRaisesRegex(PresetError, "too large"):
                load_destinations(path)


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main([str(a) for a in args])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_list_then_retarget_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Example").write_bytes(sample())
            code, out, _ = self.run_cli(root / "Example", "--list-destinations")
            self.assertEqual((code, out.split()), (0, ["F1", "Cutoff", "F1", "Resonance"]))
            self.assertEqual(out.strip().splitlines(), ["F1 Cutoff", "F1 Resonance"])
            (root / "dest.txt").write_text("F1 Cutoff\nF2 Cutoff\n")
            # without the allow-list: refused, nothing written
            code, _, err = self.run_cli(root / "Example", "--retarget-destination", "F1 Cutoff", "F2 Cutoff", "--output-folder", root / "o")
            self.assertEqual(code, 2)
            self.assertIn("--destinations-file", err)
            self.assertFalse((root / "o").exists())
            before = (root / "Example").read_bytes()
            code, out, _ = self.run_cli(root / "Example", "--retarget-destination", "F1 Cutoff", "F2 Cutoff",
                                        "--destinations-file", root / "dest.txt", "--from-modulator", "MW", "--output-folder", root / "o")
            self.assertEqual(code, 0, out)
            v = values((root / "o" / "Example_PA").read_bytes())
            self.assertIn(b"Modulations_F2 Cutoff_MW_Amount", v)
            self.assertIn(b"Modulations_F1 Cutoff_LFO 1_Amount", v)
            self.assertEqual((root / "Example").read_bytes(), before)

    def test_cli_rejects_bad_combinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Example").write_bytes(sample())
            (root / "dest.txt").write_text("F2 Cutoff\n")
            for extra in (["--scale-depth", "2"], ["--to-modulator", "AT"], ["--recipe", str(root / "r.toml")]):
                with self.subTest(extra=extra):
                    code, _, err = self.run_cli(root / "Example", "--retarget-destination", "F1 Cutoff", "F2 Cutoff",
                                                "--destinations-file", root / "dest.txt", *extra)
                    self.assertEqual(code, 2)
            code, _, err = self.run_cli(root / "Example", "--retarget-destination", "F1 Cutoff", "F2 Cutoff", "--destinations-file", root / "missing.txt")
            self.assertEqual(code, 2)

    def test_recipe_with_retarget_needs_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Example").write_bytes(sample())
            (root / "r.toml").write_text(RecipeRetargetTests.TEXT)
            code, _, err = self.run_cli(root / "Example", "--recipe", root / "r.toml", "--output-folder", root / "o")
            self.assertEqual(code, 2)
            self.assertIn("--destinations-file", err)
            (root / "dest.txt").write_text("F2 Cutoff\n")
            code, _, _ = self.run_cli(root / "Example", "--recipe", root / "r.toml", "--destinations-file", root / "dest.txt", "--output-folder", root / "o")
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
