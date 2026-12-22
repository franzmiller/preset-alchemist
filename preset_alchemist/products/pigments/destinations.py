# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Destination names: list them from your own presets, load them as an allow-list."""

from __future__ import annotations

from pathlib import Path

from ...errors import PresetError
from .package import iter_presets
from .rules import ANY_ROUTE, DESTINATION_NAME

MAX_FILE_BYTES = 1 << 20
MAX_ENTRIES = 20_000


def list_destinations(data: bytes) -> set[str]:
    """Every destination that has at least one route in a preset or PGTX package."""
    found = set()
    for _, preset in iter_presets(data):
        for field in preset.fields:
            match = ANY_ROUTE.fullmatch(field.key)
            if match:
                found.add(match[1].decode("utf-8", "replace"))
    return found


def load_destinations(path: Path) -> frozenset[str]:
    """Read an allow-list: one destination per line, blank lines and # comments ignored."""
    if path.stat().st_size > MAX_FILE_BYTES:
        raise PresetError("Destination list is too large")
    names = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not DESTINATION_NAME.fullmatch(line):
            raise PresetError(f"{path.name} line {number}: invalid destination name {line!r}")
        names.add(line)
        if len(names) > MAX_ENTRIES:
            raise PresetError("Destination list has too many entries")
    if not names:
        raise PresetError(f"{path.name} contains no destination names")
    return frozenset(names)
