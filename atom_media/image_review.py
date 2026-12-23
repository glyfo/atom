"""A model that looks at a generated picture and says what the deterministic checks cannot see.

Calibrated on fifteen pictures of the image model whose answer was known: it saw the six that are two or more photographs one over the other, the five with words
drawn in them, and it passed the seven good ones (it even said that the scale marks of a caliper were part of the object and not lettering). A picture costs about
seven cents and four seconds. It runs only on a picture that the deterministic checks already passed, and a defect makes the picture be made again.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from atom_media import claude_cli

TIMEOUT_SECONDS = 180


class InstructionsMissing(ValueError):
    """The reviewer was not given its instructions: they are the `SKILL.md` of the Skill image.review of the set of definitions, and Atom holds no prompt of its own."""


_INSTRUCTIONS: dict[str, str] = {}


def use_prompts(sections: dict[str, str]) -> None:
    """The instructions of the reviewer, as the Skill image.review of the set of definitions writes them (sections technical, message, repeat and system)."""
    _INSTRUCTIONS.clear()
    _INSTRUCTIONS.update({name: text for name, text in sections.items() if text})


def _instruction(name: str) -> str:
    if not _INSTRUCTIONS.get(name):
        raise InstructionsMissing(f"The picture reviewer has no instructions '{name}': write the section `## {name}` in the SKILL.md of the Skill image.review of the set of definitions")
    return _INSTRUCTIONS[name]


def scene_text(scene: dict[str, Any] | None) -> str:
    """The scene as the judge reads it: the sentence on the screen first, then what is said and what was asked of the model. Empty when the scene has no sentence."""
    if not scene or not any(str(scene.get(key) or "").strip() for key in ("on_screen_text", "narration")):
        return ""
    labels = (("on_screen_text", "Sentence on screen"), ("narration", "Narration"), ("scenario", "Moment that the picture was meant to show"), ("image_prompt", "Prompt the image model was given"))
    return "\n".join(f"{label}: {str(scene[key]).strip()}" for key, label in labels if str(scene.get(key) or "").strip())


def available() -> bool:
    """The review costs money, so it is off unless it is asked for: `atom factory produce` asks for it (ATOM_IMAGE_REVIEW=on), a test or a manual call does not."""
    return os.environ.get("ATOM_IMAGE_REVIEW", "off").lower() == "on" and shutil.which("claude") is not None


def _review_once(path: Path, scene: dict[str, Any] | None = None) -> dict[str, Any]:
    """The judgment of one picture, with what it cost, in ONE call. With the scene (on_screen_text, narration, image_prompt) it also says whether the picture supports the message.
    `{"unavailable": reason}` when it could not be made: that is never a pass."""
    if not available():
        return {"unavailable": "the review is off or the claude CLI is not available"}
    about = scene_text(scene)
    command = claude_cli.command(_instruction("technical") + ("\n" + _instruction("message").format(scene=about) if about else "") + "\n\nPath: " + str(path.resolve()), tools=("Read",), system=_instruction("system"))
    account, verdict = claude_cli.run_json(command, path.parent, TIMEOUT_SECONDS)
    if verdict is None:
        return account
    try:
        extra: dict[str, Any] = {}
        if about and isinstance(verdict.get("supports_message"), bool):  # a missing answer claims nothing
            extra = {"supports_message": verdict["supports_message"], "better_subject": str(verdict.get("better_subject") or "").strip()[:200]}
        return {
            **account, **extra, "single_photograph": bool(verdict["single_photograph"]), "words_in_image": bool(verdict["words_in_image"]), "flat_opaque_block": bool(verdict["flat_opaque_block"]), "subject_visible": bool(verdict.get("subject_visible", True)), "in_focus": bool(verdict.get("in_focus", True)), "anatomy_ok": bool(verdict.get("anatomy_ok", True)),
            **({"quality": int(verdict["quality"])} if isinstance(verdict.get("quality"), (int, float)) else {}),
            **({"words_read": [str(word) for word in verdict["words_read"]]} if isinstance(verdict.get("words_read"), list) else {}),
            "notes": [str(item) for item in verdict.get("defects", [])][:5],
        }
    except (KeyError, TypeError, ValueError) as error:
        return {**account, "unavailable": f"{type(error).__name__}: {error}"}


def repeated(first: Path, second: Path) -> dict[str, Any]:
    """Whether two pictures of one video repeat each other. The cheap measures only propose the pair: a dark hall and a dark conveyor are close for them and different for a person."""
    if not available():
        return {"unavailable": "the review is off or the claude CLI is not available"}
    command = claude_cli.command(_instruction("repeat") + f"\n\nFirst: {first.resolve()}\nSecond: {second.resolve()}", tools=("Read",), system=_instruction("system"))
    account, verdict = claude_cli.run_json(command, first.parent, TIMEOUT_SECONDS)
    if verdict is None:
        return account
    try:
        return {**account, "repeated": bool(verdict["repeated"]), "why": str(verdict.get("why", ""))[:300]}
    except (KeyError, TypeError, ValueError) as error:
        return {**account, "unavailable": f"{type(error).__name__}: {error}"}


def defects_of(judgment: dict[str, Any]) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    notes = judgment.get("notes", [])
    if judgment.get("single_photograph") is False:
        found.append({"defect": "stacked-frames", "source": "vision", "notes": notes})
    # A claim of words needs its evidence: when the reviewer is asked for the words that it reads, the claim counts only if it names a word of three letters or more (marks that are not words do not).
    read = judgment.get("words_read")
    if judgment.get("words_in_image") is True and (read is None or any(sum(char.isalpha() for char in word) >= 3 for word in read)):
        found.append({"defect": "text-in-image", "source": "vision", "notes": notes, "better_subject": judgment.get("better_subject", "")})
    if judgment.get("subject_visible") is False or judgment.get("in_focus") is False:
        found.append({"defect": "weak-subject", "source": "vision", "notes": notes})
    if judgment.get("anatomy_ok") is False:
        found.append({"defect": "bad-anatomy", "source": "vision", "notes": notes})
    if judgment.get("supports_message") is False:
        found.append({"defect": "off-message", "source": "vision", "notes": notes, "better_subject": judgment.get("better_subject", "")})
    if judgment.get("flat_opaque_block") is True:
        found.append({"defect": "flat-block", "source": "vision", "notes": notes})
    return found


def votes() -> int:
    """How many readings decide a defect (the environment of the set of definitions: ATOM_IMAGE_REVIEW_VOTES, an odd number; 1 = one reading)."""
    try:
        return max(1, int(os.environ.get("ATOM_IMAGE_REVIEW_VOTES", "1") or 1))
    except ValueError:
        return 1


def review(path: Path, scene: dict[str, Any] | None = None) -> dict[str, Any]:
    """The judgment of one picture. A model that reads the same picture twice does not always say the same, so a reading that finds a defect is confirmed: the other readings
    are made and the defects that most of them name are the verdict (a clean first reading is kept as it is: the deterministic checks stand behind it)."""
    first = _review_once(path, scene)
    count = votes()
    if count <= 1 or "unavailable" in first or not defects_of(first):
        return first
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=count - 1) as pool:
        others = list(pool.map(lambda _: _review_once(path, scene), range(count - 1)))
    readings = [first] + [item for item in others if "unavailable" not in item]
    kinds = [frozenset(str(item["defect"]) for item in defects_of(reading)) for reading in readings]
    wanted = {kind for kind in set().union(*kinds) if sum(1 for found in kinds if kind in found) * 2 > len(readings)}
    chosen = next((reading for reading, found in zip(readings, kinds) if set(found) == wanted), None)
    if chosen is None:  # no single reading is the majority: the clean one if the majority is clean, else the first that names a majority defect
        chosen = next((reading for reading, found in zip(readings, kinds) if wanted and wanted <= set(found)), None) or next((reading for reading, found in zip(readings, kinds) if not found), first)
    account: dict[str, Any] = {"cost_usd": sum(float(reading.get("cost_usd") or 0.0) for reading in readings)}
    if all(isinstance(reading.get("tokens"), dict) for reading in readings):
        account["tokens"] = {key: sum(int(reading["tokens"].get(key) or 0) for reading in readings) for key in ("input", "output")}
    return {**chosen, **account, "votes": [sorted(found) for found in kinds], "decided": sorted(wanted)}
