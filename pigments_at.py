#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compatibility entry point: `python pigments_at.py ...` runs the Preset Alchemist CLI."""

from preset_alchemist.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
