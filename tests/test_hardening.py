# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hostile-input behavior: every failure must be a PresetError, never a crash."""
import bz2
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib

from preset_alchemist import cli
from preset_alchemist.cli import main
from preset_alchemist.core import package as core_package
from preset_alchemist.core.boost import sized
from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import PREFIX, Preset
from test_converter import AT_RULE, fixture
from test_packages import modded, package


class LimitTests(unittest.TestCase):
    def test_too_many_entries(self):
        data = package([(f"Pigments/User/B/P{i}", modded(f"P{i}".encode())) for i in range(3)])
        with mock.patch.object(core_package, "MAX_MEMBERS", 2), self.assertRaisesRegex(PresetError, "too many"):
            convert_package(data, operation=AT_RULE)

    def test_entry_too_large_checked_before_reading(self):
        data = package([("Pigments/User/B/P", modded())])
        with mock.patch.object(core_package, "MAX_MEMBER_BYTES", 10), \
                mock.patch.object(zipfile.ZipFile, "read", side_effect=AssertionError("read before limit check")):
            with self.assertRaisesRegex(PresetError, "too large"):
                convert_package(data, operation=AT_RULE)

    def test_total_size_limit(self):
        data = package([("Pigments/User/B/P", modded())])
        with mock.patch.object(core_package, "MAX_TOTAL_BYTES", 10), self.assertRaisesRegex(PresetError, "exceeds"):
            convert_package(data, operation=AT_RULE)

    def test_compression_bomb_rejected_without_decompressing(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_BZIP2) as archive:
            archive.writestr("Pigments/User/B/Bomb", b"\0" * (30 << 20))
        with mock.patch.object(zipfile.ZipFile, "read", side_effect=AssertionError("decompressed")):
            with self.assertRaisesRegex(PresetError, "compression ratio"):
                convert_package(buffer.getvalue(), operation=AT_RULE)

    def test_oversized_input_file_rejected_by_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Big"
            path.write_bytes(fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"1")]))
            err = io.StringIO()
            with mock.patch.object(cli, "MAX_INPUT_BYTES", 10), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                self.assertEqual(main([str(path), "--recipe", "mpe-to-at"]), 1)
            self.assertIn("too large", err.getvalue())


class MalformedInputTests(unittest.TestCase):
    def test_huge_numbers_are_preset_errors_not_valueerrors(self):
        for data in [
            PREFIX + b"9" * 5000 + b" x ",
            PREFIX + sized(b"N") + b" 0 0 0 7 0 0 0 0 0 0 " + b"9" * 5000 + b" 0 0 0 ",
        ]:
            with self.subTest(n=len(data)), self.assertRaises(PresetError):
                Preset.parse(data)

    def test_zlib_error_becomes_preset_error(self):
        data = package([("Pigments/User/B/P", modded())])
        with mock.patch.object(zipfile.ZipFile, "read", side_effect=zlib.error("bad stream")):
            with self.assertRaises(PresetError):
                convert_package(data, operation=AT_RULE)

    def test_one_bad_file_does_not_abort_a_folder_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a_bad").write_bytes(PREFIX + b"9" * 5000 + b" x ")
            (root / "b_good").write_bytes(fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.7")]))
            (root / "c_unrelated.txt").write_bytes(b"hello")
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([str(root), "--recipe", "mpe-to-at", "--path", str(root / "o")])
            self.assertEqual(code, 1)
            self.assertTrue((root / "o" / "b_good_AT").exists())
            self.assertIn("a_bad", err.getvalue())

    def test_output_members_get_fresh_zip_metadata(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            info = zipfile.ZipInfo("Pigments/User/B/P", date_time=(2026, 1, 2, 3, 4, 6))
            info.external_attr = (0o104755) << 16  # setuid executable bits
            info.extra = b"\x99\x99\x04\x00abcd"
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, modded())
        result = convert_package(buffer.getvalue(), operation=AT_RULE)
        with zipfile.ZipFile(io.BytesIO(result.data)) as output:
            member = output.infolist()[0]
            self.assertEqual(member.external_attr, 0o600 << 16)
            self.assertEqual(member.extra, b"")
            self.assertEqual(member.date_time, (2026, 1, 2, 3, 4, 6))
            self.assertEqual(member.compress_type, zipfile.ZIP_STORED)


if __name__ == "__main__":
    unittest.main()
