# Preset Alchemist

*An unofficial preset toolkit for Arturia synths. Tested on Pigments 7 only.*

Preset Alchemist is an independent project. It is **not affiliated with,
endorsed by, or sponsored by Arturia**. "Arturia" and "Pigments" are trademarks
of their owners, used here only to describe compatibility. No Arturia content is
included or distributed.

## What it does

A dependency-free Python 3.11+ command-line toolkit for editing the **modulation routes**
in Arturia Pigments 7 **PGTX presets and preset banks**. A *route* is one modulator
(`LFO 1`, `AT`, `Macro 1`, ...) driving one knob (parameter), with a *depth* from -1.0 to
+1.0, the number Pigments shows.

- **Look first (read-only):** list which modulators drive which knobs.
- **Route operations:** add a route, remove routes, copy routes, or re-route them onto a
  different modulator and/or knob.
- **Depth changes:** set, scale, shift, limit or invert route depth.
- **Recipes:** chain steps and run them in one pass. A bundled, pinned recipe,
  **`mpe-to-at`**, moves MPE slide routes (Pigments puts MPE slide on Macro 1) to
  aftertouch, the tool's original job.

There is **no default operation**: you always say what to do, so nothing is changed by
accident. Run with no operation to see the choices. Originals are never touched, and
existing output files are never overwritten.

**Use exports from Pigments for importable output.** Raw library files are not PGTX
packages. Renaming a raw file to `.pgtx` does not make it importable.

## Supported software

- **Tested: Arturia Pigments 7** (7.0.1.6772) presets and banks (`.pgtx`). Nothing else has
  been tested.
- **Analog Lab V banks (`.labx`)** use the same package layout. Pigments presets inside one
  are edited, and presets for other engines in the same bank are left out of the output
  (with a message), never modified. A few edited Pigments presets were reported to load in
  Analog Lab V without an error; whether they behave correctly there has not been checked.
- **Other Arturia synths** share the file container, but their modulator and knob names
  differ and this tool does not know them, so they are not supported. Analog Lab V's own
  presets use a similar naming convention with a different layout (a fixed grid of routes,
  with long modulator names): see `ARTURIA_FORMAT_NOTES.md`. A non-Pigments preset is
  refused with a clear message.
- `--list-modulators` prints the modulator names Pigments uses, and `--list-targets` lists
  the knob names found in your own presets.

## Quick start

```sh
python pigments_at.py "My Bank.pgtx" --list-routes                          # look first
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --dry-run           # preview
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --path out          # do it
python pigments_at.py --list-recipes                                        # bundled recipes
```

On Windows, `py` can be used instead of `python`. Quote paths containing spaces. A folder
as input is processed non-recursively. Import the resulting `.pgtx` through **Pigments'
Import menu**. Audition edited presets before relying on them.

## Options

| Option | Meaning |
| --- | --- |
| `INPUT_PATH` | a PGTX preset or bank, a raw preset file, or a folder of them |
| `--path FOLDER` | where to write the new files (a folder, created if missing); default: beside each input |
| `--name-suffix TAG` | tag added to output preset and file names (default: the recipe's own, otherwise `_PA`) |
| `--dry-run` | show what would be written, write nothing |
| `--skip-conflicts` | leave out presets whose result would collide with an existing route, instead of rejecting the whole bank |
| **Route operations** (choose one) | |
| `--add-route` | create the route `--modulator` to `--target` |
| `--remove-route` | delete the routes picked by `--modulator` and/or `--target` |
| `--copy-route` | duplicate the picked routes onto `--to-modulator` and/or `--to-target` |
| `--re-route` | move the picked routes onto `--to-modulator` and/or `--to-target` |
| `--recipe NAME_OR_FILE` | run a bundled recipe by name, or a TOML file given as a path ending in `.toml` |
| **Which routes** (needed with route operations; optional filters for depth changes) | |
| `--modulator NAME` | the modulator a route comes from |
| `--target KNOB` | the knob (parameter) a route drives |
| `--to-modulator NAME`, `--to-target KNOB` | the new modulator / knob, for `--copy-route` and `--re-route` |
| `--targets-file FILE` | allow-list of knob names that may be written (see below) |
| **Depth** (-1.0 to +1.0) | |
| `--set-depth V` | set the depth to V |
| `--scale-depth F` | multiply by F (0.5 halves it; negative flips polarity) |
| `--shift-depth A` | add A (negative subtracts) |
| `--min-depth V`, `--max-depth V` | raise depths below V up to V; lower depths above V down to V |
| `--invert-depth` | flip polarity |
| **Read-only** | |
| `--list-routes`, `--list-targets`, `--list-modulators`, `--list-recipes` | show routes, knob names, modulator names, or recipes |

Option names are exact: abbreviations are rejected. The bank builder (`factory_bank.py`)
uses `--bank-name` and `--output-file` (the one `.pgtx` file it creates).

`--modulator` and `--target` only matter for route operations and as optional filters:
a depth option on its own applies to **every** route in each preset, and adding
`--modulator AT` or `--target "F1 Cutoff"` narrows it.

Known modulators (the names Pigments stores; run `--list-modulators` for descriptions): `AT`,
`MW`, `Velo`, `KBD`, `EXP`, `Env VCA`, `Env 2`, `Env 3`, `LFO 1`-`3`, `Func 1`-`3`, `Turing`, `S&H`,
`Binary`, `Comb 1`-`3`, `Macro 1`-`4`, plus `AudioSrcN`, `ControlSrcN`, `SrcN` in some presets.

### Route operations

```sh
# move every LFO 2 route to Env 3
python pigments_at.py "My Bank.pgtx" --re-route --modulator "LFO 2" --to-modulator "Env 3"

# point F2 Cutoff routes at F1 Cutoff instead (writing a knob name needs a targets file)
python pigments_at.py "My Bank.pgtx" --list-targets > targets.txt
python pigments_at.py "My Bank.pgtx" --re-route --target "F2 Cutoff" --to-target "F1 Cutoff" --targets-file targets.txt

# duplicate aftertouch's F1 Cutoff route onto F2 Cutoff, at half depth (the original stays)
python pigments_at.py "My Bank.pgtx" --copy-route --modulator AT --target "F1 Cutoff" --to-target "F2 Cutoff" --scale-depth 0.5 --targets-file targets.txt

# create a route (depth +0.25 unless --set-depth is given; it never exists beforehand)
python pigments_at.py "My Bank.pgtx" --add-route --modulator "LFO 1" --target "F1 Cutoff" --set-depth 0.5 --targets-file targets.txt

# delete routes (give a modulator and/or a knob, never neither)
python pigments_at.py "My Bank.pgtx" --remove-route --modulator Velo --target "Amp Mod Amount"
```

Selection works the same way everywhere: `--modulator` and `--target` are filters, and
leaving one out matches any. A route keeps its depth, sidechain and on/off state when it is
copied or re-routed. Depth options given with `--copy-route`, `--re-route` or
`--add-route` apply only to the routes that were created or moved.

- **Conflicts.** If the new route already exists (the same modulator already drives that
  knob), the preset is rejected, or left out with `--skip-conflicts`. Several routes that
  would collapse onto one are a conflict too. Nothing is merged or overwritten.
- **The targets file.** A typo in a knob name would write a route Pigments silently ignores,
  so a knob name that is *written* (`--add-route`'s target, or `--to-target`) must appear in
  an allow-list built from your own presets. `--list-targets` (read-only) prints every knob
  that has a route in the inputs you give it, one per line. Run it over your own banks, save
  the output, and edit it if you like (blank lines and `#` comments are ignored). The tool
  never ships such a list, since it would be derived from Arturia's factory content.
- Knobs differ in range and meaning, so a route that suits one knob may not suit another.
  Audition results. Only Macro 1 to AT, and a few depth changes, have been import-checked in
  Pigments; the other operations rewrite the same stored values and are lightly tested.

### Depth changes

```sh
python pigments_at.py "My Bank.pgtx" --scale-depth 0.5                       # halve every route
python pigments_at.py "My Bank.pgtx" --scale-depth 0.5 --modulator AT        # halve only AT routes
python pigments_at.py "My Bank.pgtx" --min-depth -0.6 --max-depth 0.6        # nothing stronger than 0.6 either way
python pigments_at.py "My Bank.pgtx" --shift-depth -0.1 --target "F1 Cutoff" # 0.1 less on one knob
python pigments_at.py "My Bank.pgtx" --set-depth 0.5 --modulator "LFO 1"     # fixed depth
python pigments_at.py "My Bank.pgtx" --invert-depth --modulator MW           # flip polarity
```

Scale, shift and the limits can be combined; they apply in that order (scale, then shift,
then min/max), and the result always stays within -1.0 to +1.0. `--set-depth` replaces the
depth and cannot be combined with scale or shift. `--max-depth` only lowers positive
depths, and `--min-depth` only raises negative ones, so use both to cap strength both ways.
Only a route's own depth changes (a sidechain's amount is left alone). A route at depth 0.0
has no stored value, so scaling leaves it alone, while `--set-depth` or `--shift-depth` gives
it one. The stored encoding was measured from controlled saves in Pigments
(`stored = (depth + 1) / 2`, see `ARTURIA_FORMAT_NOTES.md`).

### Recipes

A recipe is a small TOML file that chains steps and applies them to every preset in one
run. Bundled recipes are run by name; your own by path:

```sh
python pigments_at.py --list-recipes
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --path out
python pigments_at.py "My Bank.pgtx" --recipe soft-aftertouch
python pigments_at.py "My Bank.pgtx" --recipe ./my-recipe.toml
```

`mpe-to-at` is the pinned one: with MPE on, Pigments maps MPE slide to Macro 1, and this
recipe moves those routes to aftertouch (`AT`), with outputs tagged `_AT`. Disable MPE in
Pigments afterwards to free the Macro 1 knob. A recipe file looks like this:

```toml
name = "Soft aftertouch"                 # optional
description = "MPE slide to AT at 60% depth, mod wheel halved"   # optional
suffix = "_soft"                         # optional; default _PA
pinned = false                           # optional; pinned recipes are listed first

[[step]]
op = "reroute"               # add, remove, copy, reroute or depth
modulator = "Macro 1"        # which routes: a modulator and/or a target (knob)
to_modulator = "AT"          # where they go (to_target for a knob)
scale_depth = 0.6            # optional; applies only to the routes that were moved

[[step]]
op = "depth"                 # change the depth of existing routes in place
modulator = "MW"
scale_depth = 0.5

[[step]]
op = "add"                   # create a route (needs --targets-file)
modulator = "LFO 1"
target = "F1 Cutoff"
set_depth = 0.5
```

Depth keys: `set_depth`, `scale_depth`, `shift_depth`, `min_depth`, `max_depth`,
`invert_depth`. Each `op` accepts only its own keys: `add` takes `modulator`, `target`,
`set_depth`; `remove` takes `modulator`, `target`; `copy` and `reroute` take those plus
`to_modulator`, `to_target` and the depth keys; `depth` takes `modulator`, `target` and the
depth keys.

- Steps run in order, each on the output of the one before. A step with nothing to do is
  skipped, and a preset is written only if some step changed it.
- A conflict in any step rejects the preset (or omits it with `--skip-conflicts`).
- A depth key on `copy`/`reroute`/`add` affects only the routes that step creates or moves.
  A `depth` step affects every route its selection matches, including ones an earlier
  step moved or added.
- Unknown keys, unknown modulators, bad numbers and oversized files are rejected rather
  than ignored. `--name-suffix` overrides the recipe's suffix. `--recipe` cannot be combined
  with route operations, depth options or `--modulator`/`--target`.
- A bare name (no `/` and no `.toml`) only ever means a bundled recipe, so a stray file in
  the current folder can never shadow one. Recipes are plain data: they cannot run code.

### Output names, banks and conflicts

- Single presets and banks both produce **one new PGTX**, with the suffix appended to the
  file name and to each edited preset's display name. If a name already ends with the tag,
  a number is added (`Pad_PA` becomes `Pad_PA2`), so outputs never collide.
- A bank keeps its internal bank name. Presets with nothing to change are omitted from the
  output, rather than reimporting unchanged originals.
- By default, a conflict rejects the **entire package** and nothing is written. For a
  partial bank, explicitly request `--skip-conflicts`. It omits conflicted presets and
  prints their names and reasons. It never merges, overwrites, or silently discards
  existing routes.
- If nothing can be changed, no package is written. Unsupported or corrupt presets abort
  the package even with `--skip-conflicts`.
- Output ZIP entries are always uncompressed, as Pigments writes them.

## What changes

- Re-routing renames a route's keys, for example `Modulations_WT1 FrameIndex_Macro 1_Amount`
  becomes `Modulations_WT1 FrameIndex_AT_Amount`. Copying and adding write new keys and
  update the preset's parameter count; removing deletes keys and updates it. Depth changes
  rewrite the depth value.
- Associated `SideChain` and `SideChainAmount` keys travel with their route. Their values
  are preserved (a sidechain's own amount is not changed by depth options).
- Explicit `Activated` flags also travel with the route, preserving disabled routes.
- The displayed preset name gains the suffix, using the correct byte-length prefix.

All other preset bytes are retained, including embedded binary data, sample references,
bank/author metadata, save-version metadata, and other modulators and macros. A route
that would collide with an existing one causes the whole preset to be rejected; values
are never silently combined or overwritten.

PGTX files are ZIP archives. The tool preserves the package hierarchy and
rebuilds ZIP sizes/checksums. Entries are always written uncompressed (STORED), as
Pigments itself does; Pigments refused to import a bank with compressed entries.
Embedded audio asset archives are length-validated and preserved byte-for-byte,
including repeated asset references. Auxiliary package resources are copied
unchanged. Converted preset entry filenames gain the suffix to match the display names.

## Scope and current limitations

- This is an early implementation developed against **Pigments 7.0.1.6772**
  (it also reads presets saved by 7.0.0.x). It supports the
  `Pigments/User/<bank>/<preset>` package layout that Pigments exports, including
  serialized bank-image resources, older numeric tables without the aftertouch-curve
  parameter, and older binary table metadata. Unknown layouts are rejected.
- The legacy raw-file workflow remains available, but outputs raw files, **not
  importable packages**. The CLI labels these outputs explicitly. Export presets
  or a bank from Pigments and pass the resulting PGTX to the converter instead.
- For `mpe-to-at`: Macro 1 is not always an expression source. Use it on presets whose
  Macro 1 assignments really are MPE slide. The tool cannot infer that intention.
- Edits apply to a modulator used as a **primary modulation source**. Numeric source
  selectors elsewhere, such as a modulator used as the secondary sidechain of another
  route, are not decoded or remapped. Existing sidechains are preserved.
- Enable MPE is not stored in presets (compared presets saved with it on and off). Disable it manually
  in Pigments to release the Macro 1 knob. Moving its routes leaves that knob
  available for new assignments, rather than retaining its old knob assignments.
- AT and MPE Slide can have different response curves and semantics. The tool
  preserves numeric amounts; it does not claim identical expression for every
  controller or preset. Disabling MPE can also remove per-note pitch/slide support.
- Archive validation cannot prove Pigments will load or play the result correctly.
  A generated PGTX must still be imported and auditioned in Pigments before broad
  use. Output filename protection does not prevent Pigments itself from prompting
  to replace an identically named preset already in your library.

## Automated factory copies: experimental bank builder

`factory_bank.py` creates a PGTX user bank directly from raw library presets,
replacing repetitive Save As and export operations. It changes the bank name and
factory/user flag, as verified against presets saved natively with Save As. Preset
names, authors, modulation assignments, sound parameters, binary data, and original
provenance metadata are retained. Legacy type/style metadata is also supported.

```sh
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank-name "Factory Copies" --output-file "Factory_Copies.pgtx" --dry-run
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank-name "Factory Copies" --output-file "Factory_Copies.pgtx"
python pigments_at.py "Factory_Copies.pgtx" --recipe mpe-to-at --skip-conflicts
```

The builder also accepts several individual raw filenames. It outputs one bank,
refuses duplicate preset names and existing output files, and leaves all source
files untouched. Folder input is non-recursive; unsupported files abort the build.
No Pigments application or UI automation is needed to construct the bank.

**This builder is experimental pending import/playback confirmation.** For raw
presets without an asset archive it adds an empty exported asset collection. It
relies on the referenced factory resources already being installed on the importing
computer; it does not locate or bundle missing samples/wavetables. Existing embedded
assets, if present, are preserved. This is intended for copying your installed
factory library, not making a portable sound pack for a different installation.

Suggested first test: build a small bank from a handful of presets, import it, and
compare each copy with its factory original, checking for missing resources and
matching sound. Editing routes is deliberately a separate step, so any copy/import
issue is isolated.

## Layout

```
preset_alchemist/
  core/               product-agnostic: Boost-archive reader, ZIP limits and safe names
  products/pigments/  Pigments 7 adapter: preset parsing, route rules, packages, bank builder
  cli.py              command line
pigments_at.py, factory_bank.py   thin entry points, so the commands above keep working
```

Another synth would add a sibling folder under `products/` and reuse `core/`.

## Development

```sh
python -m unittest discover -s tests -v
```

Run tests from the repository root (they import the modules from the current
directory, so `python -I` will not find them). CI runs them on Linux and Windows.

Tests use synthetic archives. Arturia factory presets are not bundled.
An optional integration test accepts a local collection through the
`PIGMENTS_TEST_PRESETS` environment variable. For example, on Linux/macOS:

```sh
PIGMENTS_TEST_PRESETS="/path/to/Pigments 7.0" python -m unittest discover -s tests -v
```

`PIGMENTS_TEST_EXPORT` optionally points to a native single-preset PGTX export of
a preset whose Macro 1 route you moved to AT by hand in Pigments. That test restores
the original route in memory, runs the package converter, and checks that the output
matches the native export exactly apart from the preset name, and that embedded
audio assets are preserved.

`PIGMENTS_TEST_BANK` optionally points to a native multi-preset test bank. It checks
preservation of converted presets and assets, handling of a preset with an existing
AT conflict, and user-copy metadata against native Save As results. These files are
your own Arturia exports and must not be committed or shared.

### Validation

- **Automated tests** (synthetic fixtures only) cover parsing, the conversion rules,
  conflicts, ZIP round trips, malformed and hostile input, resource limits and CLI
  output protection. They run in CI on Linux and Windows.
- **Integration tests** (optional, using your own exports) check that conversion
  changes only the route keys, activation flags, sidechain fields and the preset
  name. Every other numeric parameter, the binary tables and embedded assets stay
  byte-identical, and the output matches a route move made by hand in Pigments.
- **Batch runs** over a large personal library of factory presets parsed with no
  unsupported layouts, older formats included. About nine in ten presets converted.
  The rest were omitted because they had no Macro 1 routes or already had an AT route
  on the same knob.
- **Manual import checks** of converted single presets and banks in Pigments 7.

These checks validate stored data, not audible behavior. Audition converted presets
before use, particularly presets saved by older Pigments versions.

## License

Copyright (C) 2026 Franz Miller. Code is licensed under **AGPL-3.0-or-later** (see `LICENSE`). Why AGPL: anyone who
runs a modified version as a network service must offer its users the source.
The license covers only this code. You remain bound by your own Arturia licenses,
and factory content is never shipped here. Please never submit Arturia content
(factory presets, banks, or audio) in issues or pull requests.
