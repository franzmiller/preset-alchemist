# SPDX-License-Identifier: AGPL-3.0-or-later
"""Route rules for Pigments: which modulation source moves to which."""

from __future__ import annotations

from dataclasses import dataclass
import re

from ...errors import PresetError

# Modulation sources seen in Pigments 7 presets. Names never contain "_".
ROUTE_FIELDS = rb"(Amount|SideChain|SideChainAmount|Activated)"
KNOWN_SOURCE = re.compile(
    r"AT|MW|Velo|KBD|EXP|S&H|Turing|Binary|Env VCA|(?:Macro|LFO|Env|Func|Comb) \d+|(?:AudioSrc|ControlSrc|Src)\d+"
)


@dataclass(frozen=True)
class Rule:
    """Move every route from one modulation source to another."""
    source: str = "Macro 1"
    target: str = "AT"
    suffix: str | None = None  # appended to preset/file names; default "_" + target

    def __post_init__(self):
        for name in (self.source, self.target):
            if not KNOWN_SOURCE.fullmatch(name):
                raise PresetError(f"Unknown modulation source: {name!r}")
        if self.source == self.target:
            raise PresetError("Source and target must differ")
        if self.suffix is not None and not re.fullmatch(r"[A-Za-z0-9_ -]+", self.suffix):
            raise PresetError("Suffix may only contain letters, digits, space, '_' and '-'")

    @property
    def name_suffix(self) -> str:
        return self.suffix if self.suffix is not None else "_" + self.target.replace(" ", "")

    def route(self, source: str) -> re.Pattern:
        return re.compile(rb"^(Modulations_.+)_" + re.escape(source.encode()) + b"_" + ROUTE_FIELDS + b"$")

DEFAULT_RULE = Rule()
ANY_ROUTE = re.compile(rb"^Modulations_(.+)_([^_]+)_" + ROUTE_FIELDS + b"$")
