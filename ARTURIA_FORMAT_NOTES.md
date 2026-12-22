# Arturia preset format: cross-product observations

## Conclusion

The supplied Pigments, Acid V, Analog Lab V, and Filter MINI files share a
Boost.Serialization-style archive family, common metadata conventions, and
length-prefixed parameter/binary records. They do **not** share one universal
sound-engine schema. Generic inspection and bank-management infrastructure is
realistic; sound transformations need product-specific implementations.

This is an empirical read-only analysis of files supplied by the
project author (a local, private collection), not an official Arturia format specification.
No presets were modified during this investigation. Existing Pigments export
support was not extended to claim compatibility with the other applications.

## Sample inventory and validation

| Product | Raw preset files | Observed product discriminator | Numeric parameters per nonempty preset | Binary blocks per nonempty preset |
| --- | ---: | --- | ---: | ---: |
| Acid V | 172 | 87 | 1,492–1,681 | 50–57 |
| Analog Lab V | 275 | 60 in 274; 0 in the empty template | 430–8,165 | 8–2,708 |
| Filter MINI | 39 | 24 | 36–41 | 40–42 |
| Pigments, previous investigation | 1,803 in the supplied factory tree | 22 | Varies by generation | Varies by generation |

Each of the three newly supplied product folders also contains one
`presets.featured.xml`, which is not a sound preset. Counts include tutorial and
user presets where supplied.

All 486 new raw files have the common outer header. The existing Pigments
numeric/binary parser successfully read all 172 Acid V and 39 Filter MINI files.
A separate read-only survey recognized and fully consumed the numeric and binary
tables of all 274 nonempty Analog Lab presets despite their different preambles.
The remaining file, `Analog Lab V/New Preset/New Preset`, is a 270-byte empty
template with product discriminator 0 and no populated sound tables; it is not
evidence of corruption.

Validation covered declared counts, byte lengths, numeric values, field-name
uniqueness within each table, and reaching the end of the archive. This proves
structural readability, not the meaning of every parameter or import compatibility
of edited files in these other products.

## 1. Shared outer archive and metadata

Every supplied raw file begins with:

```text
22 serialization::archive 10 0 7 0 7 ...
```

`serialization::archive` is the familiar Boost.Serialization archive signature.
The following control/version numbers must not be confused with the separately
stored instrument software version. These are mixed text/binary archives, not
ordinary whitespace-delimited text, JSON, or XML.

The initial common metadata includes:

- Length-prefixed preset name and bank name.
- A numeric product discriminator (observed values listed above).
- Author and legacy type/style fields.
- State flags, including the factory/user field confirmed in the Pigments work.
- Comment, timestamp, and saved software-version string.
- Further metadata entries such as `Type`, `Subtype`, `Characteristics`,
  `OriginalFactory`, `OriginalPackName`, and `OriginalPresetName`, when present.

Factory/user state is distinct from provenance metadata: a user copy may still
retain `OriginalFactory` and its original bank/name. Not all flags have been
decoded. In particular, one Filter MINI user preset has a second flag of 1 where
most inspected samples have 0; the existing Pigments clone-header validator
assumes 0 and should not simply be reused without understanding this difference.

Metadata layout also varies with object nesting and older class-registration
records. Shared content does not mean fixed byte offsets or identical zero-token
sequences across every product and version.

## 2. Shared numeric parameter records

A numeric entry has the observed form:

```text
<name-byte-length> <exact parameter name bytes> <numeric value>
```

Examples from the supplied files:

```text
6 Cutoff 0.20000008
5 Drive 0.19599999
7 Dry/Wet 0.83200002
```

Tables carry entry counts and serialization metadata. Names can contain spaces,
slashes, and underscores, so splitting a whole file on spaces is not a parser.
The byte length determines where the name ends. UTF-8 name changes require
recalculating byte lengths, not merely counting displayed characters.

Many values appear normalized, but a stored value such as `0.2` does not reveal
the physical cutoff frequency or its response curve. Numeric selectors can also
represent enums rather than continuous quantities. Their meaning is product- and
parameter-specific.

## 3. Shared binary records

Following the numeric table, these files contain counted records of the form:

```text
<name-byte-length> <name> <payload-byte-length> <opaque payload bytes>
```

Some older layouts include additional first-entry serialization metadata. Common
mapping keys include `__Mapped__0` and `__HW_Mapped__0` and their numbered variants.
Their payloads are often four bytes. `ff ff ff ff` occurs frequently; it is
consistent with a -1 sentinel, but not every mapping's semantics has been decoded.

Acid V examples include:

- `Macro1_Mapped1`: four bytes, `04 00 00 00` in `8 Bars Slope`.
- `SequenceDisplayName`: a 256-byte, NUL-padded name buffer.

Analog Lab additionally contains embedded instrument-specific sample objects,
wavetable objects, mapping data, and other opaque blocks. Some nested payloads
have their own binary serialization signatures. These should be preserved, not
treated as editable text.

## 4. Important product differences

### Pigments

Our existing conversion uses explicit source names in routing keys:

```text
Modulations_WT1 FrameIndex_Macro 1_Amount
Modulations_WT1 FrameIndex_AT_Amount
```

Associated properties include `SideChain`, `SideChainAmount`, and `Activated`.
This specific naming and semantic relationship has been tested in Pigments.

### Acid V

The archive structure is very close to Pigments, but modulation and macro routing
are encoded differently. Examples:

```text
Modulations_VCF_CutoffAmount1
Modulations_VCF_CutoffSource1
Modulations_VCF_CutoffOffOn1
Modulations_Dst1_Src1_Amount
Macro1_Amount1
Macro1_MinValue1
Macro1_MaxValue1
```

Macro targets also use binary `Macro1_Mapped1`-style records. Mapping numeric
source selectors and binary destination IDs needs controlled before/after Acid V
examples. Renaming Pigments-style `_Macro 1_` keys is not a generic Acid V conversion.

### Filter MINI

This is an effect, with a much smaller parameter set. Direct controls such as
`Cutoff`, `Drive`, and `Dry/Wet` coexist with fixed modulation controls such as:

```text
EF Cut Mod Amount
LFO Cut Mod Amount
SS Cut Mod Amount
```

Its supplied files do not contain the Pigments macro-to-AT routing schema.
Metadata management and parameter comparison are immediately plausible shared
features; expression-conversion behavior cannot be inferred from the container.

### Analog Lab V

Analog Lab adds a composition layer before its sound parameter tables:

- Part identifiers such as `InstrumentPart1` and `InstrumentPart2`.
- Per-part software versions and variation indices.
- Nested part-preset metadata and, for some engines, additional voice metadata.
- Combined numeric/binary tables containing `_Slot1_...` and `_Slot2_...` names.
- Analog Lab's own effects, macros, arpeggiator, and other host-level controls.

All 274 nonempty samples contain `_Slot1_` numeric entries. 171 also contain
`_Slot2_` entries; stored data alone does not prove that both parts are active.

Concrete examples:

- `Classic Jun Keys`: 777 numeric entries, 92 binary blocks; metadata identifies
  part 1 with discriminator 57. One field is `_Slot1_MPE Slide Dest`.
- `1001 Nights`: 7,552 numeric entries, 963 binary blocks; the two named part
  presets use discriminator 26, with further per-voice sample objects.

The union of numeric field names across the 274 presets is over 63,000, reflecting
many hosted engine schemas. A reader can expose these fields, but modifying an
inner instrument or extracting a standalone instrument preset requires more than
removing a `_Slot1_` prefix. Original engine metadata and mapping identities matter.

## 5. Directory and featured-preset conventions

The supplied folders follow a similar organization:

```text
<Product>/Factory/<Bank>/<Preset>
<Product>/User/<Bank>/<Preset>
<Product>/Tutorials/...
```

`presets.featured.xml` contains paths to selected presets, for example:

```xml
<item path="/Filter MINI/Factory/Factory/Default"/>
```

It is a list of featured presets, not a sound-data container or demonstrated
complete library index. These samples do not establish how each application's
database/cache should be updated after editing its installed library.

## 6. Export packages remain a separate investigation

For Pigments we have verified native PGTX ZIP packages, internal preset paths,
embedded asset archives, serialized bank artwork, and successful application
imports.

The newly supplied Acid V, Analog Lab V, and Filter MINI samples are raw library
files and featured XML lists. They include no native exported package samples.
Their shared raw archive does **not** establish that their export extensions,
ZIP member paths, artwork handling, dependency packing, or import rules are
identical to Pigments'. One exported single preset and a small exported bank from
each product would allow direct comparison of that layer.

## 7. Toolkit implications

A practical architecture would separate:

1. **Shared archive reader:** length-prefixed strings, counts, numeric tables,
   opaque binary blocks, common metadata, and supported version variants.
2. **Product adapters:** part layouts, parameter meanings, source/destination IDs,
   defaults, asset dependencies, and narrowly validated transformations.
3. **Package adapters:** native import/export containers, paths, artwork, and assets.

Good early shared features: inventory, metadata search, preset comparison,
structural validation, exact duplicate detection, and eventually bank management.
Semantic duplicate detection needs product-aware rules for transient fields.

The current `Preset.parse()` name and error text mention Pigments, but its low-level
body reader also accepts Acid V and Filter MINI structures. That structural success
must not be treated as permission to run the Pigments transformation on any product.
Any multi-product writer should explicitly dispatch on verified product/schema
identity. The existing user-copy helper still checks for product discriminator 22.

The evidence supports a shared **Arturia preset-toolkit framework**, not arbitrary
sound conversion between different Arturia instruments.

## Modulation route value encoding (Pigments 7, verified by controlled saves)

Established by saving one preset with a single route (`LFO 1` -> `F1 Cutoff`, and
`LFO 1` -> `Engine1 Fine`) at known depths and comparing the files.

| Property | Encoding |
| --- | --- |
| `..._Amount`, `..._SideChainAmount` | Centered scale: `stored = (knob + 1) / 2`, where `knob` is the -1.0 to +1.0 value shown in the UI. -1.0 -> `0`, -0.5 -> `0.25`, 0.0 -> `0.5`, +0.5 -> `0.75`, +1.0 -> `1`. Linear, and the same for both destinations tested. |
| Defaults are omitted | A property equal to its default is not written. Depth 0.0 (stored `0.5`) produces **no Amount key**, and a route whose properties are all default does not appear at all. A route may therefore have a `SideChain` key and no `Amount`. |
| `..._Activated` | Written as `0` only when the route is switched off; absent means on. |
| `..._SideChain` | Modulator selector, `index / 30`. Observed: `Macro 2` = 17/30 (0.56666666), `Macro 3` = 18/30 (0.6), `Env 3` = 23/30 (0.76666665). The full index table is not yet known. |

Consequence for edits: scaling a depth by a factor `k` is `0.5 + k * (stored - 0.5)`
clamped to `[0, 1]`, never `k * stored`. Unmeasured: other destinations with
non-bipolar ranges, and the remaining modulator indices.

## Modulation source names (Pigments 7, verified by controlled saves)

One preset per source, each routed to `F1 Cutoff` at the same depth. The stored key
uses these names, which differ from some UI labels:

| UI label (as saved) | Key name in the file |
| --- | --- |
| Velocity | `Velo` |
| Aftertouch | `AT` |
| Mod wheel | `MW` |
| Keyboard | `KBD` |
| Expression | `EXP` |
| Amp envelope | `Env VCA` |
| Env 2, Env 3 | `Env 2`, `Env 3` |
| LFO 1 to 3 | `LFO 1` to `LFO 3` |
| Function 1 to 3 | `Func 1` to `Func 3` |
| Random 1, 2, 3 | `Turing`, `S&H`, `Binary` |
| Combinate 1 to 3 | `Comb 1` to `Comb 3` |
| Macro 1 | `Macro 1` |

`EXP` is stored like any other source (same `Amount` encoding). A preset with an `EXP`
route saved with Enable MPE off and on differs only in its name: numeric fields and
binary tables are identical, so the MPE setting is not part of the preset. This says
nothing about which MIDI message `EXP` follows.

These files record sources only in the route key. The numeric `SideChain` selector
(index / 30) appears only when a source is used as a sidechain, so its full table
still needs sidechain examples.

A route created in the Pigments UI starts at depth +0.25 (stored `0.625`) and is
written with an explicit `Amount`. This is distinct from the file default of 0.0
(stored `0.5`), which is the case where the `Amount` key is omitted.

## PGTX package requirements (verified by import tests)

Native `.pgtx` exports are ZIP archives whose entries are **STORED** (uncompressed).
A package rewritten with DEFLATED entries but otherwise identical content failed to
import in Pigments 7, while the same content stored uncompressed imported normally.
Writing an explicit depth equal to the file default (`Amount` `0.5`) imports and
displays as 0.0 normally.

## Analog Lab V: `.labx` packages and how routes are stored (read-only observations)

Two files exported from Analog Lab V were examined. Nothing was edited.

**Package.** A `.labx` is a ZIP of STORED entries laid out like a `.pgtx`:
`<Product>/User/<Bank>/<Preset>`, plus a bank image such as `Factory.png`. One exported
bank held `Analog Lab/User/Test/<preset>` and `Pigments/User/Test/Metal 808`. The Pigments
entry parses with the Pigments 7 parser unchanged (3,154 numeric fields, 8 embedded assets,
ordinary `Modulations_<knob>_<modulator>_<field>` keys). An Analog Lab entry does not: its
preamble differs (bank, author, tags, description and part metadata come before the
parameter table), so the Pigments parser reports an unrecognized layout.

**Routes inside Analog Lab's own presets.** Keys follow the Pigments convention with a slot
prefix for the hosted instrument:

```text
_Slot1_Modulations_VCF Freq_ModWheel_Amount = 0.61041534     (depth +0.221)
_Slot1_Modulations_ARP Rate_Aftertouch_Amount = 0.5          (depth 0, unused)
```

- **Same depth encoding as Pigments**: `stored = (depth + 1) / 2`, so `0.5` is zero depth.
- **A fixed grid, not a list.** Every modulator x knob pair the instrument offers is stored,
  unused ones at `0.5`: 8 modulators x 96 knobs = 768 entries with 5 active in one preset,
  5 x 37 = 185 entries with 6 active in the other. Pigments instead omits defaults.
  So in Analog Lab nothing is inserted or deleted: adding a route sets a value, removing one
  resets it to `0.5`, and moving or copying one writes its value to another existing key.
- **Names are long and instrument-specific**: `Aftertouch` / `AfterTouch`, `ModWheel`,
  `Keyboard`, `Velocity`, `LFO 2`, `LFO 3`, `Env 2`, `Mod Mixer`, `Seq Mod`, and knobs such
  as `VCF Freq`, `DCO LFO Amount`, `Effects FX1 Dry/Wet`. They differ even between two
  Analog Lab presets, depending on the hosted instrument.
- **Other routing schemes exist alongside**: matrix-style entries
  `_Slot1_ModMatrixAmount_Src1_Dest1` with numeric destination ids (`_Slot1_ModMatrixDest1`),
  and macros stored as `MacroN_AmountN` with binary `MacroN_MappedN` records. Their id tables
  are not decoded. `_Slot1_MPE Slide Dest` is a numeric destination.

Not established: whether edited values load and behave correctly in Analog Lab V, and the
fixed-grid names for any instrument beyond the two seen.

