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
{"single_photograph": true|false, "words_in_image": true|false, "flat_opaque_block": true|false, "subject_visible": true|false, "defects": ["..."]}
single_photograph is false when the frame is two or more photographs one over the other (or a collage, poster or split panel).
words_in_image is true when any letters or words are drawn in the picture. flat_opaque_block is true when a large rectangle of one flat colour (black, white or grey) covers part of the frame as if it were pasted on.
subject_visible is false when the main subject is hard to see: the frame is almost all black or flat and the subject is lost in it, or it is tiny, blurred or cut so that it cannot be recognised. Empty space around a clear subject is wanted and does not make it false.
A soft shadow, a dark wall, an empty sky or haze (even a very smooth gradient) or a plain background that belongs to the photograph is NOT a flat opaque block: it has no hard straight edge. Marks that belong to an object (a scale on a tool, a grain) are not words."""
TIMEOUT_SECONDS = 180


def available() -> bool:
    """The review costs money, so it is off unless it is asked for: `atom factory produce` asks for it (ATOM_IMAGE_REVIEW=on), a test or a manual call does not."""
    return os.environ.get("ATOM_IMAGE_REVIEW", "off").lower() == "on" and shutil.which("claude") is not None


def review(path: Path) -> dict[str, Any]:
    """The judgment of one picture, with what it cost. `{"unavailable": reason}` when it could not be made: that is never a pass."""
    if not available():
        return {"unavailable": "the review is off or the claude CLI is not available"}
    command = ["claude", "-p", PROMPT + "\n\nPath: " + str(path.resolve()), "--allowedTools", "Read", "--output-format", "json"]
    if os.environ.get("ATOM_IMAGE_REVIEW_MODEL"):
        command += ["--model", os.environ["ATOM_IMAGE_REVIEW_MODEL"]]
    started = time.monotonic()
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, cwd=path.parent, check=False)
        document = json.loads(process.stdout)
        verdict = json.loads(re.search(r"\{.*\}", str(document["result"]), re.DOTALL).group(0))  # type: ignore[union-attr]
        usage = document.get("usage") or {}
        return {
            "single_photograph": bool(verdict["single_photograph"]), "words_in_image": bool(verdict["words_in_image"]), "flat_opaque_block": bool(verdict["flat_opaque_block"]), "subject_visible": bool(verdict.get("subject_visible", True)),
            "notes": [str(item) for item in verdict.get("defects", [])][:5], "cost_usd": float(document.get("total_cost_usd") or 0.0),
            "tokens": {"input": int(usage.get("input_tokens", 0)) + int(usage.get("cache_creation_input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0)), "output": int(usage.get("output_tokens", 0))},
            "seconds": round(time.monotonic() - started, 1),
        }
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        return {"unavailable": f"{type(error).__name__}: {error}"}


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
    started = time.monotonic()
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, cwd=first.parent, check=False)
        document = json.loads(process.stdout)
        verdict = json.loads(re.search(r"\{.*\}", str(document["result"]), re.DOTALL).group(0))  # type: ignore[union-attr]
        usage = document.get("usage") or {}
        return {"repeated": bool(verdict["repeated"]), "why": str(verdict.get("why", ""))[:300], "cost_usd": float(document.get("total_cost_usd") or 0.0),
                "tokens": {"input": int(usage.get("input_tokens", 0)) + int(usage.get("cache_creation_input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0)), "output": int(usage.get("output_tokens", 0))},
                "seconds": round(time.monotonic() - started, 1)}
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        return {"unavailable": f"{type(error).__name__}: {error}"}


def defects_of(judgment: dict[str, Any]) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    notes = judgment.get("notes", [])
    if judgment.get("single_photograph") is False:
        found.append({"defect": "stacked-frames", "source": "vision", "notes": notes})
    if judgment.get("words_in_image") is True:
        found.append({"defect": "text-in-image", "source": "vision", "notes": notes})
    if judgment.get("subject_visible") is False:
        found.append({"defect": "weak-subject", "source": "vision", "notes": notes})
    if judgment.get("flat_opaque_block") is True:
        found.append({"defect": "flat-block", "source": "vision", "notes": notes})
    return found
