# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.cli import main
from preset_alchemist.errors import PresetError, RouteConflict
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.rules import DEFAULT_RULE, Rule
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
        self.assertEqual(out.name, b"Example_Env3")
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
        self.assertEqual(DEFAULT_RULE.name_suffix, "_AT")

    def test_cli_source_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Example"
            src.write_bytes(fixture([(b"Modulations_Cutoff_Macro 3_Amount", b"0.6")]))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(src), "--source", "Macro 3", "--target", "MW", "--output", tmp + "/o"])
            self.assertEqual(code, 0)
            self.assertIn(b"Modulations_Cutoff_MW_Amount", keys((Path(tmp) / "o" / "Example_MW").read_bytes()))
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                main([str(src), "--source", "Nope"])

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
                code = main([str(src), "--inspect"])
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


if __name__ == "__main__":
    unittest.main()
