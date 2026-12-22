# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.cli import main
from preset_alchemist.core.boost import sized
from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.preset import PREFIX, Preset
from preset_alchemist.products.pigments.rules import Step


# The classic MPE-slide (Macro 1) -> aftertouch move, as an explicit rule (there is no default).
AT_RULE = Step("reroute", modulator="Macro 1", to_modulator="AT", suffix="_AT")


def fixture(extra=(), name=b"Example"):
    fields = [(b"AfterTouchCurve_LastActivePointIndex", b"0.33333334"), *extra]
    # Synthetic metadata; the converter intentionally leaves this opaque.
    header = PREFIX + sized(name) + b" 4 User 0 0 0 0 7 0 0 0 0 0 0 "
    table = str(len(fields)).encode() + b" 0 0 0 "
    table += b" ".join(sized(key) + b" " + value for key, value in fields)
    payload = b"\x00\xff\x01 123 Macro 1\n"
    return header + table + b" 1 0 4 Blob " + sized(payload) + b"\n"


class ConversionTests(unittest.TestCase):
    def test_routes_sidechains_and_binary_preserved(self):
        original = fixture([
            (b"Modulations_Cutoff_Macro 1_Amount", b"-0.75"),
            (b"Modulations_Cutoff_Macro 1_Activated", b"0"),
            (b"Modulations_Cutoff_Macro 1_SideChain", b"0.2"),
            (b"Modulations_Cutoff_Macro 1_SideChainAmount", b"0.8"),
            (b"Modulations_Pan_Macro 2_Amount", b"0.25"),
        ], name="Clarté".encode())
        source = Preset.parse(original)
        result, routes = source.convert(AT_RULE)
        converted = Preset.parse(result)
        self.assertEqual(converted.name, "Clarté_AT".encode())
        self.assertEqual(routes, ["AT -> Cutoff"])
        values = {f.key: f.value for f in converted.fields}
        self.assertEqual(values[b"Modulations_Cutoff_AT_Amount"], b"-0.75")
        self.assertEqual(values[b"Modulations_Cutoff_AT_Activated"], b"0")
        self.assertEqual(values[b"Modulations_Cutoff_AT_SideChain"], b"0.2")
        self.assertEqual(values[b"Modulations_Cutoff_AT_SideChainAmount"], b"0.8")
        self.assertEqual(values[b"Modulations_Pan_Macro 2_Amount"], b"0.25")
        self.assertEqual(original[source.binary_start:], result[converted.binary_start:])
        self.assertIsNone(converted.convert(AT_RULE)[0])

    def test_collision_rejects_whole_preset(self):
        preset = Preset.parse(fixture([
            (b"Modulations_Cutoff_Macro 1_Amount", b"1"),
            (b"Modulations_Cutoff_AT_Amount", b"0.5"),
        ]))
        with self.assertRaisesRegex(PresetError, "already routes"):
            preset.convert(AT_RULE)

    def test_existing_at_metadata_also_conflicts(self):
        preset = Preset.parse(fixture([
            (b"Modulations_Cutoff_Macro 1_Amount", b"0.7"),
            (b"Modulations_Cutoff_AT_Activated", b"0"),
        ]))
        with self.assertRaisesRegex(PresetError, "already routes"):
            preset.convert(AT_RULE)

    def test_unknown_property_rejected(self):
        with self.assertRaises(PresetError):
            Preset.parse(fixture([(b"Modulations_Cutoff_Macro 1_NewProperty", b"1")])).convert(AT_RULE)

    def test_route_without_amount_key_is_zero_depth_and_converts(self):
        # Pigments omits default values, so a route at depth 0.0 stores no Amount.
        result, routes = Preset.parse(fixture([
            (b"Modulations_Cutoff_Macro 1_SideChain", b"0.56666666"),
            (b"Modulations_Cutoff_Macro 1_SideChainAmount", b"0.75"),
        ])).convert(AT_RULE)
        values = {f.key: f.value for f in Preset.parse(result).fields}
        self.assertEqual(routes, ["AT -> Cutoff"])
        self.assertEqual(values[b"Modulations_Cutoff_AT_SideChain"], b"0.56666666")
        self.assertNotIn(b"Modulations_Cutoff_AT_Amount", values)

    def test_corrupt_or_unsupported_data_rejected(self):
        for data in (b"not a preset", fixture()[:-5], fixture().replace(b"4 Blob", b"9000 Blob"), fixture() + b"extra"):
            with self.subTest(data=data[:30]), self.assertRaises(PresetError):
                Preset.parse(data)

    def test_no_routes_skipped(self):
        self.assertIsNone(Preset.parse(fixture()).convert(AT_RULE)[0])

    def test_legacy_parameter_start_and_binary_metadata(self):
        raw = fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.7")])
        raw = raw.replace(
            b"36 AfterTouchCurve_LastActivePointIndex 0.33333334",
            b"14 ArpSeq_ArpMode 0.2",
        ).replace(b" 1 0 4 Blob ", b" 1 0 0 0 4 Blob ")
        source = Preset.parse(raw)
        result, routes = source.convert(AT_RULE)
        output = Preset.parse(result)
        self.assertEqual(routes, ["AT -> Cutoff"])
        self.assertEqual(source.fields[0].key, b"ArpSeq_ArpMode")
        self.assertEqual(raw[source.binary_start:], result[output.binary_start:])
        self.assertIn(b"Modulations_Cutoff_AT_Amount", {f.key for f in output.fields})

    def test_cli_dry_run_one_output_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Example"
            original = fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"1")])
            source.write_bytes(original)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(source), "--recipe", "mpe-to-at", "--dry-run"]), 0)
                self.assertEqual(list(root.iterdir()), [source])
                self.assertEqual(main([str(source), "--recipe", "mpe-to-at"]), 0)
                output = root / "Example_AT"
                generated = output.read_bytes()
                self.assertEqual(main([str(source), "--recipe", "mpe-to-at"]), 1)
                self.assertEqual(main([str(output), "--recipe", "mpe-to-at"]), 0)
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(output.read_bytes(), generated)
            self.assertEqual(len(list(root.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
