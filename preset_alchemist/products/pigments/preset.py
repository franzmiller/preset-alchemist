# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parsing and route editing of a single raw Pigments 7 preset."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from ...core.boost import Reader, sized
from ...errors import PresetError, RouteConflict
from .rules import (
    DEFAULT_NEW_ROUTE_DEPTH, ROUTE_FIELD_NAMES, ROUTE_LIKE, Step, depth_to_stored, format_value,
    stored_to_depth, tagged_name,
)


def same_number(a: bytes, b: bytes) -> bool:
    """True if two stored values are the same number, whatever their text formatting."""
    return abs(float(a) - float(b)) < 1e-6

PREFIX = b"22 serialization::archive 10 0 7 0 7 "
PARAMETERS = re.compile(
    rb" 0 0 0 7 0 0 0 0 0 0 (\d{1,12}) 0 0 0 "
)

ASSET_PREFIX = b"22 serialization::archive 10 0 0 "


@dataclass(frozen=True)
class Field:
    key: bytes
    value: bytes
    start: int
    key_end: int
    end: int


def validate_assets(data: bytes, pos: int) -> int:
    """Validate the optional exported asset archive without decoding audio data."""
    if not data[pos:].strip():
        return 0
    if data[pos:pos + 1] != b"\n" or not data.startswith(ASSET_PREFIX, pos + 1):
        raise PresetError("Unexpected trailing archive data")
    reader = Reader(data, pos + 1 + len(ASSET_PREFIX))
    count = reader.number()
    if count > len(data) // 4:
        raise PresetError("Invalid embedded asset count")
    if count == 0:
        if data[reader.pos:].strip() != b"1":
            raise PresetError("Unrecognized empty asset archive")
        return 0
    # Collection item version, followed by first-pair serialization metadata.
    if [reader.token() for _ in range(3)] != [b"1", b"0", b"1"]:
        raise PresetError("Unrecognized embedded asset archive")
    for index in range(count):
        reader.string()  # Asset paths may repeat; preserve their order and bytes.
        size = reader.number()
        reader.pos += size
        if reader.pos > len(data):
            raise PresetError("Truncated embedded asset")
        if index < count - 1:
            if data[reader.pos:reader.pos + 1] != b" ":
                raise PresetError("Invalid embedded asset separator")
            reader.pos += 1
    if data[reader.pos:].strip():
        raise PresetError("Unexpected data after embedded assets")
    return count


@dataclass
class Preset:
    data: bytes
    name: bytes
    name_end: int
    fields: list[Field]
    binary_start: int
    archive_end: int
    asset_count: int
    count_start: int = 0   # where the parameter count is written, so routes can be added or removed
    count_end: int = 0

    @classmethod
    def parse(cls, data: bytes) -> Preset:
        if not data.startswith(PREFIX):
            raise PresetError("Unsupported format: this tool has only been tested on Arturia Pigments 7 presets")
        reader = Reader(data, len(PREFIX))
        name = reader.string()
        name_end = reader.pos - 1
        match = PARAMETERS.search(data)
        if match is None or match.start() < name_end:
            raise PresetError("Unrecognized parameter-table layout")
        reader.pos = match.end()
        fields = []
        keys = set()
        count = int(match[1])
        if count > len(data) // 4:
            raise PresetError("Invalid parameter count")
        for _ in range(count):
            start = reader.pos
            key = reader.string()
            key_end = reader.pos - 1
            value = reader.token()
            try:
                valid = math.isfinite(float(value))
            except ValueError:
                valid = False
            if not valid or key in keys:
                raise PresetError("Invalid or duplicate numeric parameter")
            keys.add(key)
            fields.append(Field(key, value, start, key_end, reader.pos - 1))
        binary_start = reader.pos
        blob_count = reader.number()
        if reader.token() != b"0" or blob_count > len(data) // 4:
            raise PresetError("Unrecognized binary-table layout")
        # Older archives serialize first-entry class metadata explicitly. Newer
        # archives reuse registered metadata and omit these two zero tokens.
        if data[reader.pos:reader.pos + 4] == b"0 0 ":
            reader.pos += 4
        blob_keys = set()
        for index in range(blob_count):
            key = reader.string()
            if key in blob_keys:
                raise PresetError("Duplicate binary parameter")
            blob_keys.add(key)
            length = reader.number()
            end = reader.pos + length
            if end > len(data):
                raise PresetError("Truncated binary parameter")
            reader.pos = end
            if index < blob_count - 1:
                if data[reader.pos:reader.pos + 1] != b" ":
                    raise PresetError("Invalid binary parameter separator")
                reader.pos += 1
        asset_count = validate_assets(data, reader.pos)
        return cls(data, name, name_end, fields, binary_start, reader.pos, asset_count, *match.span(1))

    def convert(self, operation: "Step | Recipe", allowed_targets: "frozenset[str] | None" = None
                ) -> tuple[bytes | None, list[str]]:
        """Apply one step, or every step of a recipe, and tag the preset name once.

        `allowed_targets` is the allow-list of knob names that add, copy and reroute steps
        may write. Returns (new preset bytes or None, labels of the routes affected).
        """
        if not hasattr(operation, "steps"):
            return self._apply(operation, operation.name_suffix.encode(), allowed_targets)
        current, reported = self, []
        for step in operation.steps:
            result, info = current._apply(step, None, allowed_targets)
            if result is not None:
                current = Preset.parse(result)
                reported += [label for label in info if label not in reported]
        if current is self:
            return None, ["no matching routes"]
        name = tagged_name(self.name, operation.name_suffix.encode())
        result = current.data[:len(PREFIX)] + sized(name) + current.data[current.name_end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        return result, reported

    def _routes(self) -> dict[tuple[bytes, bytes], list[tuple[Field, str]]]:
        """Every route as {(knob, modulator): [(field, field name), ...]}, in file order."""
        routes: dict[tuple[bytes, bytes], list[tuple[Field, str]]] = {}
        for field in self.fields:
            match = ROUTE_LIKE.fullmatch(field.key)
            if match:
                routes.setdefault((match[1], match[2]), []).append((field, match[3].decode("ascii")))
        return routes

    def _apply(self, step: Step, suffix: bytes | None, allowed) -> tuple[bytes | None, list[str]]:
        """One step. `suffix` tags the name; None leaves that to the caller (recipes)."""
        for name in step.written_targets:
            if allowed is None:
                raise PresetError("Writing a knob (parameter) name needs an allow-list (--targets-file)")
            if name not in allowed:
                raise PresetError(f"Knob (parameter) {name!r} is not in the allow-list")
        routes = self._routes()
        selected = [key for key in routes if step.matches(key[0].decode("utf-8", "replace"), key[1].decode("utf-8", "replace"))]
        edits: list[tuple[int, int, bytes]] = []
        added: list[bytes] = []          # whole new fields, inserted after the last field
        count_change = 0
        labels: list[str] = []

        def label(knob: bytes, modulator: bytes) -> None:
            text = f"{modulator.decode('utf-8', 'replace')} -> {knob.decode('utf-8', 'replace')}"
            if text not in labels:
                labels.append(text)

        def new_field(knob: bytes, modulator: bytes, name: str, value: bytes) -> bytes:
            key = b"Modulations_" + knob + b"_" + modulator + b"_" + name.encode("ascii")
            return sized(key) + b" " + value + b" "

        def depth_value(fields: list[tuple[Field, str]]):
            """(old stored value or None, new stored text or None) for a route's depth."""
            old = next((f for f, n in fields if n == "Amount"), None)
            old_depth = stored_to_depth(float(old.value)) if old is not None else 0.0
            new_stored = depth_to_stored(step.depth.apply(old_depth))
            return old, format_value(new_stored), new_stored

        for key in selected:
            for field, name in routes[key]:
                if name not in ROUTE_FIELD_NAMES:
                    raise PresetError("Unsupported route property")

        if step.kind == "add":
            key = (step.target.encode(), step.modulator.encode())
            if key in routes:
                raise RouteConflict(f"{step.modulator} already routes to {step.target}")
            wanted = DEFAULT_NEW_ROUTE_DEPTH if step.depth is None else step.depth.set_depth
            added.append(new_field(key[0], key[1], "Amount", format_value(depth_to_stored(wanted))))
            count_change += 1
            label(*key)
        elif step.kind == "remove":
            for key in selected:
                for field, _ in routes[key]:
                    edits.append((field.start, field.end + 1, b""))
                    count_change -= 1
                label(*key)
        elif step.kind == "depth":
            for key in selected:
                old, value, new_stored = depth_value(routes[key])
                if old is not None:
                    if not same_number(value, old.value):
                        edits.append((old.key_end + 1, old.end, value))
                        label(*key)
                elif abs(new_stored - 0.5) > 1e-9:       # a route at depth 0.0 has no Amount key
                    added.append(new_field(key[0], key[1], "Amount", value))
                    count_change += 1
                    label(*key)
        else:  # copy, reroute
            claimed = set()
            for key in selected:
                knob = step.to_target.encode() if step.to_target is not None else key[0]
                modulator = step.to_modulator.encode() if step.to_modulator is not None else key[1]
                new_key = (knob, modulator)
                if new_key == key:
                    continue
                if new_key in routes or new_key in claimed:
                    raise RouteConflict(f"{modulator.decode('utf-8', 'replace')} already routes to {knob.decode('utf-8', 'replace')}")
                claimed.add(new_key)
                amount = None
                if step.depth is not None:
                    amount = depth_value(routes[key])
                for field, name in routes[key]:
                    value = field.value
                    if name == "Amount" and amount is not None and not same_number(amount[1], field.value):
                        value = amount[1]
                    if step.kind == "reroute":
                        edits.append((field.start, field.key_end, sized(b"Modulations_" + knob + b"_" + modulator + b"_" + name.encode("ascii"))))
                        if value != field.value:
                            edits.append((field.key_end + 1, field.end, value))
                    else:
                        added.append(new_field(knob, modulator, name, value))
                        count_change += 1
                if amount is not None and amount[0] is None and abs(amount[2] - 0.5) > 1e-9:
                    added.append(new_field(knob, modulator, "Amount", amount[1]))   # depth set on a zero-depth route
                    count_change += 1
                label(knob, modulator)
        if not labels:
            return None, ["no matching routes" if not selected and step.kind != "add" else "nothing to change"]
        if suffix is not None:
            edits.append((len(PREFIX), self.name_end, sized(tagged_name(self.name, suffix))))
        if count_change:
            edits.append((self.count_start, self.count_end, str(len(self.fields) + count_change).encode("ascii")))
        if added:
            edits.append((self.binary_start, self.binary_start, b"".join(added)))
        result = self.data
        for start, end, replacement in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            result = result[:start] + replacement + result[end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        if len(check.fields) != len(self.fields) + count_change:
            raise PresetError("Parameter table size check failed")
        return result, labels
