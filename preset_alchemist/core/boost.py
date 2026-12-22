# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reader for Boost.Serialization text archives, the container Arturia presets use."""

from __future__ import annotations

from ..errors import PresetError

MAX_DIGITS = 12                  # digits in any archive count or length


class Reader:
    def __init__(self, data: bytes, pos: int = 0):
        self.data = data
        self.pos = pos

    def token(self) -> bytes:
        end = self.data.find(b" ", self.pos)
        if end < 0:
            raise PresetError("Truncated archive")
        value = self.data[self.pos:end]
        self.pos = end + 1
        return value

    def number(self) -> int:
        value = self.token()
        if not value.isdigit() or len(value) > MAX_DIGITS:
            raise PresetError("Invalid archive count or length")
        return int(value)

    def string(self) -> bytes:
        length = self.number()
        end = self.pos + length
        if end >= len(self.data) or self.data[end:end + 1] != b" ":
            raise PresetError("Invalid length-prefixed field")
        value = self.data[self.pos:end]
        self.pos = end + 1
        return value


def sized(value: bytes) -> bytes:
    return str(len(value)).encode("ascii") + b" " + value
