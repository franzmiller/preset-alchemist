# SPDX-FileCopyrightText: 2026 Franz Miller
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Recipes: an ordered list of route edits applied to every preset, loaded from TOML.

    name = "Soft aftertouch"       # optional
    description = "..."            # optional, shown by --list-recipes
    suffix = "_soft"               # optional; default _PA
    pinned = false                 # optional; pinned recipes are listed first

    [[step]]
    op = "reroute"                 # move routes: add, remove, copy, reroute or depth
    modulator = "Macro 1"          # which routes: a modulator and/or a target (knob)
    to_modulator = "AT"            # where they go
    scale_depth = 0.6              # optional depth change, applied to the moved routes

    [[step]]
    op = "depth"                   # change depth of existing routes in place
    modulator = "MW"
    scale_depth = 0.5

Depth keys: set_depth, scale_depth, shift_depth, min_depth, max_depth, invert_depth.
Steps run in order, each on the output of the previous one. A step with nothing to do
is skipped; a preset is written only if some step changed it.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from pathlib import Path
import tomllib

from ...errors import RecipeError
from .rules import KINDS, Depth, Step

MAX_RECIPE_BYTES = 64 * 1024
MAX_STEPS = 100
_TOP_KEYS = {"name", "description", "suffix", "pinned", "step"}
_DEPTH_KEYS = {"set_depth", "scale_depth", "shift_depth", "min_depth", "max_depth", "invert_depth"}
_SELECT = {"modulator", "target"}
_STEP_KEYS = {
    "add": {"op"} | _SELECT | {"set_depth"},
    "remove": {"op"} | _SELECT,
    "copy": {"op"} | _SELECT | {"to_modulator", "to_target"} | _DEPTH_KEYS,
    "reroute": {"op"} | _SELECT | {"to_modulator", "to_target"} | _DEPTH_KEYS,
    "depth": {"op"} | _SELECT | _DEPTH_KEYS,
}
assert set(_STEP_KEYS) == set(KINDS)


@dataclass(frozen=True)
class Recipe:
    steps: tuple[Step, ...]
    suffix: str | None = None
    name: str = ""
    description: str = ""
    pinned: bool = False

    def __post_init__(self):
        if not self.steps:
            raise RecipeError("A recipe needs at least one step")
        if len(self.steps) > MAX_STEPS:
            raise RecipeError(f"Too many steps (limit {MAX_STEPS})")
        try:  # validate the suffix exactly as for a single step
            Step("remove", modulator="AT", suffix=self.suffix)
        except ValueError as exc:
            raise RecipeError(str(exc)) from exc

    @property
    def name_suffix(self) -> str:
        return self.suffix if self.suffix is not None else "_PA"

    @property
    def needs_targets(self) -> bool:
        return any(step.needs_targets for step in self.steps)

    @classmethod
    def from_toml(cls, text: str) -> Recipe:
        try:
            doc = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise RecipeError(f"Invalid recipe TOML: {exc}") from exc
        unknown = set(doc) - _TOP_KEYS
        if unknown:
            raise RecipeError(f"Unknown recipe key(s): {', '.join(sorted(unknown))}")
        for key in ("name", "description", "suffix"):
            if key in doc and not isinstance(doc[key], str):
                raise RecipeError(f"{key!r} must be a string")
        if "pinned" in doc and not isinstance(doc["pinned"], bool):
            raise RecipeError("'pinned' must be true or false")
        raw_steps = doc.get("step")
        if not isinstance(raw_steps, list) or not all(isinstance(s, dict) for s in raw_steps):
            raise RecipeError("A recipe needs one or more [[step]] tables")
        if len(raw_steps) > MAX_STEPS:
            raise RecipeError(f"Too many steps (limit {MAX_STEPS})")
        steps = []
        for number, raw in enumerate(raw_steps, 1):
            where = f"step {number}"
            op = raw.get("op")
            if op not in _STEP_KEYS:
                raise RecipeError(f"{where}: op must be one of {', '.join(sorted(_STEP_KEYS))}")
            extra = set(raw) - _STEP_KEYS[op]
            if extra:
                raise RecipeError(f"{where}: unknown key(s) for {op}: {', '.join(sorted(extra))}")
            for key in ("modulator", "target", "to_modulator", "to_target"):
                if key in raw and not isinstance(raw[key], str):
                    raise RecipeError(f"{where}: {key} must be a string")
            numbers = {}
            for key in _DEPTH_KEYS - {"invert_depth"}:
                if key in raw:
                    value = raw[key]
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise RecipeError(f"{where}: {key} must be a number")
                    numbers[key] = float(value)
            if "invert_depth" in raw:
                if not isinstance(raw["invert_depth"], bool):
                    raise RecipeError(f"{where}: invert_depth must be true or false")
                if raw["invert_depth"]:
                    numbers["scale_depth"] = -numbers.get("scale_depth", 1.0)
            try:
                depth = Depth(**numbers) if numbers else None
                steps.append(Step(op, raw.get("modulator"), raw.get("target"), raw.get("to_modulator"),
                                  raw.get("to_target"), depth))
            except ValueError as exc:  # PresetError from validation
                raise RecipeError(f"{where}: {exc}") from exc
        return cls(tuple(steps), doc.get("suffix"), doc.get("name", ""), doc.get("description", ""),
                   doc.get("pinned", False))

    @classmethod
    def from_file(cls, path: Path) -> Recipe:
        if path.stat().st_size > MAX_RECIPE_BYTES:
            raise RecipeError("Recipe file is too large")
        return cls.from_toml(path.read_text(encoding="utf-8"))


def builtin_recipes() -> dict[str, Recipe]:
    """Recipes bundled with the tool, by file name (without .toml)."""
    folder = resources.files("preset_alchemist.products.pigments") / "recipes"
    found = {}
    for entry in sorted(folder.iterdir(), key=lambda e: e.name):
        if entry.name.endswith(".toml"):
            found[entry.name[:-5]] = Recipe.from_toml(entry.read_text(encoding="utf-8"))
    return found


def resolve_recipe(argument: str) -> Recipe:
    """A bundled recipe by name (e.g. "mpe-to-at"), or a recipe file by path.

    A bare name with no path separator and no .toml ending is looked up among the
    bundled recipes only, so a stray file in the current folder can never shadow one.
    """
    is_name = not any(c in argument for c in "/\\") and not argument.endswith(".toml")
    if is_name:
        bundled = builtin_recipes()
        if argument not in bundled:
            raise RecipeError(
                f"No bundled recipe named {argument!r} (available: {', '.join(bundled) or 'none'}). "
                "To use a file, give its path ending in .toml")
        return bundled[argument]
    return Recipe.from_file(Path(argument))
