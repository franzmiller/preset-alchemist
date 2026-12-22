# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Depth math, encoding helpers and Step validation."""
import unittest

from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.rules import (
    Depth, Step, depth_to_stored, format_value, stored_to_depth, tagged_name,
)

# Measured from controlled saves in Pigments: stored = (depth + 1) / 2.
MEASURED = {-1.0: b"0", -0.5: b"0.25", -0.25: b"0.375", -0.1: b"0.44999999",
            0.0: b"0.5", 0.1: b"0.55000001", 0.25: b"0.625", 0.5: b"0.75", 1.0: b"1"}


class EncodingTests(unittest.TestCase):
    def test_matches_measured_pigments_values(self):
        for depth, stored in MEASURED.items():
            with self.subTest(depth=depth):
                self.assertEqual(format_value(depth_to_stored(depth)), stored)
                self.assertAlmostEqual(stored_to_depth(float(stored)), depth, places=6)

    def test_depth_is_kept_within_range(self):
        self.assertEqual(depth_to_stored(5), 1.0)
        self.assertEqual(depth_to_stored(-5), 0.0)

    def test_tagged_name_appends_then_bumps(self):
        self.assertEqual(tagged_name(b"Pad", b"_PA"), b"Pad_PA")
        self.assertEqual(tagged_name(b"Pad_PA", b"_PA"), b"Pad_PA2")
        self.assertEqual(tagged_name(b"Pad_PA9", b"_PA"), b"Pad_PA10")
        self.assertEqual(tagged_name(b"Pad_PAD", b"_PA"), b"Pad_PAD_PA")  # only a trailing tag counts


class DepthTests(unittest.TestCase):
    def test_each_operation(self):
        self.assertEqual(Depth(set_depth=0.3).apply(-0.9), 0.3)
        self.assertEqual(Depth(scale_depth=0.5).apply(0.5), 0.25)
        self.assertEqual(Depth(scale_depth=-1).apply(0.5), -0.5)
        self.assertEqual(Depth(shift_depth=-0.2).apply(0.5), 0.3)
        self.assertEqual(Depth(max_depth=0.3).apply(0.9), 0.3)
        self.assertEqual(Depth(max_depth=0.3).apply(-0.9), -0.9)       # max only caps upward
        self.assertEqual(Depth(min_depth=-0.3).apply(-0.9), -0.3)
        self.assertEqual(Depth(min_depth=0.2).apply(0.0), 0.2)         # raises weak routes up to a floor

    def test_order_is_scale_then_shift_then_limits_then_clamp(self):
        self.assertAlmostEqual(Depth(scale_depth=2, shift_depth=-0.3).apply(0.4), 0.5)
        self.assertEqual(Depth(scale_depth=10, max_depth=0.6).apply(0.4), 0.6)
        self.assertEqual(Depth(shift_depth=2).apply(0.9), 1.0)         # always within -1..1
        self.assertEqual(Depth(scale_depth=-1000).apply(0.9), -1.0)

    def test_validation(self):
        bad = [dict(), dict(set_depth=2), dict(set_depth=0.1, scale_depth=2), dict(set_depth=0.1, shift_depth=0.1),
               dict(scale_depth=float("nan")), dict(scale_depth=5000), dict(shift_depth=float("inf")),
               dict(min_depth=0.5, max_depth=0.1), dict(min_depth=-3), dict(max_depth="x")]
        for kwargs in bad:
            with self.subTest(kwargs=kwargs), self.assertRaises(PresetError):
                Depth(**kwargs)
        Depth(min_depth=-0.5, max_depth=0.5)   # valid


class StepTests(unittest.TestCase):
    D = Depth(scale_depth=0.5)

    def test_valid_steps(self):
        Step("add", "LFO 1", "F1 Cutoff")
        Step("add", "LFO 1", "F1 Cutoff", depth=Depth(set_depth=0.5))
        Step("remove", modulator="AT")
        Step("remove", target="F1 Cutoff")
        Step("copy", modulator="AT", to_target="F2 Cutoff")
        Step("reroute", target="F1 Cutoff", to_modulator="AT", depth=self.D)
        Step("depth", depth=self.D)                       # every route
        Step("depth", modulator="MW", target="F1 Cutoff", depth=self.D)

    def test_invalid_steps(self):
        D = self.D
        bad = {
            "unknown kind": dict(kind="explode"),
            "add needs both": dict(kind="add", modulator="AT"),
            "add with to": dict(kind="add", modulator="AT", target="F1 Cutoff", to_target="F2 Cutoff"),
            "add scale": dict(kind="add", modulator="AT", target="F1 Cutoff", depth=D),
            "add zero depth": dict(kind="add", modulator="AT", target="F1 Cutoff", depth=Depth(set_depth=0)),
            "remove everything": dict(kind="remove"),
            "remove with depth": dict(kind="remove", modulator="AT", depth=D),
            "remove with to": dict(kind="remove", modulator="AT", to_target="F2 Cutoff"),
            "reroute selects nothing": dict(kind="reroute", to_modulator="AT"),
            "reroute goes nowhere": dict(kind="reroute", modulator="AT"),
            "reroute to itself": dict(kind="reroute", modulator="AT", to_modulator="AT"),
            "copy to itself": dict(kind="copy", target="F1 Cutoff", to_target="F1 Cutoff"),
            "depth with to": dict(kind="depth", depth=D, to_modulator="AT"),
            "depth without options": dict(kind="depth"),
            "unknown modulator": dict(kind="remove", modulator="Bogus"),
            "unknown to-modulator": dict(kind="reroute", modulator="AT", to_modulator="Bogus"),
            "bad knob name": dict(kind="remove", target="bad_name"),
            "knob with newline": dict(kind="remove", target="x\ny"),
            "empty knob": dict(kind="remove", target=""),
            "bad suffix": dict(kind="remove", modulator="AT", suffix="../x"),
        }
        for label, kwargs in bad.items():
            with self.subTest(label), self.assertRaises(PresetError):
                Step(**kwargs)

    def test_matching_and_defaults(self):
        step = Step("depth", modulator="MW", depth=self.D)
        self.assertTrue(step.matches("F1 Cutoff", "MW"))
        self.assertFalse(step.matches("F1 Cutoff", "AT"))
        self.assertTrue(Step("depth", depth=self.D).matches("anything", "AT"))
        self.assertEqual(step.name_suffix, "_PA")
        self.assertEqual(Step("depth", depth=self.D, suffix="_x").name_suffix, "_x")

    def test_which_steps_write_knob_names(self):
        self.assertTrue(Step("add", "AT", "F1 Cutoff").needs_targets)
        self.assertEqual(Step("add", "AT", "F1 Cutoff").written_targets, ("F1 Cutoff",))
        self.assertTrue(Step("reroute", target="F1 Cutoff", to_target="F2 Cutoff").needs_targets)
        self.assertFalse(Step("reroute", modulator="AT", to_modulator="MW").needs_targets)
        self.assertFalse(Step("remove", modulator="AT").needs_targets)
        self.assertFalse(Step("depth", depth=self.D).needs_targets)


if __name__ == "__main__":
    unittest.main()
