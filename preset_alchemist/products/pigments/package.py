# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pigments PGTX packages (ZIP of presets): convert, iterate, inspect."""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import PurePosixPath
import zipfile
import zlib

from ...core.package import check_limits, safe_member_name
from ...errors import PresetError, RouteConflict
from .preset import ASSET_PREFIX, Preset, validate_assets
from .rules import ANY_ROUTE, tagged_name


@dataclass
class PackageResult:
    data: bytes | None
    converted: list[tuple[str, list[str]]]
    skipped: list[tuple[str, str]]


def convert_package(data: bytes, *, operation: "Step | Recipe", skip_conflicts: bool = False,
                    allowed_targets: "frozenset[str] | None" = None) -> PackageResult:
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
                        result, routes = preset.convert(operation, allowed_targets)
                    except RouteConflict as exc:
                        if not skip_conflicts:
                            raise RouteConflict(f"{info.filename}: {exc}") from exc
                        skipped.append((info.filename, str(exc)))
                        continue
                    if result is None:
                        skipped.append((info.filename, routes[0]))
                        continue
                    payload = result
                    destination = str(PurePosixPath(info.filename).with_name(
                        tagged_name(parts[-1].encode(), operation.name_suffix.encode()).decode()))
                    converted.append((destination, routes))
                elif payload.startswith(ASSET_PREFIX):
                    # Native exports may include a serialized bank image such as
                    # Factory.png. It is an asset archive, not a preset.
                    validate_assets(b"\n" + payload, 0)
                elif (payload.startswith(b"22 serialization::archive") and len(parts) == 4
                      and parts[0] != "Pigments" and parts[1] in ("User", "Factory") and not info.is_dir()):
                    # Another engine's preset, as in an Analog Lab V bank (.labx). This tool
                    # only edits Pigments presets, so leave it out of the output.
                    skipped.append((info.filename, f"not a Pigments preset ({parts[0]}); only Pigments presets are edited"))
                    continue
                elif payload.startswith(b"22 serialization::archive"):
                    # Don't silently pass through a preset in an unknown layout.
                    raise PresetError(f"Unsupported serialized member location: {info.filename}")
                if destination.casefold() in target_names:
                    raise PresetError(f"Output package member collision: {destination}")
                target_names.add(destination.casefold())
                # Fresh metadata only: drop extra fields and external attributes
                # (e.g. symlink or setuid mode bits) from the source entry.
                output_info = zipfile.ZipInfo(destination, date_time=info.date_time)
                # Pigments exports uncompressed entries and rejects compressed ones on
                # import, so always write STORED, whatever the input used.
                output_info.compress_type = zipfile.ZIP_STORED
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
