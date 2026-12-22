#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build a user-copy PGTX bank from raw Pigments 7 factory presets.

Experimental: factory audio resources must already be installed on the importing
machine. This replaces repetitive Save As/export operations, but does not convert
modulations. Run pigments_at.py on the resulting bank for that separate step.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import io
from pathlib import Path
import sys
import zipfile

from ... import DISCLAIMER, __version__
from ...core.boost import Reader, sized
from ...core.package import safe_member_name, write_new
from ...errors import PresetError
from .preset import ASSET_PREFIX, PREFIX, Preset


@dataclass(frozen=True)
class Header:
    bank: bytes
    bank_start: int
    bank_end: int
    factory: bytes
    factory_start: int
    factory_end: int


def header(preset: Preset) -> Header:
    """Locate bank and factory/user flag, including legacy type/style fields."""
    reader = Reader(preset.data, len(PREFIX))
    reader.string()  # Name.
    bank_start = reader.pos
    bank = reader.string()
    bank_end = reader.pos - 1
    if reader.token() != b"22":
        raise PresetError("Unsupported preset metadata version")
    reader.string()  # Author.
    reader.string()  # Legacy type (may be empty).
    if [reader.token(), reader.token()] != [b"0", b"0"]:
        raise PresetError("Unsupported style-list metadata")
    count = reader.number()
    if reader.token() != b"0" or count > len(preset.data) // 4:
        raise PresetError("Unsupported style-list layout")
    for _ in range(count):
        reader.string()
    factory_start = reader.pos
    factory = reader.token()
    factory_end = reader.pos - 1
    if factory not in (b"0", b"1") or reader.token() != b"0":
        raise PresetError("Unsupported factory/user metadata")
    reader.string()  # Comments: verify that the preceding layout was correct.
    if reader.pos >= preset.fields[0].start:
        raise PresetError("Invalid metadata boundary")
    return Header(bank, bank_start, bank_end, factory, factory_start, factory_end)


def validate_component(name: str) -> None:
    if not name.strip() or "/" in name or "\\" in name or name.endswith((".", " ")):
        raise PresetError(f"Invalid bank/preset name: {name!r}")
    safe_member_name(name)
    if any(ord(char) < 32 or char in '<>"|?*' for char in name):
        raise PresetError(f"Invalid bank/preset name: {name!r}")


def user_copy(data: bytes, bank: str) -> tuple[str, bytes]:
    validate_component(bank)
    original = Preset.parse(data)
    try:
        name = original.name.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PresetError("Preset name is not valid UTF-8") from exc
    validate_component(name)
    info = header(original)
    # Native Save As samples verify these two fields: bank string and 1 -> 0 flag.
    edits = [
        (info.bank_start, info.bank_end, sized(bank.encode("utf-8"))),
        (info.factory_start, info.factory_end, b"0"),
    ]
    result = data
    for start, end, replacement in sorted(edits, reverse=True):
        result = result[:start] + replacement + result[end:]
    copied = Preset.parse(result)
    if not result[copied.archive_end:].strip():
        # A PGTX member has an asset collection following the preset archive.
        # Empty collection: reference already-installed resources instead of
        # embedding their audio. Never synthesize or alter sample paths.
        result = result[:copied.archive_end] + b"\n" + ASSET_PREFIX + b"0 1\n"
    check = Preset.parse(result)
    if header(check).factory != b"0" or header(check).bank != bank.encode("utf-8"):
        raise PresetError("User-copy metadata verification failed")
    if [(f.key, f.value) for f in original.fields] != [(f.key, f.value) for f in check.fields]:
        raise PresetError("User-copy sound parameter verification failed")
    if data[original.binary_start:original.archive_end] != result[check.binary_start:check.archive_end]:
        raise PresetError("User-copy binary preservation check failed")
    return f"Pigments/User/{bank}/{name}", result


def build_bank(paths: list[Path], bank: str) -> tuple[bytes, list[str]]:
    validate_component(bank)
    names = set()
    members = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in paths:
            member, payload = user_copy(path.read_bytes(), bank)
            if member.casefold() in names:
                raise PresetError(f"Duplicate preset name in output bank: {member}")
            names.add(member.casefold())
            members.append(member)
            archive.writestr(member, payload)
    if not members:
        raise PresetError("No raw presets supplied")
    result = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as archive:
        if archive.testzip() is not None:
            raise PresetError("User bank ZIP validation failed")
    return result, members


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=DISCLAIMER, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"Preset Alchemist {__version__}\n{DISCLAIMER}")
    parser.add_argument("input_paths", nargs="+", type=Path, metavar="INPUT_PATH",
                        help="raw preset files, or folders of them (folders are not searched recursively)")
    parser.add_argument("--bank-name", required=True, metavar="NAME", help="name of the new user bank")
    parser.add_argument("--output-file", required=True, type=Path, metavar="FILE",
                        help="the new .pgtx bank file to create (a file path, not a folder)")
    parser.add_argument("--dry-run", action="store_true", help="validate all copies, but write nothing")
    args = parser.parse_args(argv)
    if args.output_file.suffix.lower() != ".pgtx":
        parser.error("--output-file must end in .pgtx")
    try:
        if args.output_file.exists():
            raise PresetError(f"Output already exists: {args.output_file}")
        paths = []
        for path in args.input_paths:
            if path.is_dir():
                paths.extend(sorted(p for p in path.iterdir() if p.is_file()))
            else:
                paths.append(path)
        result, members = build_bank(paths, args.bank_name)
        for member in members:
            print(f"COPY {member}")
        if not args.dry_run:
            write_new(args.output_file, result)
        print(f"{'WOULD WRITE' if args.dry_run else 'WROTE'} {args.output_file}: {len(members)} user copies")
        print("Factory resources must be installed. Modulation routes are unchanged.")
        return 0
    except (OSError, PresetError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
