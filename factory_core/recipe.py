"""A recipe: which Lines of a Factory make one kind of result, and which alternatives it offers.

A Line cannot have an optional input, so a variation is chosen by which Line runs. A recipe names the Lines that always run
and, for each choice, the Lines that stand for one option. Choosing an option never changes a Line: it picks the Line that
delivers the Artifact the others need. The recipe is checked for every combination of choices before anything runs.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Iterator, Mapping

from . import yamlsubset
from .definitions import Snapshot


class RecipeError(ValueError):
    """A recipe is not well formed, or a choice of it does not give a complete production."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Invalid recipe: " + "; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Recipe:
    id: str
    name: str
    description: str
    always: tuple[str, ...]
    slots: dict[str, dict[str, tuple[str, ...]]]
    default: dict[str, str]


@dataclass(frozen=True)
class Plan:
    """The Lines to run, in an order that gives every Line what it receives, and what the production needs from outside."""

    lines: tuple[str, ...]
    externals: tuple[str, ...]
    choices: dict[str, str]


def _strings(value: object) -> tuple[str, ...]:
    return tuple(item for item in value if isinstance(item, str)) if isinstance(value, list) else ()


def load_recipe(path: Path) -> Recipe:
    raw = yamlsubset.parse(path.read_text(encoding="utf-8"))
    problems = [f"missing '{key}'" for key in ("id", "name", "description", "lines") if key not in raw]
    slots_raw = raw.get("slots", {})
    default = raw.get("default", {})
    if not isinstance(slots_raw, dict) or not isinstance(default, dict):
        raise RecipeError(["'slots' and 'default' must be mappings"])
    slots = {name: {option: _strings(lines) for option, lines in options.items()} for name, options in slots_raw.items() if isinstance(options, dict)}
    for name, options in slots.items():
        if len(options) < 2:
            problems.append(f"slot '{name}' needs at least two options")
        if default.get(name) not in options:
            problems.append(f"slot '{name}' has no valid default")
    problems.extend(f"default names an unknown slot '{name}'" for name in default if name not in slots)
    if problems:
        raise RecipeError(problems)
    return Recipe(str(raw["id"]), str(raw["name"]), str(raw["description"]), _strings(raw["lines"]), slots, {str(k): str(v) for k, v in default.items()})


def all_choices(recipe: Recipe) -> Iterator[dict[str, str]]:
    names = sorted(recipe.slots)
    for options in product(*(sorted(recipe.slots[name]) for name in names)):
        yield dict(zip(names, options))


def plan(recipe: Recipe, snapshots: Mapping[str, Snapshot], choices: Mapping[str, str] | None = None) -> Plan:
    """Resolve the choices to Lines, check them against their definitions and order them by what each one needs."""
    chosen = {**recipe.default, **(choices or {})}
    problems: list[str] = []
    for name, option in chosen.items():
        if name not in recipe.slots:
            problems.append(f"unknown slot '{name}'")
        elif option not in recipe.slots[name]:
            problems.append(f"slot '{name}' has no option '{option}'")
    if problems:
        raise RecipeError(problems)
    names = list(recipe.always) + [line for slot, option in sorted(chosen.items()) for line in recipe.slots[slot][option]]
    problems.extend(f"unknown Line '{name}'" for name in names if name not in snapshots)
    problems.extend(f"Line '{name}' is listed twice" for name in set(names) if names.count(name) > 1)
    if problems:
        raise RecipeError(problems)
    delivered: dict[str, str] = {}
    for name in names:
        for artifact in snapshots[name].line.outputs:
            if artifact in delivered:
                problems.append(f"'{artifact}' is delivered by both '{delivered[artifact]}' and '{name}'")
            delivered[artifact] = name
    needed = {artifact for name in names for artifact in snapshots[name].line.inputs}
    externals = tuple(sorted(needed - set(delivered)))
    ordered: list[str] = []
    available = set(externals)
    remaining = list(names)
    while remaining:
        ready = [name for name in remaining if all(artifact in available for artifact in snapshots[name].line.inputs)]
        if not ready:
            problems.append("these Lines wait for each other or for something nobody delivers: " + ", ".join(sorted(remaining)))
            break
        for name in ready:
            ordered.append(name)
            remaining.remove(name)
            available.update(snapshots[name].line.outputs)
    if problems:
        raise RecipeError(problems)
    return Plan(tuple(ordered), externals, chosen)


def infer_choices(recipe: Recipe, snapshots: Mapping[str, Snapshot], provided: set[str]) -> dict[str, str]:
    """Choose each option from what the operator brings, so that bringing a document is the way to ask for what it is for.

    An option is chosen when it needs something from outside that the default does not, and everything it needs is provided.
    Two options that match at once are an ambiguity, and it is an error.
    """
    base = set(plan(recipe, snapshots).externals)
    chosen: dict[str, str] = dict(recipe.default)
    problems: list[str] = []
    for slot, options in sorted(recipe.slots.items()):
        matches = []
        for option in sorted(options):
            if option == recipe.default[slot]:
                continue
            needs = set(plan(recipe, snapshots, {slot: option}).externals) - base
            if needs and needs <= provided:
                matches.append(option)
        if len(matches) > 1:
            problems.append(f"slot '{slot}' is ambiguous: what was provided fits {', '.join(matches)}")
        elif matches:
            chosen[slot] = matches[0]
    if problems:
        raise RecipeError(problems)
    return chosen
