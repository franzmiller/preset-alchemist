# Preset Alchemist

*An unofficial preset toolkit for Arturia synths. Tested on Pigments 7 only.*

Preset Alchemist is an independent project. It is **not affiliated with, endorsed by, or
sponsored by Arturia**. "Arturia" and "Pigments" are trademarks of their owners, used here
only to describe compatibility. No Arturia content is included or distributed.

## What it does

A command-line tool, with no dependencies beyond Python 3.11+, for editing the
**modulation routes** in Arturia Pigments 7 presets and banks. A *route* is one modulator
(`LFO 1`, `AT`, `Macro 1`, ...) driving one knob (parameter), with a *depth* from -1.0 to
+1.0, the number Pigments shows.

- **Look first:** list which modulators drive which knobs.
- **Route operations:** add, remove, copy, or re-route routes onto a different modulator
  and/or knob.
- **Depth changes:** set, scale, shift, limit or invert depth.
- **Recipes:** chain steps and run them in one pass. The pinned recipe, **`mpe-to-at`**,
  moves MPE slide routes to aftertouch, so presets built for MPE respond to a keyboard
  that only sends aftertouch. That was the tool's original job.

Nothing happens unless you choose an operation. Your original files are never modified,
and existing files are never overwritten.

**Start from files exported by Pigments.** Renaming a raw library file to `.pgtx` does not
make it importable.

## Supported software

- **Arturia Pigments 7**: presets and banks (`.pgtx`). This is the only thing tested.
- **Analog Lab V banks (`.labx`)**: Pigments presets inside are edited; other instruments'
  presets in the same bank are left out of the output and never modified.
- **Other Arturia synths** are not supported. Their files look similar, but their modulator
  and knob names differ and this tool does not know them. Other products' presets are
  refused with a message.

Use it on presets for software you are licensed to use. It does not remove or work around
any restriction or license check, and requests to do so are out of scope.

## Quick start

```sh
python pigments_at.py "My Bank.pgtx" --list-routes                  # look first
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --dry-run   # preview
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --path out  # do it
python pigments_at.py --list-recipes                                # bundled recipes
```

Quote paths containing spaces (on Windows, `py` works in place of `python`). A folder as
input is processed one level deep. Import the resulting `.pgtx` through Pigments' Import
menu, and listen to the results before relying on them.

## Operations

`--modulator` and `--target` say **which routes**. They are needed for route operations,
and are optional filters for depth changes (leave both out and a depth change applies to
every route). `--list-modulators` shows the modulator names Pigments uses.

### Route operations

```sh
# move every LFO 2 route to Env 3
python pigments_at.py "My Bank.pgtx" --re-route --modulator "LFO 2" --to-modulator "Env 3"

# point F2 Cutoff routes at F1 Cutoff (writing a knob name needs a targets file, see below)
python pigments_at.py "My Bank.pgtx" --list-targets > targets.txt
python pigments_at.py "My Bank.pgtx" --re-route --target "F2 Cutoff" --to-target "F1 Cutoff" --targets-file targets.txt

# copy aftertouch's F1 Cutoff route onto F2 Cutoff at half depth (the original stays)
python pigments_at.py "My Bank.pgtx" --copy-route --modulator AT --target "F1 Cutoff" --to-target "F2 Cutoff" --scale-depth 0.5 --targets-file targets.txt

# create a route (depth +0.25 unless you give --set-depth)
python pigments_at.py "My Bank.pgtx" --add-route --modulator "LFO 1" --target "F1 Cutoff" --set-depth 0.5 --targets-file targets.txt

# delete routes (give a modulator and/or a knob, never neither)
python pigments_at.py "My Bank.pgtx" --remove-route --modulator Velo --target "Amp Mod Amount"
```

A copied or re-routed route keeps its depth, sidechain and on/off state. Depth options
given alongside a route operation apply only to the routes it creates or moves.

- **Conflicts.** If the route you would create already exists (that modulator already
  drives that knob), the preset is rejected, or left out with `--skip-conflicts`. Nothing is
  merged or overwritten.
- **Targets file.** A mistyped knob name would write a route Pigments silently ignores, so
  any knob name the tool *writes* (`--add-route`'s target, or `--to-target`) must appear in
  a list you build from your own presets: `--list-targets` prints every knob that has a
  route, one per line (blank lines and `#` comments are ignored when reading the file).
  The tool ships no such list, because it would come from Arturia's factory content.
- Knobs differ in range and meaning, so a route that suits one may not suit another.

### Depth changes

```sh
python pigments_at.py "My Bank.pgtx" --scale-depth 0.5                       # halve every route
python pigments_at.py "My Bank.pgtx" --scale-depth 0.5 --modulator AT        # halve only AT routes
python pigments_at.py "My Bank.pgtx" --min-depth -0.6 --max-depth 0.6        # nothing stronger than 0.6
python pigments_at.py "My Bank.pgtx" --shift-depth -0.1 --target "F1 Cutoff" # 0.1 less on one knob
python pigments_at.py "My Bank.pgtx" --set-depth 0.5 --modulator "LFO 1"     # fixed depth
python pigments_at.py "My Bank.pgtx" --invert-depth --modulator MW           # flip polarity
```

Scale, shift and the limits can be combined; they apply in that order, and the result
stays within -1.0 to +1.0. `--set-depth` replaces the depth and cannot be combined with
scale or shift. `--max-depth` only lowers positive depths and `--min-depth` only raises
negative ones, so use both to cap strength in both directions. A route's sidechain amount
is left alone. A route at depth 0.0 has nothing stored, so scaling leaves it at zero while
`--set-depth` or `--shift-depth` gives it a value.

### Recipes

A recipe is a small TOML file that chains steps and applies them to every preset in one
run. Run a bundled recipe by name, or your own by path:

```sh
python pigments_at.py --list-recipes
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --path out
python pigments_at.py "My Bank.pgtx" --recipe ./my-recipe.toml
```

`mpe-to-at` moves routes from Macro 1, where Pigments puts MPE slide, to aftertouch (`AT`).
Turn MPE off in Pigments afterwards to free the Macro 1 knob. A recipe looks like this:

```toml
name = "Soft aftertouch"             # optional
description = "MPE slide to AT at 60% depth, mod wheel halved"   # optional
suffix = "_soft"                     # optional; default _PA
pinned = false                       # optional; pinned recipes are listed first

[[step]]
op = "reroute"                       # add, remove, copy, reroute or depth
modulator = "Macro 1"                # which routes: a modulator and/or a target (knob)
to_modulator = "AT"                  # where they go (to_target for a knob)
scale_depth = 0.6                    # optional; applies only to the routes that moved

[[step]]
op = "depth"                         # change existing routes in place
modulator = "MW"
scale_depth = 0.5
```

Depth keys are `set_depth`, `scale_depth`, `shift_depth`, `min_depth`, `max_depth` and
`invert_depth`. Each `op` accepts only its own keys: `add` takes `modulator`, `target` and
`set_depth`; `remove` takes `modulator` and `target`; `copy` and `reroute` add `to_modulator`,
`to_target` and the depth keys; `depth` takes `modulator`, `target` and the depth keys.

- Steps run in order, each on the result of the one before. A step with nothing to do is
  skipped, and a preset is written only if some step changed it.
- A recipe is plain data and cannot run code. Unknown keys, modulators and bad numbers are
  rejected, not ignored.
- A bare name (no `/`, no `.toml`) always means a bundled recipe, so a stray file in the
  current folder can never take its place.

## Options

| Option | Meaning |
| --- | --- |
| `INPUT_PATH` | a preset or bank, or a folder of them |
| `--path FOLDER` | where to write the new files (created if missing); default: beside each input |
| `--name-suffix TAG` | tag added to output names (default: the recipe's own, otherwise `_PA`) |
| `--dry-run` | show what would be written, write nothing |
| `--skip-conflicts` | leave out presets that would collide with an existing route, instead of rejecting the bank |
| `--add-route`, `--remove-route`, `--copy-route`, `--re-route` | route operations (choose one) |
| `--recipe NAME_OR_FILE` | run a bundled recipe, or a `.toml` file by path |
| `--modulator`, `--target` | which routes |
| `--to-modulator`, `--to-target` | the new modulator / knob, for copy and re-route |
| `--targets-file FILE` | the knob names that may be written |
| `--set-depth`, `--scale-depth`, `--shift-depth`, `--min-depth`, `--max-depth`, `--invert-depth` | depth changes |
| `--list-routes`, `--list-targets`, `--list-modulators`, `--list-recipes` | read-only listings |

Option names must be spelled in full; abbreviations are rejected.

## Output and safety

- The result is **one new file** per input, with the tag added to the file name and to each
  edited preset's name. If a name already ends in the tag, a number is added
  (`Pad_PA` becomes `Pad_PA2`), so outputs never collide with their inputs.
- Presets with nothing to change are left out of a bank's output, and a bank keeps its own
  name. If nothing changes, no file is written.
- A conflict rejects the **whole bank** unless you ask for `--skip-conflicts`, which leaves
  out the conflicted presets and says why. A corrupt or unrecognized preset stops work on that file.
- Everything else in a preset is carried over unchanged: sounds, embedded samples, metadata
  and other routes. Packages are written the way Pigments writes them (uncompressed
  entries), which Pigments requires.
- The tool refuses oversized or malformed input rather than guessing.

## Limitations

- Developed against Pigments 7.0.1.6772, including presets saved by earlier 7.0 builds.
- **Checked by hand in Pigments 7, on a small set of presets:** importing banks, `mpe-to-at`,
  depth changes, and add, copy, remove and re-route. Those checks show that files import, not
  that they sound right: audition your results.
- Edits apply to a modulator used as a route's main source. A modulator used as another
  route's *sidechain* is stored as a number that is not decoded, so it is not changed.
- `mpe-to-at` assumes your Macro 1 routes are MPE slide. The tool cannot tell. Aftertouch
  and MPE slide can also respond differently, so the same depth may not feel the same.
- Whether MPE is on is not stored in presets, so the tool cannot turn it off for you.

## Bank builder (experimental)

`factory_bank.py` copies raw library presets into one user bank, replacing repetitive
Save As and export steps. The copies keep their names, authors, routes and sound data.

```sh
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank-name "Factory Copies" --output-file Factory_Copies.pgtx --dry-run
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank-name "Factory Copies" --output-file Factory_Copies.pgtx
```

It needs the original samples already installed on the machine you import into (it does
not bundle or find them), so it is for copying your own installed library, not for making
a sound pack to share. Import a small test bank first and compare it with the originals.

## Development

```sh
python -m unittest discover -s tests -v     # run from the repository root
```

CI runs the tests on Linux and Windows. The tests use synthetic files only; Arturia content
is never bundled. Optional integration tests read your own exports from the paths in
`PIGMENTS_TEST_PRESETS`, `PIGMENTS_TEST_EXPORT` and `PIGMENTS_TEST_BANK`, and are skipped
when those are unset. Keep such files out of the repository.

```
preset_alchemist/
  core/               format-agnostic: archive reader, safe ZIP handling
  products/pigments/  Pigments 7: preset parsing, route operations, recipes, bank builder
  cli.py              command line
```

Another synth would be added as a sibling of `products/pigments/`. How the file format was
worked out is in `ARTURIA_FORMAT_NOTES.md`.

## License

Copyright (C) 2026 Franz Miller. Licensed under **AGPL-3.0-or-later** (see `LICENSE`): anyone
who runs a modified version as a network service must offer its users the source. The
license covers only this code. You remain bound by your own Arturia licenses, and factory
content is never shipped here. Please never submit Arturia content (factory presets, banks
or audio) in issues or pull requests.
