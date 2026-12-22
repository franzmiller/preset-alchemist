# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from preset_alchemist.core.boost import sized
from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.factory_bank import build_bank, header, main, user_copy
from preset_alchemist.products.pigments.package import convert_package
from preset_alchemist.products.pigments.preset import PREFIX, Preset
from test_converter import AT_RULE, fixture
from test_packages import assets


def factory_fixture(name=b"Example", styles=()):
    raw = fixture([(b"Modulations_Cutoff_Macro 1_Amount", b"0.7")], name=name)
    old = PREFIX + sized(name) + b" 4 User 0 "
    new = PREFIX + sized(name) + b" 7 Factory 22 6 Author 3 Pad 0 0 "
    new += str(len(styles)).encode() + b" 0 "
    new += b"".join(sized(style) + b" " for style in styles)
    new += b"1 0 12 Some comment "
    return new + raw[len(old):]


class FactoryBankTests(unittest.TestCase):
    def test_user_copy_with_legacy_styles_and_unicode_bank(self):
        for styles in ((), (b"Simple",), (b"Analog", b"Bizarre")):
            with self.subTest(styles=styles):
                raw = factory_fixture(styles=styles)
                source = Preset.parse(raw)
                self.assertEqual(header(source).factory, b"1")
                member, result = user_copy(raw, "Copies été")
                self.assertEqual(member, "Pigments/User/Copies été/Example")
                parsed = Preset.parse(result)
                self.assertEqual(header(parsed).factory, b"0")
                self.assertEqual(header(parsed).bank, "Copies été".encode())
                self.assertEqual([(f.key, f.value) for f in source.fields], [(f.key, f.value) for f in parsed.fields])
                self.assertEqual(raw[source.binary_start:source.archive_end], result[parsed.binary_start:parsed.archive_end])
                self.assertEqual(parsed.asset_count, 0)

    def test_existing_embedded_assets_preserved(self):
        raw = factory_fixture()[:-1] + assets([(b"Factory/Sound.wav", b"RIFF sound")])
        source = Preset.parse(raw)
        _, result = user_copy(raw, "Copies")
        output = Preset.parse(result)
        self.assertEqual(output.asset_count, 1)
        self.assertEqual(raw[source.archive_end:], result[output.archive_end:])

    def test_invalid_names_and_unknown_headers_rejected(self):
        for bank in ("../bad", "a/b", "a\\b", "", "bad:", "bad."):
            with self.subTest(bank=bank), self.assertRaises(PresetError):
                user_copy(factory_fixture(), bank)
        with self.assertRaises(PresetError):
            user_copy(fixture(), "Copies")

    def test_bank_can_feed_converter_and_duplicates_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            a = Path(directory) / "First"
            b = Path(directory) / "Second"
            a.write_bytes(factory_fixture(name=b"First"))
            b.write_bytes(factory_fixture(name=b"Second"))
            data, members = build_bank([a, b], "Factory Copies")
            self.assertEqual(len(members), 2)
            converted = convert_package(data, operation=AT_RULE)
            self.assertEqual(len(converted.converted), 2)
            with zipfile.ZipFile(io.BytesIO(converted.data)) as archive:
                for info in archive.infolist():
                    preset = Preset.parse(archive.read(info))
                    self.assertTrue(preset.name.endswith(b"_AT"))
                    self.assertEqual(header(preset).factory, b"0")
                    self.assertEqual(header(preset).bank, b"Factory Copies")
            with self.assertRaisesRegex(PresetError, "Duplicate"):
                build_bank([a, a], "Factory Copies")

    def test_cli_dry_run_and_original_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "Example"
            original = factory_fixture()
            source.write_bytes(original)
            target = root / "Copies.pgtx"
            args = [str(source), "--bank-name", "Copies", "--output-file", str(target)]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([*args, "--dry-run"]), 0)
                self.assertFalse(target.exists())
                self.assertEqual(main(args), 0)
                saved = target.read_bytes()
                self.assertEqual(main(args), 1)
            self.assertEqual(target.read_bytes(), saved)
            self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
