#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compatibility entry point: `python factory_bank.py ...` builds a user-copy bank."""

from preset_alchemist.products.pigments.factory_bank import main

if __name__ == "__main__":
    raise SystemExit(main())
