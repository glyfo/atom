"""The premium library as the agent reads it and as a video used it. `media-blocks/premium/catalog.json` is its only source.

`python -m atom_media.library` writes the menu of the card writer and the documentation again from the catalog.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from atom_media.hyperframes import REPOSITORY

CATALOG = REPOSITORY / "media-blocks/premium/catalog.json"
SKILL = REPOSITORY / "definitions/newsletter-video/skills/media/cards.writing/SKILL.md"
DOC = REPOSITORY / "docs/premium-library.md"
OPEN, CLOSE = "<!-- library:start, written from media-blocks/premium/catalog.json -->", "<!-- library:end -->"
KINDS = {"action": "`verb` of a scene", "camera": "`camera` of a scene", "backdrop": "`theme.backdrop`, one for the video"}


def load() -> dict[str, Any]:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def entries(kind: str | None = None) -> list[dict[str, Any]]:
    return [{**entry, "category": category["category"]} for category in load()["categories"] for entry in category["entries"] if kind in (None, entry["kind"])]


def _cell(value: object) -> str:
    return str(value or "").replace("|", "/")


def menu() -> str:
    """One table per kind: what a block shows, what it takes and when another one is better."""
    parts = []
    for kind, where in KINDS.items():
        if kind == "action":
            rows = ["| Name | For | Shows | Data and limits | Takes on top | Not when |", "| --- | --- | --- | --- | --- | --- |"]
            rows += [f"| `{e['name']}` | {e['category']} | {_cell(e['shows'])} | {_cell(e['limits'])} | {_cell(', '.join(x for x in e['composes'] if x != 'backdrop') or '-')} | {_cell(e['avoid_when'])} |" for e in entries(kind)]
        else:
            rows = ["| Name | Shows | Best for | Not when |", "| --- | --- | --- | --- |"]
            rows += [f"| `{e['name']}` | {_cell(e['shows'])} | {_cell(e['best_for'])} | {_cell(e['avoid_when'])} |" for e in entries(kind)]
        parts.append(f"**{kind.capitalize()}** ({where})\n\n" + "\n".join(rows))
    rows = ["| Name | Look | `theme.ground`, `theme.backdrop` | Cameras that suit it | Best for | Not when |", "| --- | --- | --- | --- | --- | --- |"]
    rows += [f"| `{e['name']}` | {_cell(e['shows'])} | {e['theme']['ground']}, {e['theme']['backdrop']} | {', '.join(e['cameras'])} | {_cell(e['best_for'])} | {_cell(e['avoid_when'])} |" for e in load()["styles"]]
    parts.insert(0, "**Style** (`theme.style`, choose it first)\n\n" + "\n".join(rows))
    return "\n\n".join(parts)


def styles() -> dict[str, dict[str, Any]]:
    return {style["name"]: style for style in load()["styles"]}


DATA_ACTIONS = ("bars", "chart", "share", "count")
CHIP_ACTIONS = ("count", "share", "gap", "fill", "queue", "line")
OPENING_ACTIONS = ("versus", "hero", "shards", "portal")
FIGURE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|percent\b|x\b)|[$€]\s*\d", re.I)
LEAST_SCORE = 70


def score(cards: Mapping[str, Any], source: str = "") -> dict[str, Any]:
    """How much of the library a video puts to work, 0 to 100, and what it lacks. A block counts when it has a reason; excess takes points away."""
    scenes = [scene for scene in cards.get("scenes") or [] if isinstance(scene, dict)]
    theme = cards.get("theme") if isinstance(cards.get("theme"), dict) else {}
    verbs = [str(scene.get("verb")) for scene in scenes]
    category = {entry["name"]: entry["category"] for entry in entries("action")}
    style = styles().get(str(theme.get("style")))
    cameras = [str(scene["camera"]) for scene in scenes if scene.get("camera")]
    chipped = sum(bool(scene.get("chips")) for scene in scenes)
    parts: dict[str, list[int]] = {}
    missing: list[str] = []

    def part(name: str, got: int, most: int, lack: str) -> None:
        parts[name] = [got, most]
        if got < most:
            missing.append(lack)

    part("opening", 15 if verbs and verbs[0] in OPENING_ACTIONS else 0, 15, f"open with one of {', '.join(OPENING_ACTIONS)}")
    part("style", 15 if style and theme.get("backdrop") == style["theme"]["backdrop"] else 0, 15, "choose a `theme.style` and keep its backdrop")
    part("data", 15 if not FIGURE.search(source) or set(verbs) & set(DATA_ACTIONS) else 0, 15, f"the newsletter states figures: show one with {', '.join(DATA_ACTIONS)}")
    part("camera", 10 if 1 <= len(cameras) <= 3 and (not style or set(cameras) <= set(style["cameras"])) else 0, 10, "move the camera in 1 to 3 scenes, with the moves of the style")
    part("context", 10 if chipped or not set(verbs) & set(CHIP_ACTIONS) else 0, 10, f"add `chips` to one of {', '.join(verb for verb in verbs if verb in CHIP_ACTIONS) or 'the scenes that take them'}")
    part("variety", round(20 * len(set(verbs)) / len(verbs)) if verbs else 0, 20, "a verb is repeated: another block would show that beat better")
    kinds = len({category.get(verb) for verb in verbs} - {None})
    part("range", min(15, kinds * 15 // 4), 15, "use actions from 4 of the groups Apertura, Producto, Cómo funciona, Datos, Historia")
    excess = [text for text, over in (("more than 2 scenes with `chips`", chipped > 2), ("more than 3 camera moves", len(cameras) > 3),
                                      ("one verb in more than 2 scenes", any(count > 2 for count in Counter(verbs).values()))) if over]
    missing += [f"too much: {text}" for text in excess]
    return {"score": max(0, sum(got for got, _ in parts.values()) - 10 * len(excess)), "parts": parts, "missing": missing}


def usage(productions: Path) -> str:
    """Over the videos already designed: what each block was used for, which never were, and what designers asked for."""
    latest: dict[str, Mapping[str, Any]] = {}
    for path in sorted(productions.glob("*/**/*.json"), key=lambda item: item.stat().st_mtime):
        if path.name not in ("cards.json", "scene-cards.json"):
            continue
        try:
            latest[path.relative_to(productions).parts[0]] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    seen: Counter[str] = Counter(name for cards in latest.values() for names in used(cards).values() for name in names)
    wanted = [f"- {item} ({video})" for video, cards in latest.items() for item in cards.get("wanted") or []]
    lines = [f"{len(latest)} videos", "", "| Block | Videos |", "| --- | --- |", *[f"| `{entry['name']}` | {seen[entry['name']]} |" for entry in entries()],
             "", "Never used: " + (", ".join(entry["name"] for entry in entries() if not seen[entry["name"]]) or "none"), "", "Asked for and not in the library:", *(wanted or ["- nothing yet"])]
    return "\n".join(lines)


def skill_text(current: str) -> str:
    head, rest = current.split(OPEN, 1)
    return f"{head}{OPEN}\n\n{menu()}\n\n{CLOSE}{rest.split(CLOSE, 1)[1]}"


def document() -> str:
    return ("# Premium library: the block model\n\nGenerated from `media-blocks/premium/catalog.json` with `python -m atom_media.library`. A **block** is one thing a scene can do (action), "
            "how it is watched (camera) or what is behind it (backdrop).\n\n" + menu() + "\n")


def used(cards: Mapping[str, Any]) -> dict[str, list[str]]:
    """The blocks a video is made of, by kind, each once and in the order they appear."""
    scenes = [scene for scene in cards.get("scenes") or [] if isinstance(scene, dict)]
    theme = cards.get("theme") if isinstance(cards.get("theme"), dict) else {}
    return {"action": list(dict.fromkeys(str(scene.get("verb")) for scene in scenes)),
            "camera": list(dict.fromkeys(str(scene["camera"]) for scene in scenes if scene.get("camera"))),
            "backdrop": [str(theme["backdrop"])] if theme.get("backdrop") else []}


def report(cards: Mapping[str, Any], source: str = "") -> str:
    blocks = used(cards)
    chips = sum(bool(scene.get("chips")) for scene in cards.get("scenes") or [] if isinstance(scene, dict))
    scored = cards.get("premium") or score(cards, source)
    style = (cards.get("theme") or {}).get("style") or "none"
    return f"Premium use {scored['score']}/100 · style {style} · " + " · ".join(f"{kind} {', '.join(names) or 'none'}" for kind, names in blocks.items()) + f" · scenes with chips {chips}"


if __name__ == "__main__":
    if sys.argv[1:2] == ["usage"]:
        print(usage(Path(sys.argv[2])))
        raise SystemExit
    SKILL.write_text(skill_text(SKILL.read_text(encoding="utf-8")), encoding="utf-8")
    DOC.write_text(document(), encoding="utf-8")
