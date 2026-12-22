# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The knob (parameter) allow-list: listing names from presets and loading the file."""
from pathlib import Path
import tempfile
import unittest

from preset_alchemist.errors import PresetError
from preset_alchemist.products.pigments.targets import list_targets, load_targets
from test_converter import fixture
from test_packages import package


class TargetsTests(unittest.TestCase):
    def sample(self):
        return fixture([
            (b"Modulations_F1 Cutoff_LFO 1_Amount", b"0.75"),
            (b"Modulations_F1 Cutoff_MW_SideChain", b"0.5"),
            (b"Modulations_F1 Resonance_AT_Amount", b"0.6"),
        ])

    def test_list_from_a_raw_preset_and_from_a_package(self):
        self.assertEqual(list_targets(self.sample()), {"F1 Cutoff", "F1 Resonance"})
        self.assertEqual(list_targets(package([("Pigments/User/B/One", self.sample())])), {"F1 Cutoff", "F1 Resonance"})
        self.assertEqual(list_targets(fixture()), set())

    def test_load_ignores_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.txt"
            path.write_text("# my list\nF1 Cutoff\n\n  F2 Cutoff  \nDry/Wet\n")
            self.assertEqual(load_targets(path), frozenset({"F1 Cutoff", "F2 Cutoff", "Dry/Wet"}))

    def test_bad_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets.txt"
            for label, text in {"empty": "", "only comments": "# nothing\n", "underscore": "good\nbad_name\n",
                                "too long": "x" * 100 + "\n", "control chars": "bad\x00name\n",
                                "leading space only chars": "!!!\n"}.items():
                path.write_text(text)
                with self.subTest(label), self.assertRaises(PresetError):
                    load_targets(path)
            path.write_text("a\n" * 600_000)
            with self.assertRaisesRegex(PresetError, "too large"):
                load_targets(path)


if __name__ == "__main__":
    unittest.main()
