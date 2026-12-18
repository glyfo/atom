"""Deterministic checks of a generated picture, made before a person looks at it.

Each one was calibrated on real images of the image model: the words that it draws into a picture and the pictures that come out almost alike.
What these cannot see (two photos stacked in one frame, a wrong subject) needs a model that looks at the picture and is left to the review."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MINIMUM_WORD_CONFIDENCE = 60
MINIMUM_WORD_LETTERS = 3
MAXIMUM_DRAWN_WORDS = 1  # a real photograph may carry one stray mark; two readable words are lettering
NEAR_DUPLICATE_DISTANCE = 16  # of 64 bits: hook and scene-1 of a real run were at 15, every other pair at 20 or more


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def drawn_words(path: Path) -> list[str] | None:
    """The readable words that the picture shows, or None when there is no OCR to ask (the check is then reported as not made, never as passed)."""
    if not ocr_available():
        return None
    out = subprocess.run(["tesseract", str(path), "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=120, check=False).stdout
    rows = csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE)
    found = []
    for row in rows:
        text = (row.get("text") or "").strip()
        try:
            confidence = float(row.get("conf") or -1)
        except ValueError:
            continue
        if confidence >= MINIMUM_WORD_CONFIDENCE and sum(char.isalpha() for char in text) >= MINIMUM_WORD_LETTERS:
            found.append(text)
    return found


def difference_hash(path: Path, size: int = 8) -> int:
    with Image.open(path) as image:
        gray = image.convert("L").resize((size + 1, size), Image.LANCZOS)
        pixels = gray.load()
        bits = 0
        for row in range(size):
            for column in range(size):
                bits = (bits << 1) | (pixels[column, row] > pixels[column + 1, row])
        return bits


def readable_hash(path: Path) -> int | None:
    """The hash of a picture, or None when the file does not decode."""
    try:
        return difference_hash(path)
    except (OSError, UnidentifiedImageError):
        return None


def distance(first: int, second: int) -> int:
    return bin(first ^ second).count("1")


def defects(path: Path, others: dict[str, int]) -> tuple[list[dict[str, object]], dict[str, object]]:
    """The defects of one picture and what was measured. `others` maps the scene of every picture already kept to its hash."""
    found: list[dict[str, object]] = []
    own = readable_hash(path)
    if own is None:
        return [{"defect": "unreadable-image"}], {"ocr": "not-made", "drawn_words": [], "nearest_picture": None}
    words = drawn_words(path)
    measured: dict[str, object] = {"ocr": "unavailable" if words is None else "made", "drawn_words": words or []}
    if words is not None and len(words) > MAXIMUM_DRAWN_WORDS:
        found.append({"defect": "text-in-image", "words": words[:8]})
    nearest = min(((distance(own, hashed), scene) for scene, hashed in others.items()), default=None)
    measured["nearest_picture"] = {"scene": nearest[1], "distance": nearest[0]} if nearest else None
    if nearest is not None and nearest[0] <= NEAR_DUPLICATE_DISTANCE:
        found.append({"defect": "near-duplicate", "of": nearest[1], "distance": nearest[0]})
    return found, measured
