# Changelog

## Unreleased

(nothing yet)

## 0.1.0 (2026-12-22)

First release. **Tested on Arturia Pigments 7 only.**

Edit the modulation routes (a modulator driving a knob, with a depth) in Pigments 7 presets
and banks from the command line.

### Added
- **Route operations:** `--add-route`, `--remove-route`, `--copy-route`, `--re-route`,
  picked with `--modulator` and `--target`.
- **Depth changes:** `--set-depth`, `--scale-depth`, `--shift-depth`, `--min-depth`,
  `--max-depth`, `--invert-depth`, on every route or only the ones you pick.
- **Recipes:** chain steps in a TOML file. The pinned bundled recipe `mpe-to-at` moves MPE
  slide routes (Macro 1) to aftertouch; `soft-aftertouch` does the same at 60% depth. Your own
  recipes run with `--recipe ./file.toml`.
- **Read-only listings:** `--list-routes`, `--list-targets`, `--list-modulators`,
  `--list-recipes`.
- **Targets file:** knob names that get written must come from a list built from your own
  presets, so a typo cannot create a route Pigments ignores.
- **Analog Lab V banks (`.labx`):** Pigments presets inside are edited; other instruments'
  presets are left out, never changed.
- **Bank builder (experimental):** `factory_bank.py` copies raw library presets into a user bank.
- **Safety:** originals are never modified or overwritten; a conflict rejects the whole bank
  unless `--skip-conflicts`; `--dry-run` previews; oversized or malformed files are refused.

### Notes
- There is no default operation: nothing happens until you choose one.
- Requires Python 3.11 or newer. No other dependencies.
- Import-checked by hand in Pigments 7 on a small set of presets. Audition results before
  relying on them. Other Arturia synths are not supported.
- Not affiliated with, endorsed by, or sponsored by Arturia. No Arturia content is included.
