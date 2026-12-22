# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Route rules for Pigments: which modulation source moves to which."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import struct

from ...errors import PresetError

# Modulation sources seen in Pigments 7 presets. Names never contain "_".
ROUTE_FIELDS = rb"(Amount|SideChain|SideChainAmount|Activated)"
KNOWN_SOURCE = re.compile(
    r"AT|MW|Velo|KBD|EXP|S&H|Turing|Binary|Env VCA|(?:Macro|LFO|Env|Func|Comb) \d+|(?:AudioSrc|ControlSrc|Src)\d+"
)


@dataclass(frozen=True)
class Rule:
    """Move routes from one modulation source to another, optionally scaling depth.

    If source == target the routes stay where they are and only `scale` applies.
    """
    source: str = "Macro 1"
    target: str = "AT"
    suffix: str | None = None  # appended to preset/file names; see name_suffix
    scale: float | None = None  # multiplies each route's -1..1 depth (Amount only)

    def __post_init__(self):
        for name in (self.source, self.target):
            if not KNOWN_SOURCE.fullmatch(name):
                raise PresetError(f"Unknown modulation source: {name!r}")
        if self.scale is not None and not (math.isfinite(self.scale) and abs(self.scale) <= 1000):
            raise PresetError("Scale must be a finite number between -1000 and 1000")
        if self.source == self.target and self.scale is None:
            raise PresetError("Source and target must differ (or give a scale to edit routes in place)")
        if self.suffix is not None and not re.fullmatch(r"[A-Za-z0-9_ -]+", self.suffix):
            raise PresetError("Suffix may only contain letters, digits, space, '_' and '-'")

    @property
    def name_suffix(self) -> str:
        """Tag appended to output names. `_AT` is kept only for the classic Macro 1 -> AT move."""
        if self.suffix is not None:
            return self.suffix
        return "_AT" if (self.source, self.target, self.scale) == ("Macro 1", "AT", None) else "_PA"

    def route(self, source: str) -> re.Pattern:
        return re.compile(rb"^(Modulations_.+)_" + re.escape(source.encode()) + b"_" + ROUTE_FIELDS + b"$")

DEFAULT_RULE = Rule()

# Destination names (parameter names) seen in Pigments 7 routes: no underscores.
DESTINATION_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 /.+&()-]{0,63}")


def check_destination(name: str) -> str:
    if not DESTINATION_NAME.fullmatch(name):
        raise PresetError(f"Invalid destination name: {name!r}")
    return name


@dataclass(frozen=True)
class Retarget:
    """Point routes at a different destination parameter, keeping source and values.

    With `source` set, only that source's routes move; otherwise every route to `old`.
    """
    old: str
    new: str
    source: str | None = None
    suffix: str | None = None

    def __post_init__(self):
        check_destination(self.old)
        check_destination(self.new)
        if self.old == self.new:
            raise PresetError("Old and new destination must differ")
        if self.source is not None and not KNOWN_SOURCE.fullmatch(self.source):
            raise PresetError(f"Unknown modulation source: {self.source!r}")
        if self.suffix is not None and not re.fullmatch(r"[A-Za-z0-9_ -]+", self.suffix):
            raise PresetError("Suffix may only contain letters, digits, space, '_' and '-'")

    @property
    def name_suffix(self) -> str:
        return self.suffix if self.suffix is not None else "_PA"


def tagged_name(name: bytes, suffix: bytes) -> bytes:
    """Append `suffix`; if the name already ends with it (and an optional number), bump the number."""
    match = re.fullmatch(rb"(.*?)" + re.escape(suffix) + rb"(\d*)", name, re.DOTALL)
    if match:
        return match[1] + suffix + str(int(match[2] or 1) + 1).encode()
    return name + suffix


def scale_amount(stored: float, factor: float) -> float:
    """Scale a stored depth. Stored = (knob + 1) / 2 with knob in -1..1, so scale the knob."""
    knob = max(-1.0, min(1.0, (2 * stored - 1) * factor))
    return (knob + 1) / 2


def format_value(value: float) -> bytes:
    """Format like Pigments: a float32 printed with 8 significant digits."""
    rounded = struct.unpack("<f", struct.pack("<f", value))[0]
    return format(rounded, ".8g").encode("ascii")
ANY_ROUTE = re.compile(rb"^Modulations_(.+)_([^_]+)_" + ROUTE_FIELDS + b"$")
