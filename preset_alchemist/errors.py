# SPDX-License-Identifier: AGPL-3.0-or-later
"""Errors shared by all products."""

from __future__ import annotations


class PresetError(ValueError):
    pass


class RouteConflict(PresetError):
    pass
