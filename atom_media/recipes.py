"""The drawn scenes a director may ask for (`drawn` on a scene): a recipe made of objects and endings, filled with data. Nothing about a subject is written here.

The picture of the scene stays in the blueprint: it is what a production without this finishing shows. What is checked here is what keeps a drawn scene readable."""
from __future__ import annotations

from typing import Any, Mapping

from atom_media.story_thread import problems as thread_problems  # noqa: F401 (the blueprint check asks for both here)

RECIPES = ("accumulate",)
OBJECTS = ("note", "mail", "box")
ENDINGS = ("compress", "bury", "pull")
MAXIMUM_DRAWN_SCENES = 2


def _text(problems: list[str], where: str, value: object, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        problems.append(f"{where} must be a text of 1 to {limit} characters")


def _card(problems: list[str], where: str, card: object, lines: int = 2) -> None:
    if not isinstance(card, Mapping):
        problems.append(f"{where} must be an object with `tag` and `lines`")
        return
    _text(problems, f"{where}.tag", card.get("tag"), 16)
    found = card.get("lines")
    if not isinstance(found, list) or not 1 <= len(found) <= lines:
        problems.append(f"{where}.lines must have 1 to {lines} lines")
        return
    for line in found:
        _text(problems, f"{where}.lines", line, 18)


def problems(drawn: object) -> list[str]:
    """Every way in which a `drawn` object breaks the limits of its recipe, each a sentence that says what to change."""
    if not isinstance(drawn, Mapping):
        return ["`drawn` must be an object"]
    found: list[str] = []
    if drawn.get("recipe") not in RECIPES:
        return [f"`drawn.recipe` must be one of: {', '.join(RECIPES)}"]
    if drawn.get("object") not in OBJECTS:
        found.append(f"`drawn.object` must be one of: {', '.join(OBJECTS)}")
    count = drawn.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or not 8 <= count <= 40:
        found.append("`drawn.count` must be a whole number from 8 to 40")
    items = drawn.get("items")
    if not isinstance(items, list) or not 3 <= len(items) <= 8:
        found.append("`drawn.items` must have 3 to 8 cards")
    else:
        for index, card in enumerate(items):
            _card(found, f"`drawn.items[{index}]`", card)
    _card(found, "`drawn.flaw`", drawn.get("flaw"))
    for name, limit in (("kicker", 40), ("counter", 40), ("stamp", 30)):
        _text(found, f"`drawn.{name}`", drawn.get(name), limit)
    ending = drawn.get("ending")
    if not isinstance(ending, Mapping) or ending.get("type") not in ENDINGS:
        found.append(f"`drawn.ending.type` must be one of: {', '.join(ENDINGS)}")
    elif ending.get("type") == "compress":
        _card(found, "`drawn.ending`", ending, lines=3)
        _text(found, "`drawn.ending.counter`", ending.get("counter"), 40)
        highlight = ending.get("highlight")
        if not isinstance(highlight, int) or not 0 <= highlight < len(ending.get("lines") or []):
            found.append("`drawn.ending.highlight` must be the index, from 0, of the line of the summary that keeps the flaw")
    return found
