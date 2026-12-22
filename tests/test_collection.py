# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Optional integration test using a user's local preset folder (not bundled)."""

import os
import io
from pathlib import Path
import unittest
import zipfile

from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.factory_bank import build_bank, header
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import Preset
from test_converter import AT_RULE


COLLECTION = os.environ.get("PIGMENTS_TEST_PRESETS")


@unittest.skipUnless(COLLECTION, "Set PIGMENTS_TEST_PRESETS to test a local collection")
class CollectionTests(unittest.TestCase):
    def test_factory_collection_can_be_copied_and_then_converted(self):
        paths = sorted(path for path in Path(COLLECTION).iterdir() if path.is_file())
        data, members = build_bank(paths, "Automated Factory Copies")
        self.assertEqual(len(members), len(paths))
        originals = {Preset.parse(path.read_bytes()).name: path.read_bytes() for path in paths}
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                output = Preset.parse(archive.read(info))
                original = Preset.parse(originals[output.name])
                self.assertEqual(header(output).factory, b"0")
                self.assertEqual(header(output).bank, b"Automated Factory Copies")
                self.assertEqual([(f.key, f.value) for f in output.fields], [(f.key, f.value) for f in original.fields])
                self.assertEqual(
                    output.data[output.binary_start:output.archive_end],
                    original.data[original.binary_start:original.archive_end],
                )
        result = convert_package(data, skip_conflicts=True, operation=AT_RULE)
        self.assertEqual(len(result.converted) + len(result.skipped), len(paths))
        print(f"\nFactory automation: {len(members)} user copies; {len(result.converted)} AT conversions; {len(result.skipped)} omitted.")

    def test_collection_conversion_preserves_all_other_fields(self):
        paths = sorted(path for path in Path(COLLECTION).iterdir() if path.is_file())
        self.assertTrue(paths, "No presets found")
        converted = skipped = rejected = multi_route = mixed = sidechains = 0
        for path in paths:
            with self.subTest(preset=path.name):
                data = path.read_bytes()
                source = Preset.parse(data)
                fields = {field.key: field.value for field in source.fields}
                moving = {
                    key: key.replace(b"_Macro 1_", b"_AT_")
                    for key in fields
                    if key.startswith(b"Modulations_") and b"_Macro 1_" in key
                }
                collisions = set(moving.values()) & set(fields)
                if collisions:
                    with self.assertRaisesRegex(PresetError, "conflicts"):
                        source.convert(AT_RULE)
                    rejected += 1
                    continue
                result, routes = source.convert(AT_RULE)
                if not moving or source.name.endswith(b"_AT"):
                    self.assertIsNone(result)
                    skipped += 1
                    continue
                self.assertIsNotNone(result)
                output = Preset.parse(result)
                expected = {moving.get(key, key): value for key, value in fields.items()}
                actual = {field.key: field.value for field in output.fields}
                self.assertEqual(actual, expected)
                self.assertEqual(len(output.fields), len(source.fields))
                self.assertEqual(output.name, source.name + b"_AT")
                # Metadata between the name and first numeric entry stays exact.
                self.assertEqual(
                    result[output.name_end:output.fields[0].start],
                    data[source.name_end:source.fields[0].start],
                )
                self.assertEqual(result[output.binary_start:], data[source.binary_start:])
                self.assertIsNone(output.convert(AT_RULE)[0], "A converted preset must not convert twice")
                expected_routes = sum(key.endswith(b"_Amount") for key in moving)
                self.assertEqual(len(routes), expected_routes)
                converted += 1
                multi_route += expected_routes > 1
                mixed += any(key.endswith(b"_AT_Amount") for key in fields)
                sidechains += any(b"_SideChain" in key for key in moving)
        print(
            f"\nCollection: {len(paths)} parsed, {converted} conversions validated, "
            f"{skipped} skipped, {rejected} conflicts rejected; "
            f"{multi_route} multi-route, {mixed} with existing AT, "
            f"{sidechains} with transferred sidechain fields."
        )


if __name__ == "__main__":
    unittest.main()
