# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Edit modulation routes in Pigments 7 PGTX presets and banks.

A route is one modulator driving one knob (parameter). There is no default
operation: choose one (see --help), run a recipe, or use a read-only --list-*
option to look first.
"""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path
import sys
import textwrap
import zlib

from . import DISCLAIMER, TESTED_ON, __version__
from .core.package import write_new
from .errors import PresetError
from .products.pigments.package import convert_package, inspect_routes
from .products.pigments.preset import Preset
from .products.pigments.recipe import builtin_recipes, resolve_recipe
from .products.pigments.rules import MODULATORS, Depth, Step, tagged_name
from .products.pigments.targets import list_targets, load_targets

MAX_INPUT_BYTES = 2 << 30        # whole input file

EXAMPLES = """\
examples (start from a .pgtx exported by Pigments; add --dry-run to preview):
  %(prog)s MyBank.pgtx --list-routes
  %(prog)s MyBank.pgtx --recipe mpe-to-at --path out
  %(prog)s MyBank.pgtx --re-route --modulator "LFO 2" --to-modulator "Env 3"
  %(prog)s MyBank.pgtx --re-route --target "F2 Cutoff" --to-target "F1 Cutoff" --targets-file targets.txt
  %(prog)s MyBank.pgtx --copy-route --modulator AT --target "F1 Cutoff" --to-target "F2 Cutoff" --targets-file targets.txt
  %(prog)s MyBank.pgtx --add-route --modulator "LFO 1" --target "F1 Cutoff" --set-depth 0.5 --targets-file targets.txt
  %(prog)s MyBank.pgtx --remove-route --modulator Velo --target "Amp Mod Amount"
  %(prog)s MyBank.pgtx --scale-depth 0.5 --modulator AT        # halve the depth of every AT route
  %(prog)s MyBank.pgtx --min-depth -0.6 --max-depth 0.6        # no route stronger than 0.6 either way
  %(prog)s MyBank.pgtx --list-targets > targets.txt
  %(prog)s --list-modulators
  %(prog)s --list-recipes
"""

TESTED = f"Tested on {TESTED_ON} only. Other Arturia synths may share the file format but use different\nmodulator and knob names, which this tool does not know, so they are not supported yet."

MODULATOR_HELP = ("modulator names for --modulator and --to-modulator (Pigments): "
                  + ", ".join(name for name, _ in MODULATORS)
                  + "\n(also AudioSrcN, ControlSrcN, SrcN). Knob names are listed from your own presets with --list-targets.")

NO_OPERATION = """no operation chosen; nothing was changed. Pick one:
  --recipe NAME_OR_FILE                  run a recipe (for example: --recipe mpe-to-at; see --list-recipes)
  --add-route / --remove-route           create or delete a route (--modulator, --target)
  --copy-route / --re-route              duplicate or move routes (--modulator and/or --target, then --to-modulator and/or --to-target)
  --set-depth, --scale-depth, --shift-depth, --min-depth, --max-depth, --invert-depth
                                         change route depth (all routes, or those picked by --modulator/--target)
or look first (read-only): --list-routes, --list-targets, --list-recipes"""

DEPTH_OPTIONS = ("set_depth", "scale_depth", "shift_depth", "min_depth", "max_depth")


def output_name(path: Path, suffix: str) -> str:
    stem = path.stem if path.suffix else path.name
    return tagged_name(stem.encode(), suffix.encode()).decode() + path.suffix


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Edit the modulation routes in Arturia Pigments 7 presets and banks.\n"
            f"{TESTED}\n"
            "A route is one modulator (LFO 1, AT, Macro 1, ...) driving one knob (parameter), with a depth\n"
            "from -1.0 to +1.0. Choose one operation, or a read-only --list option."),
        epilog=EXAMPLES + "\n" + MODULATOR_HELP + "\n\n" + textwrap.fill(DISCLAIMER, 96),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,  # no silent prefix matching
    )
    parser.add_argument("--version", action="version", version=f"Preset Alchemist {__version__}\nTested on {TESTED_ON} only.\n{DISCLAIMER}")
    parser.add_argument("input_path", nargs="?", type=Path, metavar="INPUT_PATH",
                        help="a PGTX preset or bank, a raw preset file, or a folder of them (not searched recursively)")

    route = parser.add_argument_group("route operations (choose one)")
    route.add_argument("--add-route", action="store_true",
                       help="create the route --modulator -> --target (depth +0.25 unless --set-depth is given)")
    route.add_argument("--remove-route", action="store_true",
                       help="delete the routes picked by --modulator and/or --target")
    route.add_argument("--copy-route", action="store_true",
                       help="duplicate the picked routes onto --to-modulator and/or --to-target, keeping the originals")
    route.add_argument("--re-route", action="store_true",
                       help="move the picked routes onto --to-modulator and/or --to-target")
    route.add_argument("--recipe", metavar="NAME_OR_FILE",
                       help="run a bundled recipe by name (see --list-recipes) or a TOML recipe file (a path ending in .toml)")

    pick = parser.add_argument_group("which routes (needed with route operations; optional filters for depth changes)")
    pick.add_argument("--modulator", metavar="NAME", help='the modulator a route comes from, e.g. "LFO 2", AT, MW, "Macro 1"')
    pick.add_argument("--target", metavar="KNOB", help='the knob (parameter) a route drives, e.g. "F1 Cutoff"')
    pick.add_argument("--to-modulator", metavar="NAME", help="the new modulator, for --copy-route and --re-route")
    pick.add_argument("--to-target", metavar="KNOB", help="the new knob (parameter), for --copy-route and --re-route")
    pick.add_argument("--targets-file", type=Path, metavar="FILE",
                      help="allow-list of knob names that may be written by --add-route, --to-target or a recipe "
                           "(make one with --list-targets)")

    depth = parser.add_argument_group(
        "depth (-1.0 to +1.0, as shown in Pigments)",
        "Applied to the routes picked by --modulator/--target (every route if none are given), "
        "or to the routes that a route operation creates or moves.")
    depth.add_argument("--set-depth", type=float, metavar="VALUE", help="set the depth to VALUE")
    depth.add_argument("--scale-depth", type=float, metavar="FACTOR",
                       help="multiply the depth by FACTOR (0.5 halves it; negative flips its polarity)")
    depth.add_argument("--shift-depth", type=float, metavar="AMOUNT", help="add AMOUNT to the depth (negative subtracts)")
    depth.add_argument("--min-depth", type=float, metavar="VALUE", help="raise any depth below VALUE up to VALUE")
    depth.add_argument("--max-depth", type=float, metavar="VALUE", help="lower any depth above VALUE down to VALUE")
    depth.add_argument("--invert-depth", action="store_true", help="flip the polarity of the depth")

    reading = parser.add_argument_group("read-only (nothing is written)")
    reading.add_argument("--list-routes", action="store_true", help="show each modulator and the knobs it drives")
    reading.add_argument("--list-targets", action="store_true",
                         help="print every knob (parameter) that has a route, one per line (save it as a targets file)")
    reading.add_argument("--list-modulators", action="store_true",
                         help="show the modulator names Pigments uses (what to give --modulator and --to-modulator)")
    reading.add_argument("--list-recipes", action="store_true", help="show the bundled recipes (the pinned one first)")

    out = parser.add_argument_group("output and safety")
    out.add_argument("--path", type=Path, metavar="FOLDER",
                     help="where to write the new files (a folder, created if missing); default: beside each input")
    out.add_argument("--name-suffix", metavar="TAG",
                     help="tag added to output preset and file names (default: the recipe's own, otherwise _PA)")
    out.add_argument("--dry-run", action="store_true", help="show what would be written, but write nothing")
    out.add_argument("--skip-conflicts", action="store_true",
                     help="leave out presets whose result would collide with an existing route, instead of rejecting the whole bank")
    return parser


def build_operation(parser: argparse.ArgumentParser, args: argparse.Namespace):
    """The single operation requested, or None when only a read-only option was used."""
    kinds = [k for k, flag in (("add", args.add_route), ("remove", args.remove_route),
                               ("copy", args.copy_route), ("reroute", args.re_route)) if flag]
    depth_given = args.invert_depth or any(getattr(args, name) is not None for name in DEPTH_OPTIONS)
    picked = any(v is not None for v in (args.modulator, args.target, args.to_modulator, args.to_target))
    reads = [args.list_routes, args.list_targets, args.list_recipes, args.list_modulators]
    if any(reads):
        if sum(reads) > 1:
            parser.error("choose only one --list-* option at a time")
        if kinds or depth_given or picked or args.recipe is not None:
            parser.error("read-only --list-* options cannot be combined with an operation or route options")
        return None
    if args.recipe is not None:
        if kinds or depth_given or picked:
            parser.error("--recipe cannot be combined with route operations, depth options, "
                         "--modulator, --target, --to-modulator or --to-target")
        try:
            recipe = resolve_recipe(args.recipe)
            return dataclasses.replace(recipe, suffix=args.name_suffix) if args.name_suffix is not None else recipe
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if len(kinds) > 1:
        parser.error("choose only one of --add-route, --remove-route, --copy-route, --re-route")
    if not kinds and not depth_given:
        parser.error(NO_OPERATION)
    try:
        change = None
        if depth_given:
            scale = args.scale_depth
            if args.invert_depth:
                scale = -(1.0 if scale is None else scale)
            change = Depth(args.set_depth, scale, args.shift_depth, args.min_depth, args.max_depth)
        kind = kinds[0] if kinds else "depth"
        if kind == "depth" and (args.to_modulator is not None or args.to_target is not None):
            parser.error("--to-modulator and --to-target need --copy-route or --re-route")
        return Step(kind, args.modulator, args.target, args.to_modulator, args.to_target, change, args.name_suffix)
    except (ValueError, OSError) as exc:  # PresetError
        parser.error(str(exc))


def is_preset_data(path: Path, head: bytes) -> bool:
    return path.suffix.lower() == ".pgtx" or head.startswith((b"PK\x03\x04", b"22 serialization::archive"))


def read_checked(path: Path) -> bytes:
    if path.stat().st_size > MAX_INPUT_BYTES:
        raise PresetError("Input file is too large")
    return path.read_bytes()


def print_modulators() -> int:
    width = max(len(name) for name, _ in MODULATORS)
    for name, what in MODULATORS:
        print(f"{name:<{width}}  {what}")
    print(f"{'AudioSrcN':<{width}}  audio sources (N is a number)")
    print(f"{'ControlSrcN':<{width}}  control sources (N is a number)")
    print(f"{'SrcN':<{width}}  older presets' sources (N is a number)")
    print(f"\nThese are the names Pigments 7 stores. {TESTED}")
    return 0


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
    operation = build_operation(parser, args)
    if args.list_modulators:
        return print_modulators()
    if args.list_recipes:
        return print_recipes()
    if args.input_path is None:
        parser.error("INPUT_PATH is required")
    allowed = None
    if args.targets_file is not None:
        try:
            allowed = load_targets(args.targets_file)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    if operation is not None and allowed is None and operation.needs_targets:
        parser.error("this operation writes a knob (parameter) name, so it needs --targets-file FILE "
                     "(make one with --list-targets)")
    if not args.input_path.exists():
        parser.error("input path does not exist")
    paths = (sorted(p for p in args.input_path.iterdir() if p.is_file())
             if args.input_path.is_dir() else [args.input_path])

    if args.list_targets:
        failures, names = 0, set()
        for path in paths:
            try:
                data = read_checked(path)
                if is_preset_data(path, data[:32]):
                    names |= list_targets(data)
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
                    knobs = sorted(summary[modulator])
                    print(f"  {modulator}: {len(knobs)} knob(s): {', '.join(knobs)}")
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
                package = convert_package(data, operation=operation, skip_conflicts=args.skip_conflicts,
                                          allowed_targets=allowed)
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
                result, routes = preset.convert(operation, allowed)
                if result is None:
                    print(f"SKIP {path.name}: {routes[0]}")
                    continue
                summary = f"{len(routes)} route(s): {', '.join(routes)} (raw output; not an importable PGTX)"
            target = (args.path or path.parent) / output_name(path, operation.name_suffix)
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
