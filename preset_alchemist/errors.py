# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Errors shared by all products."""

from __future__ import annotations


class PresetError(ValueError):
    pass


class RouteConflict(PresetError):
    pass


class RecipeError(PresetError):
    """A recipe file is malformed or unsafe."""
