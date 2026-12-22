# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Knob (parameter) names: list them from your own presets, load them as an allow-list."""

from __future__ import annotations

from pathlib import Path

from ...errors import PresetError
from .package import iter_presets
from .rules import ANY_ROUTE, TARGET_NAME

MAX_FILE_BYTES = 1 << 20
MAX_ENTRIES = 20_000


def list_targets(data: bytes) -> set[str]:
    """Every knob (parameter) that has at least one route in a preset or PGTX package."""
    found = set()
    for _, preset in iter_presets(data):
        for field in preset.fields:
            match = ANY_ROUTE.fullmatch(field.key)
            if match:
                found.add(match[1].decode("utf-8", "replace"))
    return found


def load_targets(path: Path) -> frozenset[str]:
    """Read an allow-list: one knob name per line, blank lines and # comments ignored."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise PresetError("Targets file is too large")
    names = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not TARGET_NAME.fullmatch(line):
            raise PresetError(f"{path.name} line {number}: invalid knob (parameter) name {line!r}")
        names.add(line)
        if len(names) > MAX_ENTRIES:
            raise PresetError("Targets file has too many entries")
    if not names:
        raise PresetError(f"{path.name} contains no knob names")
    return frozenset(names)
