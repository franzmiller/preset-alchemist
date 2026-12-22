# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Safe handling of preset package archives (ZIP): resource limits, member names, atomic writes."""

from __future__ import annotations

from pathlib import Path
import zipfile

from ..errors import PresetError

# Resource limits for untrusted input (zip bombs, absurd sizes).
MAX_MEMBERS = 20_000             # ZIP entries per package
MAX_MEMBER_BYTES = 512 << 20     # uncompressed size of one entry
MAX_TOTAL_BYTES = 4 << 30        # uncompressed size of all entries
MAX_RATIO = 1000                 # uncompressed / compressed, per entry


def check_limits(infos: list[zipfile.ZipInfo]) -> None:
    """Reject packages that would exhaust memory, using declared sizes before any read."""
    if len(infos) > MAX_MEMBERS:
        raise PresetError(f"Package has too many entries (limit {MAX_MEMBERS})")
    total = 0
    for info in infos:
        total += info.file_size
        if info.file_size > MAX_MEMBER_BYTES:
            raise PresetError(f"Package entry too large: {info.filename!r}")
        if info.file_size > 1 << 20 and info.file_size > MAX_RATIO * max(info.compress_size, 1):
            raise PresetError(f"Package entry has a suspicious compression ratio: {info.filename!r}")
    if total > MAX_TOTAL_BYTES:
        raise PresetError("Package uncompressed size exceeds the limit")


def safe_member_name(name: str) -> None:
    parts = name.rstrip("/").split("/")
    if not name or any(part in ("", ".", "..") for part in parts) or "\\" in name or ":" in name or "\x00" in name:
        raise PresetError(f"Unsafe package member path: {name!r}")


def write_new(target: Path, data: bytes) -> None:
    if target.exists():
        raise PresetError(f"Output already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with target.open("xb") as stream:
            created = True
            stream.write(data)
    except FileExistsError:
        raise PresetError(f"Output already exists: {target}") from None
    except BaseException:
        if created:
            target.unlink(missing_ok=True)
        raise
