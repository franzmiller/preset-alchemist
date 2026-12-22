# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Command-line behavior: no default operation, explicit names, route operations, depth options."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.cli import build_parser, main
from preset_alchemist.products.pigments.factory_bank import main as bank_main
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.rules import KNOWN_MODULATOR, MODULATORS
from test_converter import fixture
from test_packages import package


def run(entry, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = entry([str(a) for a in args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def sample():
    return fixture([
        (b"Modulations_F1 Cutoff_Macro 1_Amount", b"0.75"),
        (b"Modulations_F1 Cutoff_AT_Amount", b"0.625"),
        (b"Modulations_F1 Resonance_MW_Amount", b"0.6"),
    ])


def values(path):
    return {f.key: f.value for f in Preset.parse(Path(path).read_bytes()).fields}


class Workspace(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.src = self.root / "Example"
        self.src.write_bytes(sample())
        self.targets = self.root / "targets.txt"
        self.targets.write_text("F1 Cutoff\nF2 Cutoff\nF1 Resonance\n")

    def out(self, name):
        return self.root / "o" / name

    def listing(self):
        return sorted(p.name for p in self.root.iterdir())


class NoDefaultOperationTests(Workspace):
    def test_nothing_chosen_changes_nothing_and_explains(self):
        code, _, err = run(main, self.src)
        self.assertEqual(code, 2)
        for text in ("no operation chosen", "--recipe", "--add-route", "--re-route", "--scale-depth"):
            self.assertIn(text, err)
        self.assertEqual(self.listing(), ["Example", "targets.txt"])

    def test_only_selectors_is_still_no_operation(self):
        self.assertEqual(run(main, self.src, "--modulator", "AT")[0], 2)

    def test_invalid_combinations(self):
        cases = {
            "two route operations": ["--add-route", "--remove-route", "--modulator", "AT", "--target", "F1 Cutoff"],
            "recipe + route op": ["--recipe", "mpe-to-at", "--remove-route", "--modulator", "AT"],
            "recipe + depth": ["--recipe", "mpe-to-at", "--scale-depth", "2"],
            "recipe + selector": ["--recipe", "mpe-to-at", "--modulator", "AT"],
            "list + operation": ["--list-routes", "--recipe", "mpe-to-at"],
            "list + depth": ["--list-targets", "--scale-depth", "2"],
            "two lists": ["--list-routes", "--list-targets"],
            "to-modulator without route op": ["--scale-depth", "2", "--to-modulator", "AT"],
            "re-route without selector": ["--re-route", "--to-modulator", "AT"],
            "re-route without destination": ["--re-route", "--modulator", "AT"],
            "copy to itself": ["--copy-route", "--modulator", "AT", "--to-modulator", "AT"],
            "remove everything": ["--remove-route"],
            "add needs both": ["--add-route", "--modulator", "AT"],
            "add with scale": ["--add-route", "--modulator", "AT", "--target", "F1 Cutoff", "--scale-depth", "2"],
            "add at zero": ["--add-route", "--modulator", "AT", "--target", "F1 Cutoff", "--set-depth", "0"],
            "set + scale": ["--set-depth", "0.5", "--scale-depth", "2"],
            "min above max": ["--min-depth", "0.5", "--max-depth", "0.1"],
            "depth out of range": ["--set-depth", "3"],
            "unknown modulator": ["--remove-route", "--modulator", "Bogus"],
            "bad knob name": ["--remove-route", "--target", "a_b"],
        }
        for label, extra in cases.items():
            with self.subTest(label):
                code, _, err = run(main, self.src, *extra, "--targets-file", self.targets)
                self.assertEqual(code, 2, err)
        self.assertEqual(self.listing(), ["Example", "targets.txt"])

    def test_input_path_required_except_for_list_recipes(self):
        self.assertEqual(run(main, "--recipe", "mpe-to-at")[0], 2)
        self.assertEqual(run(main, "--list-recipes")[0], 0)


class OptionNameTests(Workspace):
    def test_old_and_abbreviated_names_are_rejected(self):
        for flag in (["--output", "x"], ["--output-folder", "x"], ["--source", "AT"], ["--from-modulator", "AT"],
                     ["--scale", "2"], ["--suffix", "_x"], ["--inspect"], ["--retarget", "A", "B"],
                     ["--retarget-destination", "A", "B"], ["--destinations", "x"], ["--destinations-file", "x"],
                     ["--list-destinations"], ["--mod", "AT"], ["--pa", "x"], ["--recipe-x"]):
            with self.subTest(flag=flag):
                self.assertEqual(run(main, self.src, "--recipe", "mpe-to-at", *flag)[0], 2)

    def test_bank_builder_names(self):
        for flag in (["--bank", "B", "--output", self.root / "x.pgtx"],
                     ["--bank-name", "B", "--output", self.root / "x.pgtx"]):
            with self.subTest(flag=flag):
                self.assertEqual(run(bank_main, self.root, *flag)[0], 2)

    def test_help_uses_knob_and_parameter_wording(self):
        _, out, _ = run(main, "--help")
        for text in ("knob", "parameter", "--path", "--modulator", "--target", "--re-route"):
            self.assertIn(text, out)
        self.assertNotIn("destination", out.lower())


class PigmentsScopeTests(Workspace):
    def test_help_and_version_say_it_is_tested_on_pigments_only(self):
        _, out, _ = run(main, "--help")
        flat = " ".join(out.split())
        self.assertIn("Tested on Arturia Pigments 7", flat)
        self.assertIn("only", flat)
        self.assertIn("AT, MW, Velo, KBD, EXP, Env VCA", flat)       # the Pigments modulator names are in the usage text
        self.assertIn("--list-targets", flat)                         # and knob names point at the listing option
        _, out, _ = run(main, "--version")
        self.assertIn("Tested on Arturia Pigments 7", out)

    def test_list_modulators_matches_what_is_accepted(self):
        code, out, _ = run(main, "--list-modulators")
        self.assertEqual(code, 0)
        shown = [line.split()[0] if not line.startswith(("Env VCA", "Env ", "LFO ", "Func ", "Comb ", "Macro "))
                 else " ".join(line.split()[:2]) for line in out.splitlines()[:len(MODULATORS)]]
        self.assertEqual(shown, [name for name, _ in MODULATORS])
        for name, _ in MODULATORS:
            with self.subTest(name):
                self.assertTrue(KNOWN_MODULATOR.fullmatch(name))
        self.assertIn("Tested on Arturia Pigments 7", out)
        self.assertEqual(run(main, "--list-modulators", "--list-routes")[0], 2)

    def test_a_non_pigments_preset_is_refused_clearly(self):
        other = self.root / "Other"
        other.write_bytes(b"22 serialization::archive 10 0 1 1 5 Other 0 0")
        code, _, err = run(main, other, "--remove-route", "--modulator", "AT")
        self.assertEqual(code, 1)
        self.assertIn("only been tested on Arturia Pigments 7", err)


class ReadmeTests(unittest.TestCase):
    def test_every_option_the_readme_mentions_exists(self):
        import re
        from preset_alchemist.products.pigments import factory_bank
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
        mentioned = set(re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", readme))
        real = {opt for action in build_parser()._actions for opt in action.option_strings}
        bank_help = io.StringIO()
        with contextlib.redirect_stdout(bank_help), contextlib.suppress(SystemExit):
            factory_bank.main(["--help"])
        real |= set(re.findall(r"(--[a-z][a-z-]*)", bank_help.getvalue()))
        self.assertGreater(len(mentioned), 20)      # sanity: the pattern really finds them
        self.assertEqual(sorted(mentioned - real), [])

    def test_every_option_is_documented_in_the_readme(self):
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text()
        for action in build_parser()._actions:
            for opt in action.option_strings:
                if opt.startswith("--") and opt not in ("--help", "--version"):
                    with self.subTest(opt):
                        self.assertIn(opt, readme)


class RecipeCliTests(Workspace):
    def test_list_recipes_shows_pinned_first(self):
        code, out, _ = run(main, "--list-recipes")
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[0].startswith("* mpe-to-at"))
        self.assertIn("soft-aftertouch", out)

    def test_mpe_to_at(self):
        self.src.write_bytes(fixture([(b"Modulations_F1 Cutoff_Macro 1_Amount", b"0.75")]))
        code, out, _ = run(main, self.src, "--recipe", "mpe-to-at", "--path", self.root / "o")
        self.assertEqual(code, 0, out)
        v = values(self.out("Example_AT"))
        self.assertEqual(Preset.parse(self.out("Example_AT").read_bytes()).name, b"Example_AT")
        self.assertNotIn(b"Modulations_F1 Cutoff_Macro 1_Amount", v)
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.75")

    def test_mpe_to_at_refuses_a_preset_that_already_has_an_at_route_there(self):
        code, _, err = run(main, self.src, "--recipe", "mpe-to-at", "--path", self.root / "o")   # sample() has both
        self.assertEqual(code, 1)
        self.assertIn("already routes", err)
        self.assertFalse((self.root / "o").exists())

    def test_name_suffix_overrides_the_recipe(self):
        self.src.write_bytes(fixture([(b"Modulations_F1 Cutoff_Macro 1_Amount", b"0.75")]))
        self.assertEqual(run(main, self.src, "--recipe", "mpe-to-at", "--name-suffix", "_x", "--path", self.root / "o")[0], 0)
        self.assertTrue(self.out("Example_x").exists())


class RouteOperationCliTests(Workspace):
    def test_re_route_modulator_needs_no_targets_file(self):
        code, out, _ = run(main, self.src, "--re-route", "--modulator", "MW", "--to-modulator", "Velo", "--path", self.root / "o")
        self.assertEqual(code, 0, out)
        v = values(self.out("Example_PA"))
        self.assertIn(b"Modulations_F1 Resonance_Velo_Amount", v)
        self.assertNotIn(b"Modulations_F1 Resonance_MW_Amount", v)

    def test_writing_a_knob_needs_the_targets_file(self):
        args = ["--re-route", "--target", "F1 Resonance", "--to-target", "F2 Cutoff", "--path", self.root / "o"]
        code, _, err = run(main, self.src, *args)
        self.assertEqual(code, 2)
        self.assertIn("--targets-file", err)
        self.assertFalse((self.root / "o").exists())
        self.assertEqual(run(main, self.src, *args, "--targets-file", self.targets)[0], 0)
        self.assertIn(b"Modulations_F2 Cutoff_MW_Amount", values(self.out("Example_PA")))

    def test_copy_add_remove(self):
        before = self.src.read_bytes()
        run(main, self.src, "--copy-route", "--modulator", "AT", "--to-target", "F2 Cutoff", "--targets-file", self.targets, "--path", self.root / "o")
        v = values(self.out("Example_PA"))
        self.assertIn(b"Modulations_F2 Cutoff_AT_Amount", v)
        self.assertIn(b"Modulations_F1 Cutoff_AT_Amount", v)
        run(main, self.src, "--add-route", "--modulator", "Velo", "--target", "F2 Cutoff", "--set-depth", "0.5",
            "--targets-file", self.targets, "--name-suffix", "_add", "--path", self.root / "o")
        self.assertEqual(values(self.out("Example_add"))[b"Modulations_F2 Cutoff_Velo_Amount"], b"0.75")
        run(main, self.src, "--remove-route", "--modulator", "MW", "--name-suffix", "_rm", "--path", self.root / "o")
        self.assertNotIn(b"Modulations_F1 Resonance_MW_Amount", values(self.out("Example_rm")))
        self.assertEqual(self.src.read_bytes(), before)                      # input never modified

    def test_dry_run_writes_nothing(self):
        code, out, _ = run(main, self.src, "--remove-route", "--modulator", "MW", "--dry-run", "--path", self.root / "o")
        self.assertEqual(code, 0)
        self.assertIn("WOULD WRITE", out)
        self.assertFalse((self.root / "o").exists())

    def test_conflict_rejects_the_bank_unless_skipped(self):
        # Macro 1 -> AT collides with the existing AT route on F1 Cutoff in "Clash" only
        bank = self.root / "Bank.pgtx"
        bank.write_bytes(package([
            ("Pigments/User/B/Clash", sample()),
            ("Pigments/User/B/Fine", fixture([(b"Modulations_F1 Cutoff_Macro 1_Amount", b"0.75")], name=b"Fine")),
        ]))
        args = ["--re-route", "--modulator", "Macro 1", "--to-modulator", "AT", "--path", self.root / "o"]
        code, _, err = run(main, bank, *args)
        self.assertEqual(code, 1)
        self.assertIn("already routes", err)
        self.assertFalse((self.root / "o").exists())
        code, out, _ = run(main, bank, *args, "--skip-conflicts")
        self.assertEqual(code, 0, out)
        self.assertIn("SKIP", out)
        self.assertTrue((self.root / "o" / "Bank_PA.pgtx").exists())


class DepthCliTests(Workspace):
    def test_depth_options_apply_to_every_route_without_a_selection(self):
        code, out, _ = run(main, self.src, "--scale-depth", "0.5", "--path", self.root / "o")
        self.assertEqual(code, 0, out)
        v = values(self.out("Example_PA"))
        self.assertEqual(v[b"Modulations_F1 Cutoff_Macro 1_Amount"], b"0.625")
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.5625")

    def test_selection_narrows_a_depth_change(self):
        run(main, self.src, "--invert-depth", "--modulator", "AT", "--path", self.root / "o")
        v = values(self.out("Example_PA"))
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.375")
        self.assertEqual(v[b"Modulations_F1 Cutoff_Macro 1_Amount"], b"0.75")

    def test_limits_shift_and_set(self):
        run(main, self.src, "--min-depth", "-0.3", "--max-depth", "0.3", "--name-suffix", "_lim", "--path", self.root / "o")
        v = values(self.out("Example_lim"))
        self.assertEqual(v[b"Modulations_F1 Cutoff_Macro 1_Amount"], b"0.64999998")
        run(main, self.src, "--shift-depth", "-0.5", "--target", "F1 Resonance", "--name-suffix", "_sh", "--path", self.root / "o")
        self.assertEqual(values(self.out("Example_sh"))[b"Modulations_F1 Resonance_MW_Amount"], b"0.34999999")
        run(main, self.src, "--set-depth", "1", "--modulator", "MW", "--name-suffix", "_set", "--path", self.root / "o")
        self.assertEqual(values(self.out("Example_set"))[b"Modulations_F1 Resonance_MW_Amount"], b"1")

    def test_invert_combines_with_scale(self):
        run(main, self.src, "--scale-depth", "0.5", "--invert-depth", "--modulator", "Macro 1", "--path", self.root / "o")
        self.assertEqual(values(self.out("Example_PA"))[b"Modulations_F1 Cutoff_Macro 1_Amount"], b"0.375")   # +0.5 * -0.5 = -0.25

    def test_route_operations_carry_depth_to_the_moved_routes(self):
        run(main, self.src, "--re-route", "--modulator", "MW", "--to-modulator", "Velo", "--scale-depth", "0.5", "--path", self.root / "o")
        v = values(self.out("Example_PA"))
        self.assertEqual(v[b"Modulations_F1 Resonance_Velo_Amount"], b"0.55000001")     # +0.2 -> +0.1
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.625")


class ReadOnlyCliTests(Workspace):
    def test_list_routes_and_list_targets(self):
        code, out, _ = run(main, self.src, "--list-routes")
        self.assertEqual(code, 0)
        self.assertIn("AT: 1 knob(s): F1 Cutoff", out)
        code, out, _ = run(main, self.src, "--list-targets")
        self.assertEqual(out.strip().splitlines(), ["F1 Cutoff", "F1 Resonance"])
        self.assertEqual(self.listing(), ["Example", "targets.txt"])

    def test_targets_file_is_validated(self):
        self.targets.write_text("good name\nbad_name\n")
        code, _, err = run(main, self.src, "--re-route", "--target", "F1 Cutoff", "--to-target", "F2 Cutoff", "--targets-file", self.targets)
        self.assertEqual(code, 2)
        self.assertIn("invalid knob", err)
        self.assertEqual(run(main, self.src, "--re-route", "--target", "F1 Cutoff", "--to-target", "F2 Cutoff",
                             "--targets-file", self.root / "missing.txt")[0], 2)


if __name__ == "__main__":
    unittest.main()
