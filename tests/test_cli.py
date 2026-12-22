# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Command-line behavior: no default operation, explicit option names, bundled recipes."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.cli import main
from preset_alchemist.errors import RecipeError
from preset_alchemist.products.pigments.factory_bank import main as bank_main
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.recipe import resolve_recipe
from test_converter import fixture


def run(entry, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = entry([str(a) for a in args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def sample():
    return fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.75")])


class NoDefaultOperationTests(unittest.TestCase):
    def test_nothing_chosen_changes_nothing_and_explains(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(sample())
            code, out, err = run(main, src)
            self.assertEqual(code, 2)
            self.assertIn("no operation chosen", err)
            self.assertIn("--recipe", err)
            self.assertIn("--from-modulator", err)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["Example"])

    def test_invalid_combinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(sample())
            cases = {
                "to without from": ["--to-modulator", "AT"],
                "scale without from": ["--scale-depth", "2"],
                "from alone": ["--from-modulator", "AT"],
                "recipe + from": ["--recipe", "mpe-to-at", "--from-modulator", "AT"],
                "recipe + scale": ["--recipe", "mpe-to-at", "--scale-depth", "2"],
                "list + operation": ["--list-routes", "--recipe", "mpe-to-at"],
                "two lists": ["--list-routes", "--list-destinations"],
                "unknown modulator": ["--from-modulator", "Bogus", "--to-modulator", "AT"],
                "same modulator, no scale": ["--from-modulator", "AT", "--to-modulator", "AT"],
            }
            for label, extra in cases.items():
                with self.subTest(label):
                    code, _, err = run(main, src, *extra)
                    self.assertEqual(code, 2, err)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["Example"])

    def test_input_path_required_except_for_list_recipes(self):
        self.assertEqual(run(main, "--recipe", "mpe-to-at")[0], 2)
        self.assertEqual(run(main, "--list-recipes")[0], 0)


class OptionNameTests(unittest.TestCase):
    def test_old_and_abbreviated_names_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(sample())
            for flag in (["--output", tmp], ["--source", "AT"], ["--target", "AT"], ["--scale", "2"],
                         ["--suffix", "_x"], ["--inspect"], ["--retarget", "A", "B"], ["--destinations", "x"],
                         ["--output-fold", tmp], ["--recipe-x"]):
                with self.subTest(flag=flag):
                    self.assertEqual(run(main, src, "--recipe", "mpe-to-at", *flag)[0], 2)

    def test_bank_builder_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            for flag in (["--bank", "B", "--output", tmp + "/x.pgtx"], ["--bank-name", "B", "--output", tmp + "/x.pgtx"]):
                with self.subTest(flag=flag):
                    self.assertEqual(run(bank_main, tmp, *flag)[0], 2)


class BundledRecipeTests(unittest.TestCase):
    def test_list_recipes_shows_pinned_first(self):
        code, out, _ = run(main, "--list-recipes")
        lines = [l for l in out.splitlines() if l.strip() and not l.startswith("*  ")]
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[0].startswith("* mpe-to-at"))
        self.assertIn("soft-aftertouch", out)
        self.assertIn("pinned", out)

    def test_mpe_to_at_matches_the_old_default_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(sample())
            code, out, _ = run(main, src, "--recipe", "mpe-to-at", "--output-folder", Path(tmp) / "o")
            self.assertEqual(code, 0, out)
            result = (Path(tmp) / "o" / "Example_AT").read_bytes()
            preset = Preset.parse(result)
            self.assertEqual(preset.name, b"Example_AT")
            self.assertIn(b"Modulations_Cutoff_AT_Amount", {f.key for f in preset.fields})

    def test_name_suffix_overrides_the_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(sample())
            self.assertEqual(run(main, src, "--recipe", "mpe-to-at", "--name-suffix", "_x", "--output-folder", Path(tmp) / "o")[0], 0)
            self.assertTrue((Path(tmp) / "o" / "Example_x").exists())

    def test_name_versus_path_resolution(self):
        self.assertEqual(resolve_recipe("mpe-to-at").name, "MPE to AT")
        with self.assertRaisesRegex(RecipeError, "No bundled recipe named 'nope'.*mpe-to-at"):
            resolve_recipe("nope")
        with tempfile.TemporaryDirectory() as tmp:
            # A file with a bundled recipe's bare name must not shadow it.
            (Path(tmp) / "mpe-to-at").write_text("garbage")
            (Path(tmp) / "mine.toml").write_text('[[step]]\nop="move"\nsource="LFO 1"\ntarget="LFO 2"\n')
            old = os.getcwd()
            os.chdir(tmp)
            try:
                self.assertEqual(resolve_recipe("mpe-to-at").name, "MPE to AT")
                self.assertEqual(len(resolve_recipe("./mine.toml").steps), 1)
                self.assertEqual(len(resolve_recipe("mine.toml").steps), 1)
            finally:
                os.chdir(old)

    def test_explicit_moves_still_work_without_a_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(fixture([(b"Modulations_Cutoff_AT_Amount", b"0.75")]))
            code, _, _ = run(main, src, "--from-modulator", "AT", "--scale-depth", "0.5", "--output-folder", Path(tmp) / "o")
            self.assertEqual(code, 0)
            fields = {f.key: f.value for f in Preset.parse((Path(tmp) / "o" / "Example_PA").read_bytes()).fields}
            self.assertEqual(fields[b"Modulations_Cutoff_AT_Amount"], b"0.625")


if __name__ == "__main__":
    unittest.main()
