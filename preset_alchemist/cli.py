# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Move modulation routes from one source to another in Pigments 7 PGTX presets and banks.

Default: Macro 1 (MPE slide) -> AT (aftertouch). Use --source/--target for others."""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path
import sys
import zlib

from . import DISCLAIMER, __version__
from .core.package import write_new
from .errors import PresetError
from .products.pigments.package import convert_package, inspect_routes
from .products.pigments.preset import Preset
from .products.pigments.destinations import list_destinations, load_destinations
from .products.pigments.recipe import Recipe
from .products.pigments.rules import Retarget, Rule, tagged_name

MAX_INPUT_BYTES = 2 << 30        # whole input file


def output_name(path: Path, suffix: str = "_AT") -> str:
    stem = path.stem if path.suffix else path.name
    return tagged_name(stem.encode(), suffix.encode()).decode() + path.suffix


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=DISCLAIMER)
    parser.add_argument("--version", action="version", version=f"Preset Alchemist {__version__}\n{DISCLAIMER}")
    parser.add_argument("input", type=Path, help="PGTX preset/bank, raw preset, or folder (non-recursive)")
    parser.add_argument("--output", type=Path, help="output folder; defaults to the input folder")
    parser.add_argument("--dry-run", action="store_true", help="report conversions without writing")
    parser.add_argument("--source", help='modulation source whose routes to edit (default: "Macro 1")')
    parser.add_argument("--target", help='modulation source to move them to (default: "AT"; if --source is given without --target, routes stay and only --scale applies)')
    parser.add_argument("--scale", type=float, help="multiply each route's depth (the -1..1 value shown in Pigments) by this factor; clamped to -1..1. Lightly tested in Pigments 7; audition results")
    parser.add_argument("--retarget", nargs=2, metavar=("FROM", "TO"), help='point routes at a different destination parameter, e.g. --retarget "F1 Cutoff" "F2 Cutoff". With --source, only that source\'s routes move. Needs --destinations')
    parser.add_argument("--destinations", type=Path, help="allow-list file of destination names that retargeting may write (create one with --list-destinations)")
    parser.add_argument("--list-destinations", action="store_true", help="read-only: print every destination name that has a route, one per line (save the output as an allow-list)")
    parser.add_argument("--recipe", type=Path, help="TOML recipe file: several move/scale/retarget steps applied in order (cannot be combined with --source/--target/--scale/--retarget)")
    parser.add_argument("--suffix", help="name suffix for outputs (default: _AT for plain Macro 1 -> AT, otherwise _PA)")
    parser.add_argument("--inspect", action="store_true", help="read-only: list modulation sources and their destinations, then exit")
    parser.add_argument("--skip-conflicts", action="store_true", help="omit conflicting presets from PGTX banks instead of rejecting the whole bank")
    args = parser.parse_args(argv)
    try:
        if args.retarget is not None:
            if args.recipe is not None or args.target is not None or args.scale is not None:
                parser.error("--retarget cannot be combined with --recipe, --target or --scale")
            rule = Retarget(args.retarget[0], args.retarget[1], args.source, args.suffix)
        elif args.recipe is not None:
            if any(v is not None for v in (args.source, args.target, args.scale)):
                parser.error("--recipe cannot be combined with --source, --target or --scale")
            rule = Recipe.from_file(args.recipe)
            if args.suffix is not None:
                rule = dataclasses.replace(rule, suffix=args.suffix)
        else:
            source, target = args.source, args.target
            if source is None and target is None:
                source, target = "Macro 1", "AT"
            elif target is None:
                target = source  # in place; Rule requires --scale
            elif source is None:
                source = "Macro 1"
            rule = Rule(source, target, args.suffix, args.scale)
        allowed = load_destinations(args.destinations) if args.destinations is not None else None
    except (ValueError, OSError) as exc:  # PresetError, RecipeError, missing file
        parser.error(str(exc))
    if allowed is None and (isinstance(rule, Retarget) or getattr(rule, "needs_destinations", False)) \
            and not (args.inspect or args.list_destinations):
        parser.error("retargeting needs --destinations FILE (create one with --list-destinations)")
    if not args.input.exists():
        parser.error("input does not exist")
    paths = sorted(p for p in args.input.iterdir() if p.is_file()) if args.input.is_dir() else [args.input]
    if args.list_destinations:
        failures, names = 0, set()
        for path in paths:
            try:
                if path.stat().st_size > MAX_INPUT_BYTES:
                    raise PresetError("Input file is too large")
                data = path.read_bytes()
                if path.suffix.lower() == ".pgtx" or data.startswith((b"PK\x03\x04", b"22 serialization::archive")):
                    names |= list_destinations(data)
            except (OSError, ValueError, zlib.error) as exc:
                failures += 1
                print(f"ERROR {path.name}: {exc}", file=sys.stderr)
        print("\n".join(sorted(names)))
        return 1 if failures else 0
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
                package = convert_package(data, skip_conflicts=args.skip_conflicts, rule=rule, destinations=allowed)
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
                result, routes = preset.convert(rule, allowed)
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
