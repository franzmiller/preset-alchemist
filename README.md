# Preset Alchemist

*An unofficial preset toolkit for Arturia synths.*

Preset Alchemist is an independent project. It is **not affiliated with,
endorsed by, or sponsored by Arturia**. "Arturia" and "Pigments" are trademarks
of their owners, used here only to describe compatibility. No Arturia content is
included or distributed.

## Pigments AT converter

A dependency-free Python 3.11+ command-line tool that moves **Macro 1/MPE
modulation routes to AT** in Arturia Pigments 7 **PGTX presets and preset banks**.

Each converted single-preset PGTX produces **one new PGTX**, with `_AT` appended
to its filename and the preset's internal display name. A bank PGTX produces
**one bank PGTX** containing its converted presets, each suffixed `_AT`.
Originals are untouched. Existing output files are never overwritten. No report
files or backup copies are generated.

**Use exports from Pigments for importable output.** Raw library files are not
PGTX packages. Renaming a raw file to `.pgtx` does not make it importable.

## Usage

```sh
python pigments_at.py "/path/to/My Preset.pgtx" --dry-run
python pigments_at.py "/path/to/My Preset.pgtx" --output "/path/to/converted"
python pigments_at.py "/path/to/My Bank.pgtx" --output "/path/to/converted"
python pigments_at.py "/path/to/exported-packages" --output "/path/to/converted"
```

On Windows, `py` can be used instead of `python`. Quote paths containing spaces.
Folders are processed non-recursively. Without `--output`, new files are placed
beside the originals. If an output already exists, select a different output
folder rather than overwriting it.

Import the resulting `.pgtx` through **Pigments' Import menu**. Single-preset and
bank imports have been checked by hand in Pigments 7. Audition converted presets
before relying on them.

### Any modulation source to any other

The default rule is `Macro 1` -> `AT`. Use `--source` and `--target` to move every
route from one modulation source to another, for example:

```sh
python pigments_at.py "My Bank.pgtx" --source "LFO 2" --target "Env 3"
python pigments_at.py "My Bank.pgtx" --source AT --target "Macro 1"   # reverse
python pigments_at.py "My Bank.pgtx" --source MW --target Velo --suffix _VeloMod
python pigments_at.py "My Bank.pgtx" --source AT --scale 0.5            # halve AT depth in place
python pigments_at.py "My Bank.pgtx" --source "LFO 1" --target "Env 3" --scale -1   # move and invert
```

**Scaling depth (`--scale`).** Multiplies each route's depth, the -1.0 to +1.0 value
shown in Pigments, by a factor and clamps the result to that range. A negative factor
flips polarity. Only the route's `Amount` is scaled (not the sidechain amount), and a
route at depth 0.0 stays at 0.0. With `--source` but no `--target`, routes stay where
they are and only the scale is applied. The stored encoding was measured from
controlled saves in Pigments (`stored = (depth + 1) / 2`, see
`ARTURIA_FORMAT_NOTES.md`). **Scaling is lightly tested**: the arithmetic matches
presets saved by hand, and scaled presets (halved, polarity-flipped and zeroed) were
import-checked in Pigments 7. Coverage is still small, so audition results.

**Output names.** Plain Macro 1 -> AT keeps the `_AT` suffix. Every other rule uses
the neutral tag `_PA`. Override with `--suffix`. If a name already ends with the tag,
a number is added (`Pad_PA` becomes `Pad_PA2`) so outputs never collide with their inputs.

Known sources: `AT`, `MW`, `Velo`, `KBD`, `EXP`, `S&H`, `Turing`, `Binary`,
`Macro N`, `LFO N`, `Env N`, `Env VCA`, `Func N`, `Comb N`, `AudioSrcN`,
`ControlSrcN`, `SrcN`. Outputs get a suffix of `_<target>` (spaces removed) unless
`--suffix` is given. The same safety rules apply: existing routes on the target
source for the same destination are conflicts, and unknown route properties are
errors. **Only Macro 1 -> AT has been import-tested in Pigments.** Other rules
change the same stored keys but are untested, so audition results before use.

To see what a preset or bank contains before choosing a rule, run
`python pigments_at.py "My Bank.pgtx" --inspect`. It is read-only: it lists each
modulation source and the destinations it routes to, and writes nothing.

### Retargeting destinations

`--retarget FROM TO` points routes at a different parameter, keeping each route's
source, depth, sidechain and on/off state:

```sh
python pigments_at.py "My Bank.pgtx" --list-destinations > destinations.txt
python pigments_at.py "My Bank.pgtx" --retarget "F2 Cutoff" "F1 Cutoff" --destinations destinations.txt
python pigments_at.py "My Bank.pgtx" --retarget "F2 Cutoff" "F1 Cutoff" --source "LFO 1" --destinations destinations.txt
```

A typo in a destination name would write a route Pigments silently ignores, so the new
destination must appear in an **allow-list** that you build from your own presets.
`--list-destinations` (read-only) prints every destination that has a route in the
inputs you give it, one per line. Run it over your own banks, save the output, and
edit it if you like (blank lines and `#` comments are ignored). The tool never ships
such a list, since it would be derived from Arturia's factory content.

- With `--source`, only that source's routes move. Without it, every route to the old
  destination moves.
- If the same source already routes to the new destination, that is a conflict
  (rejected, or omitted with `--skip-conflicts`). Other sources are fine.
- Destinations differ in range and meaning. A depth that sounds right on one
  parameter may not on another, so audition results. Retargeting is not yet
  import-tested in Pigments.
- Recipes can retarget too (`op = "retarget"`, with `from`, `to` and optional
  `source`); run them with `--destinations`.

### Recipes

A recipe is a small TOML file that chains several edits and applies them to every
preset in one run:

```toml
name = "Soft aftertouch"     # optional
suffix = "_soft"             # optional; default _PA

[[step]]
op = "move"                  # move routes from one source to another
source = "Macro 1"
target = "AT"
factor = 0.6                 # optional: scale only the routes that were moved

[[step]]
op = "scale"                 # edit every route of a source in place
source = "MW"
factor = 0.5
```

```sh
python pigments_at.py "My Bank.pgtx" --recipe recipes/soft-aftertouch.toml --dry-run
python pigments_at.py "My Bank.pgtx" --recipe recipes/soft-aftertouch.toml --output out
```

- Steps run in order, each on the output of the one before. A step with nothing to
  do is skipped, and a preset is written only if some step changed it.
- A conflict in any step rejects the preset (or omits it with `--skip-conflicts`),
  exactly as for a single rule.
- `factor` on a `move` step scales only the routes it moves. A `scale` step scales
  every route of that source, including ones that arrived from an earlier step.
- Unknown keys, unknown sources, bad numbers and oversized files are rejected rather
  than ignored. `--suffix` overrides the recipe's suffix. `--recipe` cannot be
  combined with `--source`, `--target` or `--scale`.
- Examples are in `recipes/`. Recipes are plain data: they cannot run code.

### Banks and conflicts

- Bank package filenames gain the suffix (`_AT` or `_PA`); their internal bank names are retained.
  Converted presets carry the suffix, so they remain identifiable in that bank.
- Presets without routes from the chosen source are omitted from the output, rather
  than reimporting unchanged original presets.
- By default, a conflicting existing AT assignment rejects the **entire package**,
  and no output is written. For a partial bank, explicitly request:

  ```sh
  python pigments_at.py "My Bank.pgtx" --skip-conflicts
  ```

  This omits conflicted presets and prints their names/reasons. It does not merge,
  overwrite, or silently discard their existing AT routes.
- If nothing can be converted, no package is written.
- Unsupported/corrupt presets abort the package even with `--skip-conflicts`.

## What changes

- Routing keys such as `Modulations_WT1 FrameIndex_Macro 1_Amount` become
  `Modulations_WT1 FrameIndex_AT_Amount`.
- Associated `SideChain` and `SideChainAmount` keys move with their primary route.
  Their values are preserved, as are modulation amounts.
- Explicit `Activated` flags also move with the route, preserving disabled routes.
- The displayed preset name gains the suffix, using the correct byte-length prefix.

All other preset bytes are retained, including embedded binary data, sample references,
bank/author metadata, save-version metadata, and other macros. Existing AT routes
that would collide cause the entire preset conversion to be rejected; values are
not silently combined or overwritten.

PGTX files are ZIP archives. The converter preserves the package hierarchy and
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
- Macro 1 is not always an expression source. Choose presets whose Macro 1
  assignments you actually want moved to AT. The tool cannot infer that intention.
- This converts Macro 1 used as a **primary modulation source**. Numeric source
  selectors elsewhere, including Macro 1 used as the secondary sidechain of
  another route, are not decoded or remapped. Existing sidechains are preserved.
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
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank "Factory Copies" --output "Factory_Copies.pgtx" --dry-run
python factory_bank.py "/path/to/raw/Pigments 7.0" --bank "Factory Copies" --output "Factory_Copies.pgtx"
python pigments_at.py "Factory_Copies.pgtx" --skip-conflicts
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
matching sound. AT conversion is deliberately a separate step, so any copy/import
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
