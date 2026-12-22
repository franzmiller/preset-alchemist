# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import io
import os
from pathlib import Path
import unittest
import zipfile

from preset_alchemist.errors import RouteConflict
from preset_alchemist.products.pigments.factory_bank import header, user_copy
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import Preset
from test_converter import AT_RULE


BANK = os.environ.get("PIGMENTS_TEST_BANK")
COLLECTION = os.environ.get("PIGMENTS_TEST_PRESETS")


@unittest.skipUnless(BANK, "Set PIGMENTS_TEST_BANK to the native four-preset test bank")
class NativeBankTests(unittest.TestCase):
    def test_native_bank_conversion_and_resources(self):
        data = Path(BANK).read_bytes()
        with self.assertRaisesRegex(RouteConflict, "Beach Pad"):
            convert_package(data, operation=AT_RULE)
        result = convert_package(data, skip_conflicts=True, operation=AT_RULE)
        self.assertEqual(len(result.converted), 3)
        self.assertEqual(len(result.skipped), 1)
        with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(io.BytesIO(result.data)) as output:
            self.assertIsNone(output.testzip())
            for info in output.infolist():
                original = Preset.parse(source.read(info.filename[:-3]))
                parsed = Preset.parse(output.read(info))
                expected = {
                    (f.key.replace(b"_Macro 1_", b"_AT_") if f.key.startswith(b"Modulations_") else f.key): f.value
                    for f in original.fields
                }
                self.assertEqual({f.key: f.value for f in parsed.fields}, expected)
                self.assertEqual(original.data[original.binary_start:], parsed.data[parsed.binary_start:])

    @unittest.skipUnless(COLLECTION, "Set PIGMENTS_TEST_PRESETS for Save As metadata comparison")
    def test_user_copy_metadata_matches_native_save_as(self):
        with zipfile.ZipFile(BANK) as source:
            for info in source.infolist():
                native = Preset.parse(source.read(info))
                bank = header(native).bank.decode()
                raw_path = Path(COLLECTION) / native.name.decode()
                member, cloned = user_copy(raw_path.read_bytes(), bank)
                parsed = Preset.parse(cloned)
                self.assertEqual(member, info.filename)
                self.assertEqual(parsed.name, native.name)
                self.assertEqual(header(parsed).bank, header(native).bank)
                self.assertEqual(header(parsed).factory, header(native).factory)


if __name__ == "__main__":
    unittest.main()
