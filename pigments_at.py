#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Move modulation routes from one source to another in Pigments 7 PGTX presets and banks.

Default: Macro 1 (MPE slide) -> AT (aftertouch). Use --source/--target for others."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import io
import math
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile
import zlib


__version__ = "0.1.0.dev0"
DISCLAIMER = (
    "Preset Alchemist is not affiliated with, endorsed by, or sponsored by Arturia SA. "
    "Arturia and Pigments are trademarks of their respective owners. This software contains "
    "no Arturia software or sound content and operates only on files you supply. "
    "You remain bound by your Arturia license agreements. For personal use; "
    "do not redistribute factory content."
)

PREFIX = b"22 serialization::archive 10 0 7 0 7 "
PARAMETERS = re.compile(
    rb" 0 0 0 7 0 0 0 0 0 0 (\d{1,12}) 0 0 0 "
)
ROUTE_FIELDS = rb"(Amount|SideChain|SideChainAmount|Activated)"
# Modulation sources seen in Pigments 7 presets. Names never contain "_".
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
ASSET_PREFIX = b"22 serialization::archive 10 0 0 "

# Resource limits for untrusted input (zip bombs, absurd sizes).
MAX_INPUT_BYTES = 2 << 30        # whole input file
MAX_MEMBERS = 20_000             # ZIP entries per package
MAX_MEMBER_BYTES = 512 << 20     # uncompressed size of one entry
MAX_TOTAL_BYTES = 4 << 30        # uncompressed size of all entries
MAX_RATIO = 1000                 # uncompressed / compressed, per entry
MAX_DIGITS = 12                  # digits in any archive count or length


class PresetError(ValueError):
    pass


class RouteConflict(PresetError):
    pass


@dataclass(frozen=True)
class Field:
    key: bytes
    value: bytes
    start: int
    key_end: int
    end: int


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

    def convert(self, rule: Rule = DEFAULT_RULE) -> tuple[bytes | None, list[str]]:
        suffix = rule.name_suffix.encode()
        if self.name.endswith(suffix):
            return None, [f"preset name already ends in {rule.name_suffix}"]
        route, existing = rule.route(rule.source), rule.route(rule.target)
        src_tag = b"_" + rule.source.encode() + b"_"
        keys = {field.key for field in self.fields}
        at_destinations = {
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
            edits.append((field.start, field.key_end, sized(target)))
        if not edits:
            return None, [f"no {rule.source} routes"]
        edits.append((len(PREFIX), self.name_end, sized(self.name + suffix)))
        result = self.data
        for start, end, replacement in sorted(edits, reverse=True):
            result = result[:start] + replacement + result[end:]
        check = Preset.parse(result)
        if check.data[check.binary_start:] != self.data[self.binary_start:]:
            raise PresetError("Binary payload preservation check failed")
        return result, destinations


@dataclass
class PackageResult:
    data: bytes | None
    converted: list[tuple[str, list[str]]]
    skipped: list[tuple[str, str]]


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


def convert_package(data: bytes, *, skip_conflicts: bool = False, rule: Rule = DEFAULT_RULE) -> PackageResult:
    """Convert each preset in a PGTX ZIP, retaining its embedded resources.

    Output contains converted presets only. Unchanged presets are omitted to avoid
    reimporting original names. Bank names and unrelated resource entries remain.
    A conflict aborts the whole package unless skip_conflicts is explicitly set.
    """
    converted = []
    skipped = []
    buffer = io.BytesIO()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(buffer, "w") as target:
            source_names = set()
            target_names = set()
            found_presets = 0
            target.comment = source.comment
            infos = source.infolist()
            check_limits(infos)
            for info in infos:
                safe_member_name(info.filename)
                folded = info.filename.casefold()
                if folded in source_names:
                    raise PresetError(f"Duplicate package member: {info.filename}")
                source_names.add(folded)
                if info.flag_bits & 1:
                    raise PresetError("Encrypted PGTX packages are unsupported")
                payload = source.read(info)  # Also checks each input member's CRC.
                destination = info.filename
                parts = PurePosixPath(info.filename).parts
                is_preset = len(parts) == 4 and parts[:2] in (
                    ("Pigments", "User"), ("Pigments", "Factory")
                ) and not info.is_dir()
                if is_preset:
                    found_presets += 1
                    preset = Preset.parse(payload)
                    try:
                        result, routes = preset.convert(rule)
                    except RouteConflict as exc:
                        if not skip_conflicts:
                            raise RouteConflict(f"{info.filename}: {exc}") from exc
                        skipped.append((info.filename, str(exc)))
                        continue
                    if result is None:
                        skipped.append((info.filename, routes[0]))
                        continue
                    payload = result
                    destination = str(PurePosixPath(info.filename).with_name(parts[-1] + rule.name_suffix))
                    converted.append((destination, routes))
                elif payload.startswith(ASSET_PREFIX):
                    # Native exports may include a serialized bank image such as
                    # Factory.png. It is an asset archive, not a preset.
                    validate_assets(b"\n" + payload, 0)
                elif payload.startswith(b"22 serialization::archive"):
                    # Don't silently pass through a preset in an unknown layout.
                    raise PresetError(f"Unsupported serialized member location: {info.filename}")
                if destination.casefold() in target_names:
                    raise PresetError(f"Output package member collision: {destination}")
                target_names.add(destination.casefold())
                # Fresh metadata only: drop extra fields and external attributes
                # (e.g. symlink or setuid mode bits) from the source entry.
                output_info = zipfile.ZipInfo(destination, date_time=info.date_time)
                output_info.compress_type = info.compress_type
                output_info.external_attr = 0o600 << 16
                target.writestr(output_info, payload)
            if not found_presets:
                raise PresetError("No Pigments presets found in this package")
        result_data = buffer.getvalue() if converted else None
        if result_data is not None:
            with zipfile.ZipFile(io.BytesIO(result_data)) as check:
                if check.testzip() is not None:
                    raise PresetError("Output ZIP integrity check failed")
        return PackageResult(result_data, converted, skipped)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error) as exc:
        raise PresetError(f"Invalid or unsupported PGTX package: {exc}") from exc


ANY_ROUTE = re.compile(rb"^Modulations_(.+)_([^_]+)_" + ROUTE_FIELDS + b"$")


def iter_presets(data: bytes):
    """Yield (name, Preset) for a raw preset or each preset in a PGTX package."""
    if not (data.startswith(b"PK\x03\x04")):
        yield "(raw preset)", Preset.parse(data)
        return
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            infos = package.infolist()
            check_limits(infos)
            for info in infos:
                safe_member_name(info.filename)
                parts = PurePosixPath(info.filename).parts
                if len(parts) == 4 and parts[:2] in (("Pigments", "User"), ("Pigments", "Factory")) and not info.is_dir():
                    yield info.filename, Preset.parse(package.read(info))
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error) as exc:
        raise PresetError(f"Invalid or unsupported PGTX package: {exc}") from exc


def inspect_routes(data: bytes) -> tuple[int, dict[str, set[str]]]:
    """Read-only summary: preset count and {source: {destinations}} for routes with an Amount."""
    count = 0
    summary: dict[str, set[str]] = {}
    for _, preset in iter_presets(data):
        count += 1
        for field in preset.fields:
            match = ANY_ROUTE.fullmatch(field.key)
            if match and match[3] == b"Amount":
                summary.setdefault(match[2].decode("utf-8", "replace"), set()).add(match[1].decode("utf-8", "replace"))
    return count, summary


def output_name(path: Path, suffix: str = "_AT") -> str:
    return path.stem + suffix + path.suffix if path.suffix else path.name + suffix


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=DISCLAIMER)
    parser.add_argument("--version", action="version", version=f"Preset Alchemist {__version__}\n{DISCLAIMER}")
    parser.add_argument("input", type=Path, help="PGTX preset/bank, raw preset, or folder (non-recursive)")
    parser.add_argument("--output", type=Path, help="output folder; defaults to the input folder")
    parser.add_argument("--dry-run", action="store_true", help="report conversions without writing")
    parser.add_argument("--source", default="Macro 1", help='modulation source to move routes away from (default: "Macro 1")')
    parser.add_argument("--target", default="AT", help='modulation source to move them to (default: "AT")')
    parser.add_argument("--suffix", help="name suffix for outputs (default: _<target>, e.g. _AT)")
    parser.add_argument("--inspect", action="store_true", help="read-only: list modulation sources and their destinations, then exit")
    parser.add_argument("--skip-conflicts", action="store_true", help="omit conflicting presets from PGTX banks instead of rejecting the whole bank")
    args = parser.parse_args(argv)
    try:
        rule = Rule(args.source, args.target, args.suffix)
    except PresetError as exc:
        parser.error(str(exc))
    if not args.input.exists():
        parser.error("input does not exist")
    paths = sorted(p for p in args.input.iterdir() if p.is_file()) if args.input.is_dir() else [args.input]
    if args.inspect:
        failures = 0
        for path in paths:
            try:
                if path.stat().st_size > MAX_INPUT_BYTES:
                    raise PresetError("Input file is too large")
                data = path.read_bytes()
                if not (path.suffix.lower() == ".pgtx" or data.startswith((b"PK\x03\x04", b"22 serialization::archive"))):
                    continue
                count, summary = inspect_routes(data)
                print(f"{path.name}: {count} preset(s)")
                for source in sorted(summary):
                    dests = sorted(summary[source])
                    print(f"  {source}: {len(dests)} destination(s): {', '.join(dests)}")
            except (OSError, ValueError, zlib.error) as exc:
                failures += 1
                print(f"ERROR {path.name}: {exc}", file=sys.stderr)
        return 1 if failures else 0
    failures = 0
    converted = 0
    for path in paths:
        try:
            if path.stem.endswith(rule.name_suffix):
                print(f"SKIP {path.name}: already suffixed {rule.name_suffix}")
                continue
            with path.open("rb") as stream:
                head = stream.read(32)  # sniff before reading large unrelated files
            is_package = path.suffix.lower() == ".pgtx" or head.startswith(b"PK\x03\x04")
            if args.input.is_dir() and not is_package and not head.startswith(b"22 serialization::archive"):
                print(f"SKIP {path.name}: not a preset/package")
                continue
            if path.stat().st_size > MAX_INPUT_BYTES:
                raise PresetError("Input file is too large")
            data = path.read_bytes()
            if is_package:
                package = convert_package(data, skip_conflicts=args.skip_conflicts, rule=rule)
                for member, reason in package.skipped:
                    print(f"SKIP {path.name} / {member}: {reason}")
                result = package.data
                if result is None:
                    print(f"SKIP {path.name}: no presets to convert")
                    continue
                for member, member_routes in package.converted:
                    print(f"CONVERT {member}: {len(member_routes)} route(s): {', '.join(member_routes)}")
                summary = f"{len(package.converted)} preset(s) in PGTX package"
            else:
                preset = Preset.parse(data)
                result, routes = preset.convert(rule)
                if result is None:
                    print(f"SKIP {path.name}: {routes[0]}")
                    continue
                summary = f"{len(routes)} route(s): {', '.join(routes)} (raw output; not an importable PGTX)"
            target = (args.output or path.parent) / output_name(path, rule.name_suffix)
            if target.exists():
                raise PresetError(f"Output already exists: {target}")
            if not args.dry_run:
                write_new(target, result)
            converted += 1
            action = "WOULD WRITE" if args.dry_run else "WROTE"
            print(f"{action} {target}: {summary}")
        except (OSError, ValueError, zlib.error) as exc:
            failures += 1
            print(f"ERROR {path.name}: {exc}", file=sys.stderr)
    print(f"{converted} conversion(s); {failures} error(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
