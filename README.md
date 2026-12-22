# Preset Alchemist

*An unofficial preset toolkit for Arturia synths.*

Preset Alchemist is an independent project. It is **not affiliated with,
endorsed by, or sponsored by Arturia**. "Arturia" and "Pigments" are trademarks
of their owners, used here only to describe compatibility. No Arturia content is
included or distributed.

## Pigments AT converter

A dependency-free Python 3.10+ command-line tool that moves **Macro 1/MPE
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

Import the resulting `.pgtx` through **Pigments' Import menu**. The single-preset
import check has been confirmed by the user; the new bank outputs await testing.

### Any modulation source to any other

The default rule is `Macro 1` -> `AT`. Use `--source` and `--target` to move every
route from one modulation source to another, for example:

```sh
python pigments_at.py "My Bank.pgtx" --source "LFO 2" --target "Env 3"
python pigments_at.py "My Bank.pgtx" --source AT --target "Macro 1"   # reverse
python pigments_at.py "My Bank.pgtx" --source MW --target Velo --suffix _VeloMod
```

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

### Banks and conflicts

- Bank package filenames gain `_AT`; their internal bank names are retained.
  Converted presets have `_AT` names, so they remain identifiable in that bank.
- Presets already named `_AT` or without Macro 1 routes are omitted from the
  output, rather than reimporting unchanged original presets.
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
- The displayed preset name gains `_AT`, using the correct byte-length prefix.

All other preset bytes are retained, including embedded binary data, sample references,
bank/author metadata, save-version metadata, and other macros. Existing AT routes
that would collide cause the entire preset conversion to be rejected; values are
not silently combined or overwritten.

PGTX files are ZIP archives. The converter preserves the package hierarchy and
rebuilds ZIP sizes/checksums, retaining compression methods and member metadata.
Embedded audio asset archives are length-validated and preserved byte-for-byte,
including repeated asset references. Auxiliary package resources are copied
unchanged. Converted preset entry filenames gain `_AT` to match the display names.

## Scope and current limitations

- This is an initial implementation for **Pigments 7.0.1.6772** (including a
  supplied factory preset saved as 7.0.0.65535). PGTX support follows the supplied
  native export's `Pigments/User/<bank>/<preset>` structure, now verified against
  a genuine four-preset bank. Serialized bank-image resources are also supported.
  Older numeric tables without the aftertouch-curve parameter and older binary
  table metadata are supported. Unknown serialized layouts are rejected.
- The legacy raw-file workflow remains available, but outputs raw files, **not
  importable packages**. The CLI labels these outputs explicitly. Export presets
  or a bank from Pigments and pass the resulting PGTX to the converter instead.
- Macro 1 is not always an expression source. Choose presets whose Macro 1
  assignments you actually want moved to AT. The tool cannot infer that intention.
- This converts Macro 1 used as a **primary modulation source**. Numeric source
  selectors elsewhere, including Macro 1 used as the secondary sidechain of
  another route, are not decoded or remapped. Existing sidechains are preserved.
- Enable MPE was not stored in the supplied on/off preset pair. Disable it manually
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
factory/user flag verified against the supplied native Save As examples. Preset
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
assets, if supplied, are preserved. This is intended for copying your installed
factory library, not making a portable sound pack for a different installation.

`converted/Factory_Copy_Check.pgtx` is the first small test: four unmodified-sound
user copies in a new **Factory Copy Check** bank. Import and compare them with
their factory originals, checking for missing resources and matching sound. AT
conversion is deliberately a separate step, so any copy/import issue is isolated.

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

`PIGMENTS_TEST_EXPORT` optionally points to the supplied native `Welcome_AT.pgtx`
export. That test restores its known original Macro 1 route in memory, runs the
package converter, and checks that the output matches the native export exactly
apart from a distinctive test preset name. It also verifies preservation of all
eight embedded audio assets.

`PIGMENTS_TEST_BANK` optionally points to the genuine four-preset test bank. It
checks preservation of the converted presets and assets, rejection/omission of
Beach Pad's conflict, and user-copy metadata against native Save As results.

### Validation so far

- All **24 tests** pass with the supplied raw collection and native single-preset
  and bank PGTX exports enabled. This includes multi-preset banks, factory-copy
  metadata, legacy style lists, conflict
  rejection/omission, ZIP round trips, malformed packages, asset preservation,
  and CLI output protection.
- `converted/Welcome_PGTX_Check_AT.pgtx` is a controlled import-check artifact
  derived from the native export, with a unique display name. Its preset payload
  matches the native export exactly except for that name. The user confirmed
  successful import in Pigments.
- The genuine bank produced Acidelic_AT (9 routes), Bubble Dust_AT (5 new + 3
  existing AT routes), and Glassy Sky_AT (5 new + 2 existing). Beach Pad was
  explicitly omitted because of its existing AT conflict. All numeric fields,
  metadata, and embedded assets were verified; bank import/playback is pending.
- The additional native Vrillable export converted in memory, retaining its
  serialized Factory.png bank artwork byte-for-byte.
- Factory-copy automation passed file-level checks for all 150 raw presets,
  including five with legacy type/style metadata. Feeding that generated bank
  into the AT converter yielded 138 converted presets and 12 expected omissions.
- All four supplied raw presets parsed successfully.
- Converting the supplied `Welcome` matches all 17 modulation parameters in the
  manually edited `Welcome_AT`. All other numeric parameters and the binary table
  remain identical to the original.
- The bank builder's generated user copies still need import/playback confirmation.
  This is not yet a broadly version-tested release.

### Pigments 7.0 collection check

All 150 supplied collection presets parsed. In-memory conversion checks passed
for 138 presets; eight had no Macro 1 routes and were skipped. Four were rejected
because an AT route already existed for the same destination: `Beach Pad`,
`Etherya`, `Reverse Gravity`, and `Tails`.

The successful cases included 95 multi-route presets, 27 with existing AT routes,
and six with transferred sidechain fields. Every resulting numeric field was
checked against the expected rename-only conversion, with metadata and binary
tables unchanged. All seven tests (six synthetic plus the collection test) passed.

Eight representative outputs were also written and re-read:

| Preset | Macro 1 routes moved | Existing AT routes retained | Output AT routes |
| --- | ---: | ---: | ---: |
| Acidelic | 9 | 0 | 9 |
| Gated Choir | 8 | 0 | 8 |
| Bubble Dust | 5 | 3 | 8 |
| Glassy Sky | 5 | 2 | 7 |
| Lost in The Dark Woods | 4 | 0 | 4 |
| Take Me to Mars | 2 | 1 | 3 |
| Mission Mars | 4 | 5 | 9 |
| Tempest | 6 | 1 | 7 |

The four conflict cases produced no files when tested through the CLI. A no-Macro-1
preset (`Silver Leaf`, with two existing AT routes) was also correctly skipped.
SHA-256 comparisons confirmed all 150 input files remained unchanged.
These checks validate stored data, not audible behavior in Pigments.

### Full factory-bank batch

The user confirmed the earlier converted bank and factory-copy workflow in
Pigments. A subsequent batch processed all 1,803 source presets from 11 supplied
bank folders, producing 1,633 converted presets in 11 PGTX banks under
`converted/Factory_AT_Banks/`. Each user bank is named `<original bank> AT`.

| Source bank | Converted | AT conflicts omitted | No Macro 1 routes omitted |
| --- | ---: | ---: | ---: |
| Factory | 578 | 21 | 19 |
| M.Houle's Signature | 16 | 0 | 0 |
| Percussive Drive | 61 | 0 | 3 |
| Pigments 2.0 | 254 | 11 | 18 |
| Pigments 3.0 | 176 | 14 | 10 |
| Pigments 3.5 | 129 | 2 | 19 |
| Pigments 4.0 | 101 | 5 | 14 |
| Pigments 5.0 | 89 | 2 | 9 |
| Pigments 6.0 | 90 | 7 | 3 |
| Pigments 7.0 | 138 | 4 | 8 |
| Vintouch Vol 1 | 1 | 1 | 0 |

Every output's numeric fields, activation flags, sidechains, binary table, user-bank
metadata, and ZIP integrity were checked. Source hashes were unchanged. There were
no unsupported-format omissions after adding the legacy layout support. These new
banks still require auditioning in Pigments, particularly the older-format presets.

## License

Code is licensed under **AGPL-3.0-or-later** (see `LICENSE`). Why AGPL: anyone who
runs a modified version as a network service must offer its users the source.
The license covers only this code. You remain bound by your own Arturia licenses,
and factory content is never shipped here. Please never submit Arturia content
(factory presets, banks, or audio) in issues or pull requests.
