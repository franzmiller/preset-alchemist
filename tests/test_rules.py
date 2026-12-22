# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.cli import main
from preset_alchemist.errors import PresetError, RouteConflict
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.rules import Rule, scale_amount, tagged_name
from test_converter import fixture


def keys(data):
    return {f.key: f.value for f in Preset.parse(data).fields}


class RuleTests(unittest.TestCase):
    def test_any_source_to_any_target(self):
        data = fixture([
            (b"Modulations_Cutoff_LFO 2_Amount", b"0.4"),
            (b"Modulations_Cutoff_LFO 2_SideChain", b"0.1"),
            (b"Modulations_Pan_LFO 1_Amount", b"0.9"),
        ])
        result, routes = Preset.parse(data).convert(Rule("LFO 2", "Env 3"))
        out = Preset.parse(result)
        self.assertEqual(routes, ["Cutoff"])
        self.assertEqual(out.name, b"Example_PA")
        values = keys(result)
        self.assertEqual(values[b"Modulations_Cutoff_Env 3_Amount"], b"0.4")
        self.assertEqual(values[b"Modulations_Cutoff_Env 3_SideChain"], b"0.1")
        self.assertEqual(values[b"Modulations_Pan_LFO 1_Amount"], b"0.9")  # other sources untouched
        self.assertNotIn(b"Modulations_Cutoff_LFO 2_Amount", values)

    def test_reverse_at_to_macro1_and_custom_suffix(self):
        data = fixture([(b"Modulations_Cutoff_AT_Amount", b"0.5")])
        result, _ = Preset.parse(data).convert(Rule("AT", "Macro 1", suffix="_M1"))
        self.assertEqual(Preset.parse(result).name, b"Example_M1")
        self.assertIn(b"Modulations_Cutoff_Macro 1_Amount", keys(result))

    def test_conflict_uses_target_source(self):
        data = fixture([
            (b"Modulations_Cutoff_MW_Amount", b"1"),
            (b"Modulations_Cutoff_Velo_Amount", b"0.5"),
        ])
        with self.assertRaisesRegex(RouteConflict, "Velo assignment conflicts"):
            Preset.parse(data).convert(Rule("MW", "Velo"))

    def test_no_routes_message_names_source(self):
        result, reason = Preset.parse(fixture()).convert(Rule("KBD", "AT"))
        self.assertIsNone(result)
        self.assertEqual(reason, ["no KBD routes"])

    def test_unsupported_property_fails_closed_for_any_source(self):
        data = fixture([(b"Modulations_Cutoff_LFO 1_Curve", b"1")])
        with self.assertRaisesRegex(PresetError, "Unsupported LFO 1"):
            Preset.parse(data).convert(Rule("LFO 1", "AT"))

    def test_rule_validation(self):
        for args in [("Bogus", "AT"), ("AT", "AT"), ("Macro 1", "Mac_ro 2"), ("Macro 1", "AT", "../x")]:
            with self.subTest(args=args), self.assertRaises(PresetError):
                Rule(*args)

    def test_cli_source_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(fixture([(b"Modulations_Cutoff_Macro 3_Amount", b"0.6")]))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(src), "--from-modulator", "Macro 3", "--to-modulator", "MW", "--output-folder", tmp + "/o"])
            self.assertEqual(code, 0)
            self.assertIn(b"Modulations_Cutoff_MW_Amount", keys((Path(tmp) / "o" / "Example_PA").read_bytes()))
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                main([str(src), "--from-modulator", "Nope"])

    def test_inspect_is_read_only_and_lists_routes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(fixture([
                (b"Modulations_Cutoff_LFO 2_Amount", b"0.4"),
                (b"Modulations_Pan_AT_Amount", b"0.9"),
                (b"Modulations_Pan_AT_SideChain", b"0.1"),
            ]))
            before = src.read_bytes()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(src), "--list-routes"])
            self.assertEqual(code, 0)
            self.assertIn("LFO 2: 1 destination(s): Cutoff", out.getvalue())
            self.assertIn("AT: 1 destination(s): Pan", out.getvalue())
            self.assertEqual(src.read_bytes(), before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["Example"])

    def test_help_and_version_carry_the_disclaimer(self):
        for flag in ("--help", "--version"):
            out = io.StringIO()
            with self.subTest(flag=flag), contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
                main([flag])
            self.assertEqual(ctx.exception.code, 0)
            self.assertIn("not affiliated with, endorsed by", out.getvalue().replace("\n", " "))


# Real encoding, measured from controlled saves in Pigments: stored = (knob + 1) / 2.
MEASURED = {-1.0: b"0", -0.5: b"0.25", -0.25: b"0.375", -0.1: b"0.44999999",
            0.1: b"0.55000001", 0.25: b"0.625", 0.5: b"0.75", 1.0: b"1"}


class NamingAndScaleTests(unittest.TestCase):
    def test_tagged_name_appends_then_bumps(self):
        self.assertEqual(tagged_name(b"Pad", b"_PA"), b"Pad_PA")
        self.assertEqual(tagged_name(b"Pad_PA", b"_PA"), b"Pad_PA2")
        self.assertEqual(tagged_name(b"Pad_PA9", b"_PA"), b"Pad_PA10")
        self.assertEqual(tagged_name(b"Pad_PAD", b"_PA"), b"Pad_PAD_PA")  # only a trailing tag counts

    def test_default_suffixes(self):
        self.assertEqual(Rule("Macro 1", "AT").name_suffix, "_PA")   # no special case any more
        self.assertEqual(Rule("Macro 1", "AT", scale=0.5).name_suffix, "_PA")
        self.assertEqual(Rule("LFO 1", "Env 3").name_suffix, "_PA")
        self.assertEqual(Rule("LFO 1", "Env 3", "_x").name_suffix, "_x")

    def test_scale_matches_measured_pigments_encoding(self):
        for knob, stored in MEASURED.items():
            half = scale_amount(float(stored), 0.5)
            self.assertAlmostEqual(half, (knob * 0.5 + 1) / 2, places=6, msg=f"knob {knob}")
        self.assertEqual(scale_amount(0.75, 2), 1.0)      # +0.5 doubled -> +1.0
        self.assertEqual(scale_amount(0.75, 4), 1.0)      # clamped
        self.assertEqual(scale_amount(0.75, -1), 0.25)    # polarity flip
        self.assertEqual(scale_amount(0.5, 7), 0.5)       # zero depth stays zero

    def test_scale_in_place_and_with_move(self):
        data = fixture([
            (b"Modulations_Cutoff_AT_Amount", b"0.75"),
            (b"Modulations_Cutoff_AT_SideChainAmount", b"0.75"),
            (b"Modulations_Pan_AT_SideChain", b"0.56666666"),   # no Amount key: zero depth
            (b"Modulations_Pitch_MW_Amount", b"0.75"),
        ])
        result, routes = Preset.parse(data).convert(Rule("AT", "AT", scale=0.5))
        values = keys(result)
        self.assertEqual(routes, ["Cutoff", "Pan"])
        self.assertEqual(values[b"Modulations_Cutoff_AT_Amount"], b"0.625")       # +0.5 -> +0.25
        self.assertEqual(values[b"Modulations_Cutoff_AT_SideChainAmount"], b"0.75")  # sidechain untouched
        self.assertEqual(values[b"Modulations_Pan_AT_SideChain"], b"0.56666666")
        self.assertEqual(values[b"Modulations_Pitch_MW_Amount"], b"0.75")          # other sources untouched
        self.assertEqual(Preset.parse(result).name, b"Example_PA")
        moved, _ = Preset.parse(data).convert(Rule("MW", "Velo", scale=-1))
        self.assertEqual(keys(moved)[b"Modulations_Pitch_Velo_Amount"], b"0.25")

    def test_rule_validation_for_scale(self):
        with self.assertRaises(PresetError):
            Rule("AT", "AT")                       # nothing to do
        for bad in (float("nan"), float("inf"), 5000):
            with self.subTest(bad=bad), self.assertRaises(PresetError):
                Rule("AT", "AT", scale=bad)

    def test_cli_scale_in_place_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(fixture([(b"Modulations_Cutoff_AT_Amount", b"0.75")]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(src), "--from-modulator", "AT", "--scale-depth", "0.5", "--output-folder", tmp + "/o"]), 0)
            self.assertEqual(keys((Path(tmp) / "o" / "Example_PA").read_bytes())[b"Modulations_Cutoff_AT_Amount"], b"0.625")
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                main([str(src), "--from-modulator", "AT"])  # in place without --scale


if __name__ == "__main__":
    unittest.main()
