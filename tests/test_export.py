# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Optional checks against the user's actual Welcome_AT export (not bundled)."""

import copy
import io
import os
from pathlib import Path, PurePosixPath
import unittest
import zipfile

from preset_alchemist.core.boost import sized
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import PREFIX, Preset
from test_converter import AT_RULE


EXPORT = os.environ.get("PIGMENTS_TEST_EXPORT")


def make_import_check(data):
    """Derive a uniquely named conversion test from the native Welcome_AT export.

    The supplied example is already converted. Restore its known original Macro 1
    route in memory, then exercise the real package converter. After conversion,
    the preset must match the native export exactly except for its test name.
    """
    input_buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        infos = source.infolist()
        if len(infos) != 1:
            raise ValueError("This diagnostic requires the single Welcome_AT export")
        info = infos[0]
        original = source.read(info)
        preset = Preset.parse(original)
        if preset.name != b"Welcome_AT":
            raise ValueError("This diagnostic requires the Welcome_AT example")
        route = next(f for f in preset.fields if f.key == b"Modulations_WT1 FrameIndex_AT_Amount")
        source_name = b"Welcome_PGTX_Check"
        restored = original[:route.start] + sized(b"Modulations_WT1 FrameIndex_Macro 1_Amount") + original[route.key_end:]
        restored = restored[:len(PREFIX)] + sized(source_name) + restored[preset.name_end:]
        clone = copy.copy(info)
        clone.filename = str(PurePosixPath(info.filename).with_name(source_name.decode()))
        clone.orig_filename = clone.filename
        with zipfile.ZipFile(input_buffer, "w") as target:
            target.comment = source.comment
            target.writestr(clone, restored)
    result = convert_package(input_buffer.getvalue(), operation=AT_RULE)
    expected = original[:len(PREFIX)] + sized(source_name + b"_AT") + original[preset.name_end:]
    with zipfile.ZipFile(io.BytesIO(result.data)) as check:
        if check.testzip() is not None or len(check.infolist()) != 1:
            raise AssertionError("Invalid generated test package")
        payload = check.read(check.infolist()[0])
        if payload != expected:
            raise AssertionError("Converted export differs beyond its test name")
    return result


@unittest.skipUnless(EXPORT, "Set PIGMENTS_TEST_EXPORT to the native Welcome_AT PGTX export")
class ExportTests(unittest.TestCase):
    def test_native_export_assets_and_conversion_round_trip(self):
        data = Path(EXPORT).read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            original = Preset.parse(archive.read(archive.infolist()[0]))
        self.assertEqual(original.name, b"Welcome_AT")
        self.assertEqual(original.asset_count, 8)
        result = make_import_check(data)
        self.assertEqual(result.converted[0][1], ["WT1 FrameIndex"])
        with zipfile.ZipFile(io.BytesIO(result.data)) as archive:
            output = Preset.parse(archive.read(archive.infolist()[0]))
        self.assertEqual(original.data[original.binary_start:], output.data[output.binary_start:])
        self.assertEqual(output.asset_count, 8)


if __name__ == "__main__":
    unittest.main()
