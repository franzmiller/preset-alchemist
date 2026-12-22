# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from preset_alchemist.cli import main
from preset_alchemist.core.boost import sized
from preset_alchemist.errors import PresetError, RouteConflict
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import ASSET_PREFIX, Preset
from test_converter import AT_RULE, fixture


def assets(items):
    if not items:
        return b"\n" + ASSET_PREFIX + b"0 1\n"
    return (
        b"\n" + ASSET_PREFIX + str(len(items)).encode() + b" 1 0 1 "
        + b" ".join(sized(name) + b" " + sized(payload) for name, payload in items)
        + b"\n"
    )


def package(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.comment = b"package comment"
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


def modded(name=b"Example", extra=()):
    return fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.7"), *extra], name=name)


class PackageTests(unittest.TestCase):
    def test_single_preset_assets_and_zip_metadata(self):
        audio = b"RIFF\x00\xff\n 22 serialization::archive fake audio bytes"
        tail = assets([(b"Samples/A.wav", audio), (b"Samples/A.wav", audio)])
        raw = modded()[:-1] + tail
        result = convert_package(package([("Pigments/User/User/Example", raw)]), operation=AT_RULE)
        self.assertEqual(len(result.converted), 1)
        with zipfile.ZipFile(io.BytesIO(result.data)) as output:
            self.assertIsNone(output.testzip())
            self.assertEqual(output.comment, b"package comment")
            self.assertEqual(output.namelist(), ["Pigments/User/User/Example_AT"])
            self.assertEqual(output.infolist()[0].compress_type, zipfile.ZIP_STORED)  # input was DEFLATED; Pigments needs STORED
            parsed = Preset.parse(output.read(output.infolist()[0]))
            self.assertEqual(parsed.name, b"Example_AT")
            self.assertEqual(parsed.asset_count, 2)
            self.assertEqual(parsed.data[parsed.archive_end:], tail)
            self.assertIn(b"Modulations_Cutoff_AT_Amount", {f.key for f in parsed.fields})
        self.assertIsNone(convert_package(result.data, operation=AT_RULE).data)

    def test_bank_keeps_converted_presets_and_resources_only(self):
        members = [
            ("Pigments/User/My Bank/One", modded(b"One")),
            ("Pigments/User/My Bank/Two", modded(b"Two", [
                (b"Modulations_Pan_Macro 1_Amount", b"0.3"),
                (b"Modulations_Cutoff_Macro 1_SideChain", b"0.2"),
                (b"Modulations_Pitch_AT_Amount", b"0.1"),
            ])),
            ("Pigments/User/My Bank/NoRoutes", fixture(name=b"NoRoutes")),
            ("Pigments/User/My Bank/Done_AT", modded(b"Done_AT")),
            ("Samples/example.wav", b"RIFF resource"),
            ("My Bank.png", assets([(b"My Bank.png", b"\x89PNG\r\nimage")])[1:]),
        ]
        result = convert_package(package(members), operation=AT_RULE)
        self.assertEqual(len(result.converted), 3)  # a name already ending in _AT is not skipped
        self.assertEqual(len(result.skipped), 1)    # only NoRoutes
        with zipfile.ZipFile(io.BytesIO(result.data)) as output:
            self.assertEqual(output.namelist(), [
                "Pigments/User/My Bank/One_AT", "Pigments/User/My Bank/Two_AT",
                "Pigments/User/My Bank/Done_AT2", "Samples/example.wav", "My Bank.png"
            ])
            self.assertEqual(output.read("Samples/example.wav"), b"RIFF resource")
            self.assertEqual(output.read("My Bank.png"), members[-1][1])
            fields = {f.key: f.value for f in Preset.parse(output.read("Pigments/User/My Bank/Two_AT")).fields}
            self.assertEqual(fields[b"Modulations_Pitch_AT_Amount"], b"0.1")
            self.assertEqual(fields[b"Modulations_Cutoff_AT_SideChain"], b"0.2")

    def test_other_engines_presets_are_left_out_not_edited(self):
        # An Analog Lab V bank (.labx) holds Pigments presets next to its own presets.
        other = b"22 serialization::archive 10 0 7 0 7 8 Analog X 4 Test 0 0 0 0 0"
        members = [
            ("Analog Lab/User/Test/Native", other),
            ("Pigments/User/Test/One", modded(b"One")),
            ("Factory.png", assets([(b"Factory.png", b"\x89PNG")])[1:]),
        ]
        result = convert_package(package(members), operation=AT_RULE)
        self.assertEqual([name for name, _ in result.converted], ["Pigments/User/Test/One_AT"])
        self.assertEqual(result.skipped, [("Analog Lab/User/Test/Native", "not a Pigments preset (Analog Lab); only Pigments presets are edited")])
        with zipfile.ZipFile(io.BytesIO(result.data)) as output:
            self.assertEqual(output.namelist(), ["Pigments/User/Test/One_AT", "Factory.png"])
        # Only another engine's presets: nothing to edit.
        with self.assertRaisesRegex(PresetError, "No Pigments presets"):
            convert_package(package(members[:1]), operation=AT_RULE)
        # An unrecognized layout is still refused.
        with self.assertRaises(PresetError):
            convert_package(package([("Pigments/User/One", other), ("Pigments/User/T/One", modded())]), operation=AT_RULE)

    def test_conflicts_abort_bank_or_explicitly_omit_preset(self):
        bank = package([
            ("Pigments/User/Bank/Good", modded(b"Good")),
            ("Pigments/User/Bank/Conflict", modded(b"Conflict", [(b"Modulations_Cutoff_AT_Amount", b"0.8")])),
        ])
        with self.assertRaises(RouteConflict):
            convert_package(bank, operation=AT_RULE)
        result = convert_package(bank, skip_conflicts=True, operation=AT_RULE)
        self.assertEqual(len(result.converted), 1)
        self.assertEqual(len(result.skipped), 1)
        with zipfile.ZipFile(io.BytesIO(result.data)) as output:
            self.assertEqual(output.namelist(), ["Pigments/User/Bank/Good_AT"])

    def test_bad_archive_bad_member_or_unknown_layout_rejected(self):
        cases = [
            b"not a zip", package([]),
            package([("Pigments/User/Bank/Broken", b"broken preset")]),
            package([("../../unsafe", modded())]),
            package([("unknown/path", modded())]),
            package([("Pigments/User/Bank/One", modded()), ("Pigments/User/Bank/one", modded())]),
        ]
        for data in cases:
            with self.subTest(data=data[:30]), self.assertRaises(PresetError):
                convert_package(data, operation=AT_RULE)

    def test_asset_validation_and_empty_assets(self):
        raw = modded()[:-1]
        self.assertEqual(Preset.parse(raw + assets([])).asset_count, 0)
        valid = raw + assets([(b"A.wav", b"abcd")])
        for data in (valid[:-4], valid + b"extra", valid.replace(b"4 abcd", b"9999 abcd")):
            with self.subTest(data=data[-30:]), self.assertRaises(PresetError):
                Preset.parse(data)

    def test_cli_pgtx_and_conflict_output_is_atomic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "Bank.pgtx"
            path.write_bytes(package([
                ("Pigments/User/Bank/Good", modded(b"Good")),
                ("Pigments/User/Bank/Bad", modded(b"Bad", [(b"Modulations_Cutoff_AT_Amount", b"1")])),
            ]))
            original = path.read_bytes()
            target = root / "Bank_AT.pgtx"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path), "--recipe", "mpe-to-at"]), 1)
                self.assertFalse(target.exists())
                self.assertEqual(main([str(path), "--recipe", "mpe-to-at", "--skip-conflicts", "--dry-run"]), 0)
                self.assertFalse(target.exists())
                self.assertEqual(main([str(path), "--recipe", "mpe-to-at", "--skip-conflicts"]), 0)
                result = target.read_bytes()
                self.assertEqual(main([str(path), "--recipe", "mpe-to-at", "--skip-conflicts"]), 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(target.read_bytes(), result)
            self.assertEqual(len(list(root.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
