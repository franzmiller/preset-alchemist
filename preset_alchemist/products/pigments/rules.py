# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What can be done to a Pigments route.

A *route* is one modulator driving one knob (parameter), for example "LFO 1" driving
"F1 Cutoff". Every route has a depth, shown in Pigments as a number from -1.0 to +1.0.
A `Step` is one edit; a recipe is a list of steps.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import struct

from ...errors import PresetError

ROUTE_FIELD_NAMES = ("Amount", "SideChain", "SideChainAmount", "Activated")
ROUTE_FIELDS = rb"(Amount|SideChain|SideChainAmount|Activated)"

# Modulators seen in Pigments 7 presets. Names never contain "_".
KNOWN_MODULATOR = re.compile(
    r"AT|MW|Velo|KBD|EXP|S&H|Turing|Binary|Env VCA|(?:Macro|LFO|Env|Func|Comb) \d+|(?:AudioSrc|ControlSrc|Src)\d+"
)
# The names Pigments 7 stores for its modulators, with what they are. The first column is
# what you type for --modulator. Descriptions of the Random sources are inferred from how
# the presets were saved in the Pigments UI; check them against your own copy.
MODULATORS = (
    ("AT", "Aftertouch"),
    ("MW", "Mod wheel"),
    ("Velo", "Velocity"),
    ("KBD", "Keyboard tracking"),
    ("EXP", "Expression"),
    ("Env VCA", "Amp envelope"),
    ("Env 2", "Envelope 2"),
    ("Env 3", "Envelope 3"),
    ("LFO 1", "LFO 1"),
    ("LFO 2", "LFO 2"),
    ("LFO 3", "LFO 3"),
    ("Func 1", "Function 1"),
    ("Func 2", "Function 2"),
    ("Func 3", "Function 3"),
    ("Turing", "Random 1"),
    ("S&H", "Random 2 (sample and hold)"),
    ("Binary", "Random 3"),
    ("Comb 1", "Combinate 1"),
    ("Comb 2", "Combinate 2"),
    ("Comb 3", "Combinate 3"),
    ("Macro 1", "Macro 1 (MPE slide when MPE is on)"),
    ("Macro 2", "Macro 2"),
    ("Macro 3", "Macro 3"),
    ("Macro 4", "Macro 4"),
)
# Knob (parameter) names seen in Pigments 7 routes: no underscores.
TARGET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 /.+&()-]{0,63}")
SUFFIX = re.compile(r"[A-Za-z0-9_ -]+")

# Any route key in a Pigments preset: Modulations_<knob>_<modulator>_<field>
ANY_ROUTE = re.compile(rb"^Modulations_(.+)_([^_]+)_" + ROUTE_FIELDS + b"$")
ROUTE_LIKE = re.compile(rb"^Modulations_(.+)_([^_]+)_([A-Za-z]+)$")

DEFAULT_NEW_ROUTE_DEPTH = 0.25   # what Pigments gives a route created in its UI


def check_modulator(name: str) -> str:
    if not KNOWN_MODULATOR.fullmatch(name):
        raise PresetError(f"Unknown modulator: {name!r}")
    return name


def check_target(name: str) -> str:
    if not TARGET_NAME.fullmatch(name):
        raise PresetError(f"Invalid knob (parameter) name: {name!r}")
    return name


def tagged_name(name: bytes, suffix: bytes) -> bytes:
    """Append `suffix`; if the name already ends with it (and an optional number), bump the number."""
    match = re.fullmatch(rb"(.*?)" + re.escape(suffix) + rb"(\d*)", name, re.DOTALL)
    if match:
        return match[1] + suffix + str(int(match[2] or 1) + 1).encode()
    return name + suffix


# Depth encoding, measured from controlled saves in Pigments: stored = (depth + 1) / 2.
def depth_to_stored(depth: float) -> float:
    return (max(-1.0, min(1.0, depth)) + 1) / 2


def stored_to_depth(stored: float) -> float:
    return 2 * stored - 1


def format_value(value: float) -> bytes:
    """Format like Pigments: a float32 printed with 8 significant digits."""
    rounded = struct.unpack("<f", struct.pack("<f", value))[0]
    return format(rounded, ".8g").encode("ascii")


def _finite(name: str, value: float | None, low: float, high: float) -> None:
    if value is not None and not (isinstance(value, (int, float)) and math.isfinite(value) and low <= value <= high):
        raise PresetError(f"{name} must be a number between {low:g} and {high:g}")


@dataclass(frozen=True)
class Depth:
    """How to change route depth (all values are the -1..1 numbers Pigments shows).

    `set_depth` replaces the depth. Otherwise `scale_depth` multiplies it, then
    `shift_depth` adds to it. `min_depth` and `max_depth` limit the result last.
    The result is always kept within -1..1.
    """
    set_depth: float | None = None
    scale_depth: float | None = None
    shift_depth: float | None = None
    min_depth: float | None = None
    max_depth: float | None = None

    def __post_init__(self):
        _finite("set depth", self.set_depth, -1, 1)
        _finite("scale depth", self.scale_depth, -1000, 1000)
        _finite("shift depth", self.shift_depth, -2, 2)
        _finite("min depth", self.min_depth, -1, 1)
        _finite("max depth", self.max_depth, -1, 1)
        if self.set_depth is not None and (self.scale_depth is not None or self.shift_depth is not None):
            raise PresetError("set depth cannot be combined with scale or shift depth")
        if self.min_depth is not None and self.max_depth is not None and self.min_depth > self.max_depth:
            raise PresetError("min depth cannot be larger than max depth")
        if all(v is None for v in (self.set_depth, self.scale_depth, self.shift_depth, self.min_depth, self.max_depth)):
            raise PresetError("A depth change needs at least one of: set, scale, shift, min, max")

    def apply(self, depth: float) -> float:
        if self.set_depth is not None:
            depth = self.set_depth
        else:
            if self.scale_depth is not None:
                depth *= self.scale_depth
            if self.shift_depth is not None:
                depth += self.shift_depth
        if self.min_depth is not None:
            depth = max(depth, self.min_depth)
        if self.max_depth is not None:
            depth = min(depth, self.max_depth)
        return max(-1.0, min(1.0, depth))


KINDS = ("add", "remove", "copy", "reroute", "depth")


@dataclass(frozen=True)
class Step:
    """One edit.

    kind       what it does
    ---------  ------------------------------------------------------------------
    add        create the route `modulator` -> `target`; depth: set_depth only (default +0.25)
    remove     delete the selected routes (give `modulator` and/or `target`)
    copy       duplicate the selected routes onto `to_modulator` and/or `to_target`
    reroute    move the selected routes onto `to_modulator` and/or `to_target`
    depth      change the depth of the selected routes in place

    Routes are selected by `modulator` and/or `target`; leaving one out matches any.
    For `copy`, `reroute` and `add`, `depth` is applied to the routes that are created
    or moved. Writing a knob name (`to_target`, or `add`'s `target`) needs the allow-list.
    """
    kind: str
    modulator: str | None = None
    target: str | None = None
    to_modulator: str | None = None
    to_target: str | None = None
    depth: Depth | None = None
    suffix: str | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise PresetError(f"Unknown operation {self.kind!r}; expected one of {', '.join(KINDS)}")
        for value, check in ((self.modulator, check_modulator), (self.to_modulator, check_modulator),
                             (self.target, check_target), (self.to_target, check_target)):
            if value is not None:
                check(value)
        if self.suffix is not None and not SUFFIX.fullmatch(self.suffix):
            raise PresetError("Suffix may only contain letters, digits, space, '_' and '-'")
        has_to = self.to_modulator is not None or self.to_target is not None
        if self.kind == "add":
            if self.modulator is None or self.target is None:
                raise PresetError("add needs both a modulator and a target (knob)")
            if has_to:
                raise PresetError("add cannot use a to-modulator or to-target")
            if self.depth is not None and (self.depth.scale_depth is not None or self.depth.shift_depth is not None
                                           or self.depth.min_depth is not None or self.depth.max_depth is not None):
                raise PresetError("a new route's depth can only be given with set depth")
            if self.depth is not None and self.depth.set_depth == 0:
                raise PresetError("a route at depth 0.0 is not stored by Pigments; choose a non-zero depth")
        elif self.kind == "remove":
            if self.modulator is None and self.target is None:
                raise PresetError("remove needs a modulator and/or a target (knob), to avoid deleting every route")
            if has_to or self.depth is not None:
                raise PresetError("remove takes no to-modulator, to-target or depth options")
        elif self.kind in ("copy", "reroute"):
            if self.modulator is None and self.target is None:
                raise PresetError(f"{self.kind} needs a modulator and/or a target (knob) to select routes")
            if not has_to:
                raise PresetError(f"{self.kind} needs a to-modulator and/or a to-target")
            changes = ((self.to_modulator is not None and self.to_modulator != self.modulator)
                       or (self.to_target is not None and self.to_target != self.target))
            if not changes:
                raise PresetError(f"{self.kind} would not change anything: the new route equals the selected one")
        else:  # depth
            if has_to:
                raise PresetError("a depth change takes no to-modulator or to-target")
            if self.depth is None:
                raise PresetError("a depth change needs depth options")

    def matches(self, target: str, modulator: str) -> bool:
        return ((self.modulator is None or self.modulator == modulator)
                and (self.target is None or self.target == target))

    @property
    def name_suffix(self) -> str:
        return self.suffix if self.suffix is not None else "_PA"

    @property
    def written_targets(self) -> tuple[str, ...]:
        """Knob names this step would write, which must be on the allow-list."""
        if self.kind == "add":
            return (self.target,)
        return (self.to_target,) if self.to_target is not None else ()

    @property
    def needs_targets(self) -> bool:
        return bool(self.written_targets)
