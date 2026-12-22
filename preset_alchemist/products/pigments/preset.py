# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parsing and conversion of a single raw Pigments 7 preset."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re

from ...core.boost import Reader, sized
from ...errors import PresetError, RouteConflict
from .rules import DEFAULT_RULE, Retarget, Rule, ROUTE_FIELDS, format_value, scale_amount, tagged_name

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

    @classmethod
    def parse(cls, data: bytes) -> Preset:
        if not data.startswith(PREFIX):
            raise PresetError("Unsupported format: expected a raw Pigments 7 preset")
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
        return cls(data, name, name_end, fields, binary_start, reader.pos, asset_count)

    def convert(self, rule: "Rule | Retarget | Recipe" = DEFAULT_RULE,
                destinations: "frozenset[str] | None" = None) -> tuple[bytes | None, list[str]]:
        """Apply one rule, or every step of a recipe, and tag the preset name once.

        `destinations` is the allow-list of destination names that retarget steps may write.
        """
        if not hasattr(rule, "steps"):
            return self._run(rule, rule.name_suffix.encode(), destinations)
        current, reported = self, []
        for step in rule.steps:
            result, info = current._run(step, None, destinations)
            if result is not None:
                current = Preset.parse(result)
                reported += [d for d in info if d not in reported]
        if current is self:
            return None, ["no matching routes"]
        name = tagged_name(self.name, rule.name_suffix.encode())
        result = current.data[:len(PREFIX)] + sized(name) + current.data[current.name_end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        return result, reported

    def _run(self, step, suffix: bytes | None, allowed) -> tuple[bytes | None, list[str]]:
        if isinstance(step, Retarget):
            return self._retarget(step, suffix, allowed)
        return self._apply(step, suffix)

    def _retarget(self, step: Retarget, suffix: bytes | None, allowed) -> tuple[bytes | None, list[str]]:
        if allowed is None:
            raise PresetError("Retargeting needs an allow-list of destination names (see --destinations)")
        if step.new not in allowed:
            raise PresetError(f"Destination {step.new!r} is not in the allow-list")
        old_prefix = b"Modulations_" + step.old.encode() + b"_"
        new_prefix = b"Modulations_" + step.new.encode() + b"_"
        keys = {field.key for field in self.fields}
        edits, moved = [], []
        for field in self.fields:
            if not field.key.startswith(old_prefix):
                continue
            rest = field.key[len(old_prefix):]
            match = re.fullmatch(rb"([^_]+)_" + ROUTE_FIELDS, rest)
            if match is None:
                raise PresetError(f"Unsupported route property for destination {step.old}")
            source = match[1].decode("utf-8", "replace")
            if step.source is not None and source != step.source:
                continue
            if new_prefix + rest in keys:
                raise RouteConflict(f"{source} already routes to {step.new}")
            edits.append((field.start, field.key_end, sized(new_prefix + rest)))
            if source not in moved:
                moved.append(source)
        if not edits:
            return None, [f"no routes to {step.old}"]
        if suffix is not None:
            edits.append((len(PREFIX), self.name_end, sized(tagged_name(self.name, suffix))))
        result = self.data
        for start, end, replacement in sorted(edits, reverse=True):
            result = result[:start] + replacement + result[end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        return result, [f"{step.old} -> {step.new}"]

    def _apply(self, rule: Rule, suffix: bytes | None) -> tuple[bytes | None, list[str]]:
        """One rule. `suffix` tags the name; None leaves it for the caller (recipes)."""
        in_place = rule.source == rule.target
        route, existing = rule.route(rule.source), rule.route(rule.target)
        src_tag = b"_" + rule.source.encode() + b"_"
        keys = {field.key for field in self.fields}
        at_destinations = set() if in_place else {
            m[1] for key in keys if (m := existing.fullmatch(key))
        }
        edits = []
        destinations = []
        for field in self.fields:
            match = route.fullmatch(field.key)
            if match is None:
                # Fail closed on newly encountered route properties for this source.
                if field.key.startswith(b"Modulations_") and src_tag in field.key:
                    raise PresetError(f"Unsupported {rule.source} route property")
                continue
            target = match[1] + b"_" + rule.target.encode() + b"_" + match[2]
            if match[1] in at_destinations:
                raise RouteConflict(
                    f"Existing {rule.target} assignment conflicts with "
                    + field.key.decode("utf-8", errors="replace")
                )
            # Pigments omits properties at their default, so a route at depth 0.0
            # has no Amount key. Don't require one; just report each destination once.
            destination_name = match[1][len(b"Modulations_"):].decode("utf-8", errors="replace")
            if destination_name not in destinations:
                destinations.append(destination_name)
            if not in_place:
                edits.append((field.start, field.key_end, sized(target)))
            if rule.scale is not None and match[2] == b"Amount":
                scaled = format_value(scale_amount(float(field.value), rule.scale))
                if scaled != field.value:
                    edits.append((field.key_end + 1, field.end, scaled))
        if not destinations:
            return None, [f"no {rule.source} routes"]
        if not edits:
            return None, [f"{rule.source} routes unchanged by this rule"]
        if suffix is not None:
            edits.append((len(PREFIX), self.name_end, sized(tagged_name(self.name, suffix))))
        result = self.data
        for start, end, replacement in sorted(edits, reverse=True):
            result = result[:start] + replacement + result[end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        return result, destinations
