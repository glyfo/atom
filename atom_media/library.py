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
KINDS = {"action": "`verb` of a scene", "camera": "`camera` of a scene"}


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
            rows += [f"| `{e['name']}` | {e['category']} | {_cell(e['shows'])} | {_cell(e['limits'])} | {_cell(', '.join(e['composes']) or '-')} | {_cell(e['avoid_when'])} |" for e in entries(kind)]
        else:
            rows = ["| Name | Shows | Best for | Not when |", "| --- | --- | --- | --- |"]
            rows += [f"| `{e['name']}` | {_cell(e['shows'])} | {_cell(e['best_for'])} | {_cell(e['avoid_when'])} |" for e in entries(kind)]
        parts.append(f"**{kind.capitalize()}** ({where})\n\n" + "\n".join(rows))
    rows = ["| Name | Look | `theme.ground`, `theme.shape` | Camera |", "| --- | --- | --- | --- |"]
    rows += [f"| `{e['name']}` | {_cell(e['shows'])} | {e['theme']['ground']}, {e['theme']['shape']} | {', '.join(e['cameras'])} |" for e in load()["styles"]]
    parts.insert(0, "**Style** (`theme.style`, choose it first)\n\n" + "\n".join(rows))
    return "\n\n".join(parts)


def styles() -> dict[str, dict[str, Any]]:
    return {style["name"]: style for style in load()["styles"]}


DATA_ACTIONS = ("bars", "chart", "share", "count")
CHIP_ACTIONS = ("count", "share", "gap", "fill", "queue", "line")
OPENING_ACTIONS = ("statement", "versus", "count")
FIGURE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|percent\b|x\b)|[$€]\s*\d", re.I)
LEAST_SCORE = 70


def score(cards: Mapping[str, Any], source: str = "") -> dict[str, Any]:
    """How well a video keeps the keynote style, 0 to 100, and what it lacks. What earns is a clear frame; adding blocks earns nothing."""
    scenes = [scene for scene in cards.get("scenes") or [] if isinstance(scene, dict)]
    theme = cards.get("theme") if isinstance(cards.get("theme"), dict) else {}
    verbs = [str(scene.get("verb")) for scene in scenes]
    style = styles().get(str(theme.get("style")))
    cameras = [str(scene["camera"]) for scene in scenes if scene.get("camera")]
    headlines = [str(scene.get("big", "")) for scene in scenes]
    parts: dict[str, list[int]] = {}
    missing: list[str] = []

    def part(name: str, got: int, most: int, lack: str) -> None:
        parts[name] = [got, most]
        if got < most:
            missing.append(lack)

    part("opening", 20 if verbs and verbs[0] in OPENING_ACTIONS else 0, 20, f"open with one of {', '.join(OPENING_ACTIONS)}")
    part("style", 20 if style and theme.get("ground") == style["theme"]["ground"] else 0, 20, "use the style `keynote`")
    part("data", 20 if not FIGURE.search(source) or set(verbs) & set(DATA_ACTIONS) else 0, 20, f"the newsletter states figures: show one with {', '.join(DATA_ACTIONS)}")
    part("short words", 20 if all(len(text.split()) <= 6 for text in headlines) else 0, 20, "a headline has 6 words at most")
    part("variety", round(20 * len(set(verbs)) / len(verbs)) if verbs else 0, 20, "a verb is repeated: another block would show that beat better")
    excess = [text for text, over in (("`chips` in more than one scene", sum(bool(scene.get("chips")) for scene in scenes) > 1), ("more than one camera move", len(cameras) > 1),
                                      ("`sub` under more than two headlines", sum(bool(scene.get("sub")) for scene in scenes) > 2), ("more than 7 scenes", len(scenes) > 7)) if over]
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
            "how it is watched (camera).\n\n" + menu() + "\n")


def used(cards: Mapping[str, Any]) -> dict[str, list[str]]:
    """The blocks a video is made of, by kind, each once and in the order they appear."""
    scenes = [scene for scene in cards.get("scenes") or [] if isinstance(scene, dict)]
    theme = cards.get("theme") if isinstance(cards.get("theme"), dict) else {}
    return {"action": list(dict.fromkeys(str(scene.get("verb")) for scene in scenes)),
            "camera": list(dict.fromkeys(str(scene["camera"]) for scene in scenes if scene.get("camera")))}


def report(cards: Mapping[str, Any], source: str = "") -> str:
    blocks = used(cards)
    chips = sum(bool(scene.get("chips")) for scene in cards.get("scenes") or [] if isinstance(scene, dict))
    scored = cards.get("premium") or score(cards, source)
    style = (cards.get("theme") or {}).get("style") or "none"
    return f"Keynote {scored['score']}/100 · style {style} · " + " · ".join(f"{kind} {', '.join(names) or 'none'}" for kind, names in blocks.items()) + f" · scenes with chips {chips}"


if __name__ == "__main__":
    if sys.argv[1:2] == ["usage"]:
        print(usage(Path(sys.argv[2])))
        raise SystemExit
    SKILL.write_text(skill_text(SKILL.read_text(encoding="utf-8")), encoding="utf-8")
    DOC.write_text(document(), encoding="utf-8")
