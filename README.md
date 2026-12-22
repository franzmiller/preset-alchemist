# Preset Alchemist

*An unofficial preset toolkit for Arturia synths.*

Preset Alchemist is an independent project. It is **not affiliated with,
endorsed by, or sponsored by Arturia**. "Arturia" and "Pigments" are trademarks
of their owners, used here only to describe compatibility. No Arturia content is
included or distributed.

## What it does

A dependency-free Python 3.11+ command-line toolkit for editing the **modulation
routes** in Arturia Pigments 7 **PGTX presets and preset banks**:

- **Look first (read-only):** list which modulators route to which destinations.
- **Move routes** from one modulator to another (`LFO 2` to `Env 3`, `AT` to `Macro 1`, ...).
- **Change depth** of routes, in place or while moving them.
- **Retarget** routes at a different destination parameter.
- **Chain steps in recipes.** A bundled, pinned recipe, **`mpe-to-at`**, moves MPE slide
  routes (Pigments puts MPE slide on Macro 1) to aftertouch, the tool's original job.

There is **no default operation**: you always say what to do, so nothing is changed by
accident. Run with no operation to see the choices. Originals are never touched, and
existing output files are never overwritten.

**Use exports from Pigments for importable output.** Raw library files are not
PGTX packages. Renaming a raw file to `.pgtx` does not make it importable.

## Quick start

```sh
python pigments_at.py "My Bank.pgtx" --list-routes                           # look first
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --dry-run            # preview
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --output-folder out  # do it
python pigments_at.py --list-recipes                                         # bundled recipes
```

On Windows, `py` can be used instead of `python`. Quote paths containing spaces. A folder
as input is processed non-recursively. Import the resulting `.pgtx` through **Pigments'
Import menu**. Audition converted presets before relying on them.

## Options

| Option | Meaning |
| --- | --- |
| `INPUT_PATH` | a PGTX preset or bank, a raw preset file, or a folder of them |
| `--output-folder FOLDER` | folder for the new files (created if missing); default: beside each input |
| `--name-suffix TAG` | tag added to output preset and file names (default: the recipe's own, otherwise `_PA`) |
| `--dry-run` | show what would be written, write nothing |
| `--skip-conflicts` | leave out presets that conflict with an existing route, instead of rejecting the whole bank |
| `--recipe NAME_OR_FILE` | run a bundled recipe by name, or a TOML file given as a path ending in `.toml` |
| `--from-modulator M` | the modulator whose routes to edit |
| `--to-modulator M` | move the routes to this modulator |
| `--scale-depth FACTOR` | multiply route depth by FACTOR (negative flips polarity) |
| `--retarget-destination OLD NEW` | point routes at another destination parameter |
| `--destinations-file FILE` | allow-list of destinations that retargeting may write |
| `--list-routes`, `--list-destinations`, `--list-recipes` | read-only listings |

Option names are exact: abbreviations like `--output` are rejected, so `--output-folder`
(a folder) can never be confused with a file path. The bank builder uses
`--output-file` for the one file it creates.

### Move routes to another modulator

```sh
python pigments_at.py "My Bank.pgtx" --from-modulator "LFO 2" --to-modulator "Env 3"
python pigments_at.py "My Bank.pgtx" --from-modulator AT --to-modulator "Macro 1"      # reverse of mpe-to-at
python pigments_at.py "My Bank.pgtx" --from-modulator MW --to-modulator Velo --name-suffix _VeloMod
```

Known modulators: `AT`, `MW`, `Velo`, `KBD`, `EXP`, `S&H`, `Turing`, `Binary`, `Macro N`,
`LFO N`, `Env N`, `Env VCA`, `Func N`, `Comb N`, `AudioSrcN`, `ControlSrcN`, `SrcN`.
Existing routes from the target modulator to the same destination are conflicts, and
unknown route properties are errors. **Only Macro 1 to AT has been import-tested in
Pigments.** Other pairs change the same stored keys but are untested, so audition results.

### Change depth

```sh
python pigments_at.py "My Bank.pgtx" --from-modulator AT --scale-depth 0.5     # halve AT depth in place
python pigments_at.py "My Bank.pgtx" --from-modulator "LFO 1" --to-modulator "Env 3" --scale-depth -1   # move and invert
```

`--scale-depth` multiplies each route's depth, the -1.0 to +1.0 value shown in
Pigments, by a factor and clamps the result to that range. A negative factor flips
polarity. Only the route's own depth is scaled (not the sidechain amount), and a route at
depth 0.0 stays at 0.0. With `--from-modulator` but no `--to-modulator`, routes stay
where they are and only the depth changes. The stored encoding was measured from
controlled saves in Pigments (`stored = (depth + 1) / 2`, see `ARTURIA_FORMAT_NOTES.md`).
**Scaling is lightly tested**: the arithmetic matches presets saved by hand, and
halved, flipped and zeroed presets were import-checked in Pigments 7.

### Retarget destinations

`--retarget-destination OLD NEW` points routes at a different parameter, keeping each
route's modulator, depth, sidechain and on/off state:

```sh
python pigments_at.py "My Bank.pgtx" --list-destinations > destinations.txt
python pigments_at.py "My Bank.pgtx" --retarget-destination "F2 Cutoff" "F1 Cutoff" --destinations-file destinations.txt
python pigments_at.py "My Bank.pgtx" --retarget-destination "F2 Cutoff" "F1 Cutoff" --from-modulator "LFO 1" --destinations-file destinations.txt
```

A typo in a destination name would write a route Pigments silently ignores, so the new
destination must appear in an **allow-list** that you build from your own presets.
`--list-destinations` (read-only) prints every destination that has a route in the
inputs you give it, one per line. Run it over your own banks, save the output, and edit
it if you like (blank lines and `#` comments are ignored). The tool never ships such a
list, since it would be derived from Arturia's factory content.

- With `--from-modulator`, only that modulator's routes move. Without it, every route
  to the old destination moves.
- If the same modulator already routes to the new destination, that is a conflict
  (rejected, or omitted with `--skip-conflicts`). Other modulators are fine.
- Destinations differ in range and meaning. A depth that sounds right on one parameter
  may not on another, so audition results. Retargeting is not yet import-tested in Pigments.

### Recipes

A recipe is a small TOML file that chains several edits and applies them to every preset
in one run. Bundled recipes are run by name; your own by path:

```sh
python pigments_at.py --list-recipes
python pigments_at.py "My Bank.pgtx" --recipe mpe-to-at --output-folder out
python pigments_at.py "My Bank.pgtx" --recipe soft-aftertouch
python pigments_at.py "My Bank.pgtx" --recipe ./my-recipe.toml
```

`mpe-to-at` is the pinned one: with MPE on, Pigments maps MPE slide to Macro 1, and this
recipe moves those routes to aftertouch (`AT`), outputs tagged `_AT`. Disable MPE in
Pigments afterwards to free the Macro 1 knob. A recipe file looks like this:

```toml
name = "Soft aftertouch"                 # optional
description = "MPE slide to AT at 60% depth, mod wheel halved"   # optional
suffix = "_soft"                         # optional; default _PA
pinned = false                           # optional; pinned recipes are listed first

[[step]]
op = "move"                  # move routes from one modulator to another
source = "Macro 1"
target = "AT"
factor = 0.6                 # optional: scale only the routes that were moved

[[step]]
op = "scale"                 # edit every route of a modulator in place
source = "MW"
factor = 0.5

[[step]]
op = "retarget"              # point routes at another parameter (needs --destinations-file)
from = "F1 Cutoff"
to = "F2 Cutoff"
source = "LFO 1"             # optional: only this modulator's routes
```

- Steps run in order, each on the output of the one before. A step with nothing to do is
  skipped, and a preset is written only if some step changed it.
- A conflict in any step rejects the preset (or omits it with `--skip-conflicts`).
- `factor` on a `move` step scales only the routes it moves. A `scale` step scales every
  route of that modulator, including ones that arrived from an earlier step.
- Unknown keys, unknown modulators, bad numbers and oversized files are rejected rather
  than ignored. `--name-suffix` overrides the recipe's suffix. `--recipe` cannot be
  combined with `--from-modulator`, `--to-modulator`, `--scale-depth` or
  `--retarget-destination`.
- A bare name (no `/` and no `.toml`) only ever means a bundled recipe, so a stray file
  in the current folder can never shadow one. Recipes are plain data: they cannot run code.

### Output names, banks and conflicts

- Single presets and banks both produce **one new PGTX**, with the suffix appended to the
  file name and to each converted preset's display name. If a name already ends with the
  tag, a number is added (`Pad_PA` becomes `Pad_PA2`), so outputs never collide.
- A bank keeps its internal bank name. Presets with nothing to change are omitted from
  the output, rather than reimporting unchanged originals.
- By default, a conflicting existing route rejects the **entire package** and nothing is
  written. For a partial bank, explicitly request `--skip-conflicts`. It omits conflicted
  presets and prints their names and reasons. It never merges, overwrites, or silently
  discards existing routes.
- If nothing can be converted, no package is written. Unsupported or corrupt presets
  abort the package even with `--skip-conflicts`.
- Output ZIP entries are always uncompressed, as Pigments writes them.

## What changes

- Moving a route renames its key, for example
  `Modulations_WT1 FrameIndex_Macro 1_Amount` becomes
  `Modulations_WT1 FrameIndex_AT_Amount`. Retargeting renames the destination part
  instead. Scaling rewrites the depth value.
- Associated `SideChain` and `SideChainAmount` keys move with their primary route.
  Their values are preserved (a sidechain's own amount is not scaled).
- Explicit `Activated` flags also move with the route, preserving disabled routes.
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
  available for new assignments, rather than retaining its old destinations.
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
  on the same destination.
- **Manual import checks** of converted single presets and banks in Pigments 7.

These checks validate stored data, not audible behavior. Audition converted presets
before use, particularly presets saved by older Pigments versions.

## License

Copyright (C) 2026 Franz Miller. Code is licensed under **AGPL-3.0-or-later** (see `LICENSE`). Why AGPL: anyone who
runs a modified version as a network service must offer its users the source.
The license covers only this code. You remain bound by your own Arturia licenses,
and factory content is never shipped here. Please never submit Arturia content
(factory presets, banks, or audio) in issues or pull requests.
