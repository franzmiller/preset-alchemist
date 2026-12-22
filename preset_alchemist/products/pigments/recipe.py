# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recipes: an ordered list of route edits applied to every preset, loaded from TOML.

    name = "Soft aftertouch"     # optional
    suffix = "_soft"             # optional; default _PA

    [[step]]
    op = "move"                  # move routes from one source to another
    source = "Macro 1"
    target = "AT"
    factor = 0.6                 # optional: scale only the moved routes

    [[step]]
    op = "scale"                 # edit every route of a source in place
    source = "MW"
    factor = 0.5

Steps run in order, each on the output of the previous one. A step with nothing to
do is skipped; a preset is written only if some step changed it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tomllib

from ...errors import RecipeError
from .rules import Rule

MAX_RECIPE_BYTES = 64 * 1024
MAX_STEPS = 100
_TOP_KEYS = {"name", "suffix", "step"}
_STEP_KEYS = {"move": {"op", "source", "target", "factor"}, "scale": {"op", "source", "factor"}}
_REQUIRED = {"move": {"source", "target"}, "scale": {"source", "factor"}}


@dataclass(frozen=True)
class Recipe:
    steps: tuple[Rule, ...]
    suffix: str | None = None
    name: str = ""

    def __post_init__(self):
        if not self.steps:
            raise RecipeError("A recipe needs at least one step")
        if len(self.steps) > MAX_STEPS:
            raise RecipeError(f"Too many steps (limit {MAX_STEPS})")
        try:  # validate the suffix exactly as for a single rule
            Rule("Macro 1", "AT", self.suffix)
        except ValueError as exc:
            raise RecipeError(str(exc)) from exc

    @property
    def name_suffix(self) -> str:
        if self.suffix is not None:
            return self.suffix
        return self.steps[0].name_suffix if len(self.steps) == 1 else "_PA"

    @classmethod
    def from_rule(cls, rule: Rule) -> Recipe:
        return cls((rule,), rule.suffix)

    @classmethod
    def from_toml(cls, text: str) -> Recipe:
        try:
            doc = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise RecipeError(f"Invalid recipe TOML: {exc}") from exc
        unknown = set(doc) - _TOP_KEYS
        if unknown:
            raise RecipeError(f"Unknown recipe key(s): {', '.join(sorted(unknown))}")
        for key in ("name", "suffix"):
            if key in doc and not isinstance(doc[key], str):
                raise RecipeError(f"{key!r} must be a string")
        raw_steps = doc.get("step")
        if not isinstance(raw_steps, list) or not all(isinstance(s, dict) for s in raw_steps):
            raise RecipeError("A recipe needs one or more [[step]] tables")
        if len(raw_steps) > MAX_STEPS:
            raise RecipeError(f"Too many steps (limit {MAX_STEPS})")
        steps = []
        for number, step in enumerate(raw_steps, 1):
            where = f"step {number}"
            op = step.get("op")
            if op not in _STEP_KEYS:
                raise RecipeError(f"{where}: op must be one of {', '.join(sorted(_STEP_KEYS))}")
            extra = set(step) - _STEP_KEYS[op]
            if extra:
                raise RecipeError(f"{where}: unknown key(s) for {op}: {', '.join(sorted(extra))}")
            missing = _REQUIRED[op] - set(step)
            if missing:
                raise RecipeError(f"{where}: missing {', '.join(sorted(missing))}")
            for key in ("source", "target"):
                if key in step and not isinstance(step[key], str):
                    raise RecipeError(f"{where}: {key} must be a string")
            factor = step.get("factor")
            if factor is not None and (isinstance(factor, bool) or not isinstance(factor, (int, float))):
                raise RecipeError(f"{where}: factor must be a number")
            try:
                if op == "move":
                    steps.append(Rule(step["source"], step["target"], None, None if factor is None else float(factor)))
                else:
                    steps.append(Rule(step["source"], step["source"], None, float(factor)))
            except ValueError as exc:  # PresetError from Rule validation
                raise RecipeError(f"{where}: {exc}") from exc
        return cls(tuple(steps), doc.get("suffix"), doc.get("name", ""))

    @classmethod
    def from_file(cls, path: Path) -> Recipe:
        if path.stat().st_size > MAX_RECIPE_BYTES:
            raise RecipeError("Recipe file is too large")
        return cls.from_toml(path.read_text(encoding="utf-8"))
