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

PROMPT = """Read the image file at the path I give you and judge it as a frame of a premium vertical video. Answer ONLY with a JSON object:
{"single_photograph": true|false, "words_in_image": true|false, "flat_opaque_block": true|false, "subject_visible": true|false, "in_focus": true|false, "defects": ["..."]}
single_photograph is false when the frame is two or more photographs one over the other (or a collage, poster or split panel).
words_in_image is true when any letters or words are drawn in the picture. flat_opaque_block is true when a large rectangle of one flat colour (black, white or grey) covers part of the frame as if it were pasted on.
subject_visible is false when the main subject is hard to see: the frame is almost all black or flat and the subject is lost in it, or it is tiny, blurred or cut so that it cannot be recognised. Empty space around a clear subject is wanted and does not make it false.
in_focus is false when the main subject, the thing a viewer is meant to look at, is out of focus or smeared (a smooth blur where its edges and surface should be) or so dark that its shape cannot be read at the size of a phone; a soft background behind a sharp subject is wanted and does not make it false. Be strict: the last picture of a video is the one that stays in the memory.
A soft shadow, a dark wall, an empty sky or haze (even a very smooth gradient) or a plain background that belongs to the photograph is NOT a flat opaque block: it has no hard straight edge. Marks that belong to an object (a scale on a tool, a grain) are not words."""
MESSAGE_PROMPT = """
Besides the technical judgment, judge whether the picture SUPPORTS THE MESSAGE of its scene. This is the scene it will be shown in:
{scene}
Add two fields to the JSON: "supports_message": true|false and "better_subject": "..." (one concrete photographable subject of at most 15 words, a single object or a single place with no writing, marks, screens or charts, never a comparison, a contrast or one item that differs from others around it (the picture model draws that as two stacked frames), that would stand for the idea of the sentence; always give it when supports_message is false or words_in_image is true, else ""). When it is false, say why in "defects".
Be strict: a viewer reads the on-screen sentence while this picture is behind it. The picture may be a metaphor, but the viewer must see a plausible link between what is pictured and the sentence (the same activity or domain, or a clear symbol of the idea, such as accumulation for 'a pile grows', blank paper for 'forgets a rule', an empty orderly hall for 'the factory'). If the viewer would think "why is that there" it is false: a generic object that only looks nice or shares the mood (a key, gloves, a hard hat, a plant, a lamp) is false when nothing in the sentence is about it, and a sentence about a statistic, a decision or a question is not served by an arbitrary object. Do not be fooled by the image prompt: judge what is actually seen against the sentence.
Judge only the link between the picture and the sentence. Whether the picture follows the image prompt (a hand missing, another object than asked) is not your question and never makes it false. A sentence about a statistic, a forecast or a rule of abstract things (agents, enterprises, models, governance) cannot be photographed itself: a calm setting of its domain (an orderly hall or archive, an office desk, a rack room, a workbench) supports it, and you must not ask for the statistic, the approval or the learning to be visible.
Do NOT flag an abstract or atmospheric picture (soft light, empty space, haze, a calm industrial or office setting) that is plausible for the sentence; false is for a picture that points at something else."""
TIMEOUT_SECONDS = 180


def scene_text(scene: dict[str, Any] | None) -> str:
    """The scene as the judge reads it: the sentence on the screen first, then what is said and what was asked of the model. Empty when the scene has no sentence."""
    if not scene or not any(str(scene.get(key) or "").strip() for key in ("on_screen_text", "narration")):
        return ""
    labels = (("on_screen_text", "Sentence on screen"), ("narration", "Narration"), ("image_prompt", "Prompt the image model was given"))
    return "\n".join(f"{label}: {str(scene[key]).strip()}" for key, label in labels if str(scene.get(key) or "").strip())


def available() -> bool:
    """The review costs money, so it is off unless it is asked for: `atom factory produce` asks for it (ATOM_IMAGE_REVIEW=on), a test or a manual call does not."""
    return os.environ.get("ATOM_IMAGE_REVIEW", "off").lower() == "on" and shutil.which("claude") is not None


def _accounting(document: dict[str, Any], started: float) -> dict[str, Any]:
    """What one `claude -p` call spent, as the CLI says it: cost, tokens (the cache is counted apart), model and seconds."""
    usage = document.get("usage") or {}
    detail = {"input": int(usage.get("input_tokens", 0)), "cache_creation": int(usage.get("cache_creation_input_tokens", 0)), "cache_read": int(usage.get("cache_read_input_tokens", 0)), "output": int(usage.get("output_tokens", 0))}
    return {"cost_usd": float(document.get("total_cost_usd") or 0.0), "tokens": {"input": detail["input"] + detail["cache_creation"] + detail["cache_read"], "output": detail["output"]},
            "token_detail": detail, "model": ", ".join(sorted(document.get("modelUsage") or {})) or "default", "seconds": round(time.monotonic() - started, 1)}


def _run(command: list[str], cwd: Path) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The answer of the CLI and what it spent. A call whose answer cannot be read still cost money: its accounting comes back with the error."""
    started = time.monotonic()
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, cwd=cwd, check=False)
    except (subprocess.TimeoutExpired, OSError) as error:
        return {"unavailable": f"{type(error).__name__}: {error}", "seconds": round(time.monotonic() - started, 1)}, None
    try:
        document = json.loads(process.stdout)
        account = _accounting(document, started)
        verdict = json.loads(re.search(r"\{.*\}", str(document["result"]), re.DOTALL).group(0))  # type: ignore[union-attr]
        return account, verdict
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        spent = _accounting(document, started) if "document" in locals() and isinstance(document, dict) else {}
        return {**spent, "unavailable": f"{type(error).__name__}: {error}"}, None


def review(path: Path, scene: dict[str, Any] | None = None) -> dict[str, Any]:
    """The judgment of one picture, with what it cost, in ONE call. With the scene (on_screen_text, narration, image_prompt) it also says whether the picture supports the message.
    `{"unavailable": reason}` when it could not be made: that is never a pass."""
    if not available():
        return {"unavailable": "the review is off or the claude CLI is not available"}
    about = scene_text(scene)
    command = ["claude", "-p", PROMPT + (MESSAGE_PROMPT.format(scene=about) if about else "") + "\n\nPath: " + str(path.resolve()), "--allowedTools", "Read", "--output-format", "json"]
    if os.environ.get("ATOM_IMAGE_REVIEW_MODEL"):
        command += ["--model", os.environ["ATOM_IMAGE_REVIEW_MODEL"]]
    account, verdict = _run(command, path.parent)
    if verdict is None:
        return account
    try:
        extra: dict[str, Any] = {}
        if about and isinstance(verdict.get("supports_message"), bool):  # a missing answer claims nothing
            extra = {"supports_message": verdict["supports_message"], "better_subject": str(verdict.get("better_subject") or "").strip()[:200]}
        return {
            **account, **extra, "single_photograph": bool(verdict["single_photograph"]), "words_in_image": bool(verdict["words_in_image"]), "flat_opaque_block": bool(verdict["flat_opaque_block"]), "subject_visible": bool(verdict.get("subject_visible", True)), "in_focus": bool(verdict.get("in_focus", True)),
            "notes": [str(item) for item in verdict.get("defects", [])][:5],
        }
    except (KeyError, TypeError, ValueError) as error:
        return {**account, "unavailable": f"{type(error).__name__}: {error}"}


REPEAT_PROMPT = """Read the two image files at the paths I give you. They are two frames of the same short video. Answer ONLY with a JSON object:
{"repeated": true|false, "why": "..."}
repeated is true when a viewer would feel that the same picture is shown twice: the same subject in a similar composition (for example two stacks of paper on a desk, or the same hall from a slightly different angle).
It is false when the subjects differ, even if both are dark, low-key or built around one object in the middle of the frame."""


def repeated(first: Path, second: Path) -> dict[str, Any]:
    """Whether two pictures of one video repeat each other. The cheap measures only propose the pair: a dark hall and a dark conveyor are close for them and different for a person."""
    if not available():
        return {"unavailable": "the review is off or the claude CLI is not available"}
    command = ["claude", "-p", REPEAT_PROMPT + f"\n\nFirst: {first.resolve()}\nSecond: {second.resolve()}", "--allowedTools", "Read", "--output-format", "json"]
    if os.environ.get("ATOM_IMAGE_REVIEW_MODEL"):
        command += ["--model", os.environ["ATOM_IMAGE_REVIEW_MODEL"]]
    account, verdict = _run(command, first.parent)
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
    if judgment.get("words_in_image") is True:
        found.append({"defect": "text-in-image", "source": "vision", "notes": notes, "better_subject": judgment.get("better_subject", "")})
    if judgment.get("subject_visible") is False or judgment.get("in_focus") is False:
        found.append({"defect": "weak-subject", "source": "vision", "notes": notes})
    if judgment.get("supports_message") is False:
        found.append({"defect": "off-message", "source": "vision", "notes": notes, "better_subject": judgment.get("better_subject", "")})
    if judgment.get("flat_opaque_block") is True:
        found.append({"defect": "flat-block", "source": "vision", "notes": notes})
    return found
