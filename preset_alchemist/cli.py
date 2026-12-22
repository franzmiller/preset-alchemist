# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Edit modulation routes in Pigments 7 PGTX presets and banks.

There is no default operation: choose one (see --help), run a recipe, or use a
read-only --list-* option to look first.
"""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path
import sys
import zlib

from . import DISCLAIMER, __version__
from .core.package import write_new
from .errors import PresetError
from .products.pigments.destinations import list_destinations, load_destinations
from .products.pigments.package import convert_package, inspect_routes
from .products.pigments.preset import Preset
from .products.pigments.recipe import builtin_recipes, resolve_recipe
from .products.pigments.rules import Retarget, Rule, tagged_name

MAX_INPUT_BYTES = 2 << 30        # whole input file

EXAMPLES = """\
examples (always start from a .pgtx exported by Pigments; add --dry-run to preview):
  %(prog)s MyBank.pgtx --list-routes
  %(prog)s MyBank.pgtx --recipe mpe-to-at --output-folder out
  %(prog)s MyBank.pgtx --from-modulator "LFO 2" --to-modulator "Env 3"
  %(prog)s MyBank.pgtx --from-modulator AT --scale-depth 0.5
  %(prog)s MyBank.pgtx --list-destinations > destinations.txt
  %(prog)s MyBank.pgtx --retarget-destination "F2 Cutoff" "F1 Cutoff" --destinations-file destinations.txt
  %(prog)s --list-recipes
"""

NO_OPERATION = """no operation chosen; nothing was changed. Pick one:
  --recipe NAME_OR_FILE                       run a recipe (for example: --recipe mpe-to-at; see --list-recipes)
  --from-modulator A --to-modulator B         move routes from modulator A to modulator B
  --from-modulator A --scale-depth FACTOR     change route depth in place
  --retarget-destination OLD NEW              point routes at another parameter
or look first (read-only): --list-routes, --list-destinations, --list-recipes"""


def output_name(path: Path, suffix: str) -> str:
    stem = path.stem if path.suffix else path.name
    return tagged_name(stem.encode(), suffix.encode()).decode() + path.suffix


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0] + "\nChoose one operation, or a read-only list option.",
        epilog=EXAMPLES + "\n" + DISCLAIMER,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,  # no silent prefix matching: --output must not mean --output-folder
    )
    parser.add_argument("--version", action="version", version=f"Preset Alchemist {__version__}\n{DISCLAIMER}")
    parser.add_argument("input_path", nargs="?", type=Path, metavar="INPUT_PATH",
                        help="a PGTX preset or bank, a raw preset file, or a folder of them (not searched recursively)")

    op = parser.add_argument_group("operations (choose one)")
    op.add_argument("--recipe", metavar="NAME_OR_FILE",
                    help="a bundled recipe by name (see --list-recipes) or the path of a TOML recipe file ending in .toml")
    op.add_argument("--from-modulator", metavar="MODULATOR",
                    help='modulator whose routes to edit, e.g. "LFO 2", AT, MW, "Macro 1". Used with --to-modulator, '
                         "--scale-depth, or as a filter for --retarget-destination")
    op.add_argument("--to-modulator", metavar="MODULATOR",
                    help="move the routes to this modulator, keeping depth, sidechain and on/off state")
    op.add_argument("--scale-depth", type=float, metavar="FACTOR",
                    help="multiply each route's depth (the -1..1 value shown in Pigments) by FACTOR, clamped to -1..1; "
                         "negative flips polarity. With --to-modulator only the moved routes are scaled. Lightly tested")
    op.add_argument("--retarget-destination", nargs=2, metavar=("OLD", "NEW"),
                    help='point routes at a different destination parameter, e.g. "F2 Cutoff" "F1 Cutoff". '
                         "Needs --destinations-file. Add --from-modulator to move only that modulator's routes")
    op.add_argument("--destinations-file", type=Path, metavar="FILE",
                    help="allow-list of destination names that retargeting may write (make one with --list-destinations)")

    ro = parser.add_argument_group("read-only (nothing is written)")
    ro.add_argument("--list-routes", action="store_true", help="show each modulator and the destinations it routes to")
    ro.add_argument("--list-destinations", action="store_true",
                    help="print every destination that has a route, one per line (save it as an allow-list file)")
    ro.add_argument("--list-recipes", action="store_true", help="show the bundled recipes (the pinned one first)")

    out = parser.add_argument_group("output and safety")
    out.add_argument("--output-folder", type=Path, metavar="FOLDER",
                     help="folder for the new files (created if missing); default: the folder of each input")
    out.add_argument("--name-suffix", metavar="TAG",
                     help="tag added to output preset and file names (default: the recipe's own, otherwise _PA)")
    out.add_argument("--dry-run", action="store_true", help="show what would be written, but write nothing")
    out.add_argument("--skip-conflicts", action="store_true",
                     help="leave out presets that conflict with an existing route instead of rejecting the whole bank")
    return parser


def build_operation(parser: argparse.ArgumentParser, args: argparse.Namespace):
    """The single operation requested, or None when only a read-only option was used."""
    reads = args.list_routes or args.list_destinations or args.list_recipes
    edits = (args.recipe, args.from_modulator, args.to_modulator, args.scale_depth, args.retarget_destination)
    chosen = any(v is not None for v in edits)
    if reads and chosen:
        parser.error("read-only --list-* options cannot be combined with an operation")
    if sum([args.list_routes, args.list_destinations, args.list_recipes]) > 1:
        parser.error("choose only one --list-* option at a time")
    if reads:
        return None
    if not chosen:
        parser.error(NO_OPERATION)
    try:
        if args.retarget_destination is not None:
            if args.recipe is not None or args.to_modulator is not None or args.scale_depth is not None:
                parser.error("--retarget-destination cannot be combined with --recipe, --to-modulator or --scale-depth")
            return Retarget(args.retarget_destination[0], args.retarget_destination[1],
                            args.from_modulator, args.name_suffix)
        if args.recipe is not None:
            if args.from_modulator is not None or args.to_modulator is not None or args.scale_depth is not None:
                parser.error("--recipe cannot be combined with --from-modulator, --to-modulator or --scale-depth")
            recipe = resolve_recipe(args.recipe)
            return dataclasses.replace(recipe, suffix=args.name_suffix) if args.name_suffix is not None else recipe
        if args.from_modulator is None:
            parser.error("--to-modulator and --scale-depth need --from-modulator (which modulator's routes to edit)")
        if args.to_modulator is None and args.scale_depth is None:
            parser.error("--from-modulator needs --to-modulator (move) and/or --scale-depth (change depth)")
        # No --to-modulator: routes stay where they are and only the depth changes.
        return Rule(args.from_modulator, args.to_modulator or args.from_modulator, args.name_suffix, args.scale_depth)
    except (ValueError, OSError) as exc:  # PresetError, RecipeError, missing file
        parser.error(str(exc))


def is_preset_data(path: Path, head: bytes) -> bool:
    return path.suffix.lower() == ".pgtx" or head.startswith((b"PK\x03\x04", b"22 serialization::archive"))


def read_checked(path: Path) -> bytes:
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise PresetError("Input file is too large")
    return path.read_bytes()


def print_recipes() -> int:
    recipes = sorted(builtin_recipes().items(), key=lambda item: (not item[1].pinned, item[0]))
    for name, recipe in recipes:
        mark = "*" if recipe.pinned else " "
        print(f"{mark} {name:<18} {recipe.description or recipe.name}")
    print("\n* pinned.  Run with --recipe NAME, or give your own .toml file.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    rule = build_operation(parser, args)
    if args.list_recipes:
        return print_recipes()
    if args.input_path is None:
        parser.error("INPUT_PATH is required")
    allowed = None
    if args.destinations_file is not None:
        try:
            allowed = load_destinations(args.destinations_file)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if rule is not None and allowed is None and (
            isinstance(rule, Retarget) or getattr(rule, "needs_destinations", False)):
        parser.error("retargeting needs --destinations-file FILE (make one with --list-destinations)")
    if not args.input_path.exists():
        parser.error("input path does not exist")
    paths = (sorted(p for p in args.input_path.iterdir() if p.is_file())
             if args.input_path.is_dir() else [args.input_path])

    if args.list_destinations:
        failures, names = 0, set()
        for path in paths:
            try:
                data = read_checked(path)
                if is_preset_data(path, data[:32]):
                    names |= list_destinations(data)
            except (OSError, ValueError, zlib.error) as exc:
                failures += 1
                print(f"ERROR {path.name}: {exc}", file=sys.stderr)
        print("\n".join(sorted(names)))
        return 1 if failures else 0

    if args.list_routes:
        failures = 0
        for path in paths:
            try:
                data = read_checked(path)
                if not is_preset_data(path, data[:32]):
                    continue
                count, summary = inspect_routes(data)
                print(f"{path.name}: {count} preset(s)")
                for modulator in sorted(summary):
                    dests = sorted(summary[modulator])
                    print(f"  {modulator}: {len(dests)} destination(s): {', '.join(dests)}")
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
            if args.input_path.is_dir() and not is_package and not head.startswith(b"22 serialization::archive"):
                print(f"SKIP {path.name}: not a preset/package")
                continue
            data = read_checked(path)
            if is_package:
                package = convert_package(data, rule=rule, skip_conflicts=args.skip_conflicts, destinations=allowed)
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
            target = (args.output_folder or path.parent) / output_name(path, rule.name_suffix)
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
