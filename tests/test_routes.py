# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Route operations on a single preset: add, remove, copy, re-route and depth changes."""
import io
import unittest
import zipfile

from preset_alchemist.errors import PresetError, RouteConflict
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import Preset
from preset_alchemist.products.pigments.recipe import Recipe
from preset_alchemist.products.pigments.rules import Depth, Step
from test_converter import fixture
from test_packages import package

ALLOWED = frozenset({"F1 Cutoff", "F2 Cutoff", "F1 Resonance", "Pan", "Dry/Wet"})


def sample():
    return fixture([
        (b"Modulations_F1 Cutoff_LFO 1_Amount", b"0.75"),               # depth +0.5
        (b"Modulations_F1 Cutoff_LFO 1_SideChain", b"0.56666666"),
        (b"Modulations_F1 Cutoff_LFO 1_SideChainAmount", b"0.75"),
        (b"Modulations_F1 Cutoff_MW_Amount", b"0.625"),                 # depth +0.25
        (b"Modulations_F1 Resonance_AT_Amount", b"0.6"),                # depth +0.2
        (b"Modulations_Pan_Env 3_SideChain", b"0.76666665"),            # zero depth: no Amount key
    ])


def values(data):
    return {f.key: f.value for f in Preset.parse(data).fields}


def run(step, data=None, allowed=ALLOWED):
    data = sample() if data is None else data
    result, labels = Preset.parse(data).convert(step, allowed)
    return result, labels, data


def assert_same_binary(test, before, after):
    a, b = Preset.parse(before), Preset.parse(after)
    test.assertEqual(before[a.binary_start:], after[b.binary_start:])


class RerouteTests(unittest.TestCase):
    def test_move_to_another_modulator_keeps_every_field(self):
        result, labels, data = run(Step("reroute", modulator="LFO 1", to_modulator="Env 2"))
        v = values(result)
        self.assertEqual(labels, ["Env 2 -> F1 Cutoff"])
        self.assertEqual(v[b"Modulations_F1 Cutoff_Env 2_Amount"], b"0.75")
        self.assertEqual(v[b"Modulations_F1 Cutoff_Env 2_SideChain"], b"0.56666666")
        self.assertEqual(v[b"Modulations_F1 Cutoff_Env 2_SideChainAmount"], b"0.75")
        self.assertFalse([k for k in v if b"_LFO 1_" in k])
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")          # others untouched
        self.assertEqual(len(Preset.parse(result).fields), len(Preset.parse(data).fields))
        self.assertEqual(Preset.parse(result).name, b"Example_PA")
        assert_same_binary(self, data, result)

    def test_move_to_another_knob(self):
        result, labels, _ = run(Step("reroute", target="F1 Cutoff", to_target="F2 Cutoff"))
        v = values(result)
        self.assertEqual(sorted(labels), ["LFO 1 -> F2 Cutoff", "MW -> F2 Cutoff"])
        self.assertEqual(v[b"Modulations_F2 Cutoff_MW_Amount"], b"0.625")
        self.assertEqual(v[b"Modulations_F1 Resonance_AT_Amount"], b"0.6")

    def test_modulator_and_knob_can_change_together(self):
        result, labels, _ = run(Step("reroute", modulator="MW", target="F1 Cutoff", to_modulator="AT", to_target="F2 Cutoff"))
        self.assertEqual(labels, ["AT -> F2 Cutoff"])
        self.assertIn(b"Modulations_F2 Cutoff_AT_Amount", values(result))

    def test_only_the_selected_modulator_moves(self):
        result, _, _ = run(Step("reroute", modulator="MW", target="F1 Cutoff", to_target="F2 Cutoff"))
        v = values(result)
        self.assertIn(b"Modulations_F2 Cutoff_MW_Amount", v)
        self.assertIn(b"Modulations_F1 Cutoff_LFO 1_Amount", v)

    def test_depth_applies_only_to_moved_routes(self):
        step = Step("reroute", modulator="LFO 1", to_modulator="AT", depth=Depth(scale_depth=0.5))
        v = values(run(step)[0])
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.625")          # +0.5 -> +0.25
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_SideChainAmount"], b"0.75")  # sidechain depth not scaled
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")

    def test_writing_a_knob_needs_the_allow_list(self):
        step = Step("reroute", target="F1 Cutoff", to_target="F2 Cutoff")
        with self.assertRaisesRegex(PresetError, "allow-list"):
            run(step, allowed=None)
        with self.assertRaisesRegex(PresetError, "not in the allow-list"):
            run(Step("reroute", target="F1 Cutoff", to_target="Bogus Knob"))
        run(Step("reroute", modulator="LFO 1", to_modulator="AT"), allowed=None)   # modulator-only: no list needed

    def test_conflicts(self):
        with self.assertRaisesRegex(RouteConflict, "already routes"):
            run(Step("reroute", modulator="LFO 1", to_modulator="MW"))            # MW -> F1 Cutoff exists
        data = fixture([(b"Modulations_A_MW_Amount", b"0.7"), (b"Modulations_B_MW_Amount", b"0.7")])
        with self.assertRaises(RouteConflict):                                     # two routes collapsing onto one
            run(Step("reroute", modulator="MW", to_target="F2 Cutoff"), data)
        # a different modulator already on the new knob is fine
        data = fixture([(b"Modulations_F1 Cutoff_MW_Amount", b"0.7"), (b"Modulations_F2 Cutoff_AT_Amount", b"0.6")])
        run(Step("reroute", target="F1 Cutoff", to_target="F2 Cutoff"), data)

    def test_nothing_selected_means_no_output(self):
        result, why, _ = run(Step("reroute", modulator="Velo", to_modulator="AT"))
        self.assertIsNone(result)
        self.assertEqual(why, ["no matching routes"])

    def test_unknown_route_property_fails_closed(self):
        data = fixture([(b"Modulations_F1 Cutoff_MW_Weird", b"1")])
        with self.assertRaisesRegex(PresetError, "Unsupported route property"):
            run(Step("reroute", modulator="MW", to_modulator="AT"), data)


class CopyTests(unittest.TestCase):
    def test_copy_keeps_the_original_and_adds_the_copy(self):
        result, labels, data = run(Step("copy", modulator="LFO 1", to_target="F2 Cutoff"))
        v, before = values(result), values(data)
        self.assertEqual(labels, ["LFO 1 -> F2 Cutoff"])
        for suffix in (b"Amount", b"SideChain", b"SideChainAmount"):
            self.assertEqual(v[b"Modulations_F2 Cutoff_LFO 1_" + suffix], before[b"Modulations_F1 Cutoff_LFO 1_" + suffix])
            self.assertEqual(v[b"Modulations_F1 Cutoff_LFO 1_" + suffix], before[b"Modulations_F1 Cutoff_LFO 1_" + suffix])
        self.assertEqual(len(Preset.parse(result).fields), len(Preset.parse(data).fields) + 3)
        assert_same_binary(self, data, result)

    def test_depth_applies_to_the_copy_only(self):
        result, _, _ = run(Step("copy", modulator="MW", to_modulator="AT", depth=Depth(set_depth=-0.5)))
        v = values(result)
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.25")
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")

    def test_copy_can_give_a_zero_depth_route_a_depth(self):
        result, _, _ = run(Step("copy", target="Pan", to_target="F2 Cutoff", depth=Depth(set_depth=0.5)))
        v = values(result)
        self.assertEqual(v[b"Modulations_F2 Cutoff_Env 3_Amount"], b"0.75")
        self.assertEqual(v[b"Modulations_F2 Cutoff_Env 3_SideChain"], b"0.76666665")

    def test_copy_conflict(self):
        with self.assertRaises(RouteConflict):
            run(Step("copy", modulator="LFO 1", to_modulator="MW"))


class AddTests(unittest.TestCase):
    def test_default_depth_is_what_pigments_gives_a_new_route(self):
        result, labels, data = run(Step("add", "Velo", "F2 Cutoff"))
        self.assertEqual(labels, ["Velo -> F2 Cutoff"])
        self.assertEqual(values(result)[b"Modulations_F2 Cutoff_Velo_Amount"], b"0.625")   # +0.25
        self.assertEqual(len(Preset.parse(result).fields), len(Preset.parse(data).fields) + 1)
        assert_same_binary(self, data, result)

    def test_explicit_depth(self):
        result, _, _ = run(Step("add", "Velo", "F2 Cutoff", depth=Depth(set_depth=-1)))
        self.assertEqual(values(result)[b"Modulations_F2 Cutoff_Velo_Amount"], b"0")

    def test_existing_route_is_a_conflict_even_if_it_has_no_amount(self):
        with self.assertRaises(RouteConflict):
            run(Step("add", "MW", "F1 Cutoff"))
        with self.assertRaises(RouteConflict):
            run(Step("add", "Env 3", "Pan"), allowed=ALLOWED)     # sidechain-only route still counts

    def test_knob_must_be_on_the_allow_list(self):
        with self.assertRaisesRegex(PresetError, "allow-list"):
            run(Step("add", "Velo", "F2 Cutoff"), allowed=None)
        with self.assertRaisesRegex(PresetError, "not in the allow-list"):
            run(Step("add", "Velo", "Bogus Knob"))

    def test_added_route_survives_a_second_edit(self):
        first, _, _ = run(Step("add", "Velo", "F2 Cutoff"))
        second, _, _ = run(Step("depth", modulator="Velo", depth=Depth(scale_depth=0.5)), first)
        self.assertEqual(values(second)[b"Modulations_F2 Cutoff_Velo_Amount"], b"0.5625")


class RemoveTests(unittest.TestCase):
    def test_remove_by_modulator_drops_every_field_of_those_routes(self):
        result, labels, data = run(Step("remove", modulator="LFO 1"))
        v = values(result)
        self.assertEqual(labels, ["LFO 1 -> F1 Cutoff"])
        self.assertFalse([k for k in v if b"_LFO 1_" in k])
        self.assertEqual(len(Preset.parse(result).fields), len(Preset.parse(data).fields) - 3)
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")
        assert_same_binary(self, data, result)

    def test_remove_by_knob_and_by_both(self):
        v = values(run(Step("remove", target="F1 Cutoff"))[0])
        self.assertFalse([k for k in v if k.startswith(b"Modulations_F1 Cutoff_")])
        v = values(run(Step("remove", modulator="MW", target="F1 Cutoff"))[0])
        self.assertNotIn(b"Modulations_F1 Cutoff_MW_Amount", v)
        self.assertIn(b"Modulations_F1 Cutoff_LFO 1_Amount", v)

    def test_remove_the_last_routes_in_a_table(self):
        data = fixture([(b"Modulations_F1 Cutoff_MW_Amount", b"0.7")])
        result, _, _ = run(Step("remove", modulator="MW"), data)
        self.assertEqual([f.key for f in Preset.parse(result).fields], [b"AfterTouchCurve_LastActivePointIndex"])

    def test_remove_then_add_round_trip(self):
        removed, _, data = run(Step("remove", modulator="MW"))
        restored, _, _ = run(Step("add", "MW", "F1 Cutoff", depth=Depth(set_depth=0.25)), removed)
        self.assertEqual(values(restored)[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")
        self.assertEqual(len(Preset.parse(restored).fields), len(Preset.parse(data).fields))

    def test_nothing_to_remove(self):
        self.assertIsNone(run(Step("remove", modulator="Velo"))[0])


class DepthTests(unittest.TestCase):
    def depth(self, depth, **select):
        result, labels, _ = run(Step("depth", depth=depth, **select))
        return result, labels

    def test_scale_shift_and_set(self):
        v = values(self.depth(Depth(scale_depth=0.5), modulator="LFO 1")[0])
        self.assertEqual(v[b"Modulations_F1 Cutoff_LFO 1_Amount"], b"0.625")
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")          # not selected
        v = values(self.depth(Depth(shift_depth=-0.5), modulator="LFO 1")[0])
        self.assertEqual(v[b"Modulations_F1 Cutoff_LFO 1_Amount"], b"0.5")
        v = values(self.depth(Depth(set_depth=-0.5), target="F1 Resonance")[0])
        self.assertEqual(v[b"Modulations_F1 Resonance_AT_Amount"], b"0.25")

    def test_no_selection_changes_every_route(self):
        v = values(self.depth(Depth(scale_depth=0))[0])
        for key in (b"Modulations_F1 Cutoff_LFO 1_Amount", b"Modulations_F1 Cutoff_MW_Amount", b"Modulations_F1 Resonance_AT_Amount"):
            self.assertEqual(v[key], b"0.5")
        self.assertEqual(v[b"Modulations_F1 Cutoff_LFO 1_SideChainAmount"], b"0.75")   # sidechain untouched

    def test_limits(self):
        v = values(self.depth(Depth(max_depth=0.3))[0])
        self.assertEqual(v[b"Modulations_F1 Cutoff_LFO 1_Amount"], b"0.64999998")      # +0.5 capped to +0.3
        self.assertEqual(v[b"Modulations_F1 Cutoff_MW_Amount"], b"0.625")              # already below
        v = values(self.depth(Depth(min_depth=0.4), modulator="AT")[0])
        self.assertEqual(v[b"Modulations_F1 Resonance_AT_Amount"], b"0.69999999")      # +0.2 raised to +0.4

    def test_zero_depth_route_without_amount(self):
        # Scaling leaves it at zero, so nothing is written for it.
        result, labels = self.depth(Depth(scale_depth=3), target="Pan")
        self.assertIsNone(result)
        # Setting or shifting gives it a depth, which adds an Amount key.
        result, _ = self.depth(Depth(set_depth=0.5), target="Pan")
        self.assertEqual(values(result)[b"Modulations_Pan_Env 3_Amount"], b"0.75")
        result, _ = self.depth(Depth(shift_depth=-0.5), target="Pan")
        self.assertEqual(values(result)[b"Modulations_Pan_Env 3_Amount"], b"0.25")
        # A result of exactly zero needs no key.
        self.assertIsNone(self.depth(Depth(set_depth=0.0), target="Pan")[0])

    def test_unchanged_means_no_output(self):
        self.assertIsNone(self.depth(Depth(scale_depth=1.0))[0])
        self.assertIsNone(self.depth(Depth(max_depth=1.0))[0])

    def test_table_stays_consistent(self):
        result, _ = self.depth(Depth(set_depth=0.5))
        parsed = Preset.parse(result)     # parse enforces the stored count
        self.assertEqual(len(parsed.fields), len(Preset.parse(sample()).fields) + 1)   # Pan gained an Amount


class RecipeApplicationTests(unittest.TestCase):
    TEXT = """
[[step]]
op = "reroute"
modulator = "LFO 1"
to_modulator = "AT"
scale_depth = 0.5

[[step]]
op = "depth"
modulator = "AT"
shift_depth = 0.1
"""

    def test_steps_chain_and_the_name_is_tagged_once(self):
        result, labels, _ = run(Recipe.from_toml(self.TEXT))
        v = values(result)
        self.assertEqual(v[b"Modulations_F1 Cutoff_AT_Amount"], b"0.67500001")        # +0.5 -> +0.25 -> +0.35
        self.assertEqual(v[b"Modulations_F1 Resonance_AT_Amount"], b"0.64999998")      # AT elsewhere also shifted (+0.2 -> +0.3)
        self.assertEqual(Preset.parse(result).name, b"Example_PA")

    def test_a_step_with_nothing_to_do_is_skipped(self):
        recipe = Recipe.from_toml('[[step]]\nop="remove"\nmodulator="Velo"\n[[step]]\nop="remove"\nmodulator="MW"\n')
        result, _, _ = run(recipe)
        self.assertNotIn(b"Modulations_F1 Cutoff_MW_Amount", values(result))

    def test_nothing_matches_means_no_output(self):
        self.assertIsNone(run(Recipe.from_toml('[[step]]\nop="remove"\nmodulator="Velo"\n'))[0])

    def test_later_steps_see_earlier_output(self):
        recipe = Recipe.from_toml(
            '[[step]]\nop="add"\nmodulator="Velo"\ntarget="F2 Cutoff"\n'
            '[[step]]\nop="reroute"\nmodulator="Velo"\nto_modulator="KBD"\n')
        self.assertIn(b"Modulations_F2 Cutoff_KBD_Amount", values(run(recipe)[0]))

    def test_package_level_conflict_policy(self):
        good = ("Pigments/User/B/Good", sample())
        clash = ("Pigments/User/B/Clash", fixture([(b"Modulations_F1 Cutoff_LFO 1_Amount", b"0.7"), (b"Modulations_F1 Cutoff_MW_Amount", b"0.6")]))
        none = ("Pigments/User/B/None", fixture(name=b"None"))
        step = Step("reroute", modulator="LFO 1", to_modulator="MW")
        bank = package([clash, none, ("Pigments/User/B/Ok", fixture([(b"Modulations_F1 Cutoff_LFO 1_Amount", b"0.7")], name=b"Ok"))])
        with self.assertRaises(RouteConflict):
            convert_package(bank, operation=step)
        result = convert_package(bank, operation=step, skip_conflicts=True)
        with zipfile.ZipFile(io.BytesIO(result.data)) as z:
            self.assertEqual(z.namelist(), ["Pigments/User/B/Ok_PA"])


if __name__ == "__main__":
    unittest.main()
