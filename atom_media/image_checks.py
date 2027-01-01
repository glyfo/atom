"""Deterministic checks of a generated picture, made before a person looks at it.

Each one was calibrated on real images of the image model: the words that it draws into a picture and the pictures that come out almost alike.
What these cannot see (two photos stacked in one frame, a wrong subject) needs a model that looks at the picture and is left to the review."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
from pathlib import Path

import tempfile

from atom_media.later import Later

ImageFilter = Later("PIL.ImageFilter")
Image = Later("PIL.Image")
ImageChops = Later("PIL.ImageChops")
ImageStat = Later("PIL.ImageStat")

MINIMUM_WORD_CONFIDENCE = 60
MINIMUM_WORD_LETTERS = 4  # the invented words of real pictures had 4 to 7 letters (BUTE, DAITM, JEHILX, ICAECTA); the noise of a texture read as "ome", "Gag" and "lll"
MINIMUM_DISTINCT_LETTERS = 3  # "lll" is not a word
MAXIMUM_DRAWN_WORDS = 0  # no readable word: eight pictures without words gave none in either reading, and "ICAECTA" alone was the lettering of a real defect
NEAR_DUPLICATE_DISTANCE = 16  # of 64 bits: the hash of the structure of the picture
NEAR_DUPLICATE_COLOUR = 32  # mean colour difference of two 12 x 12 thumbnails: the hook and scene-1 of two real runs were at 24.7 and 28.3, the next closest pair at 34.8
WHITE_LEVEL = 235  # the model draws its words in white
MINIMUM_CONTENT = 10  # standard deviation of the luminance: a flat picture has two alike halves and no photograph is flat
STACKED_FRAMES = 26  # mean colour difference between the two sides of the best cut: the two stacked pictures of real runs were at 13.4 and 22.4, the other eight pictures at 31.3 or more (two positives only: a weak calibration)


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _read_boxes(path: Path) -> list[tuple[str, tuple[int, int, int, int]]]:
    """The readable words of a picture with the box of each one: (text, (left, top, width, height))."""
    out = subprocess.run(["tesseract", str(path), "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=120, check=False).stdout
    found = []
    for row in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        try:
            confidence = float(row.get("conf") or -1)
        except ValueError:
            continue
        try:
            box = (int(row["left"]), int(row["top"]), int(row["width"]), int(row["height"]))
        except (ValueError, KeyError, TypeError):
            box = (0, 0, 0, 0)  # a reading without positions still names its words; it just cannot be blurred
        letters = [char.lower() for char in text if char.isalpha()]
        if confidence >= MINIMUM_WORD_CONFIDENCE and len(letters) >= MINIMUM_WORD_LETTERS and len(set(letters)) >= MINIMUM_DISTINCT_LETTERS:
            found.append((text, box))
    return found


def _read(path: Path) -> list[str]:
    return [text for text, _box in _read_boxes(path)]


def _white_page(path: Path) -> Image.Image:
    with Image.open(path) as image:
        red, green, blue = image.convert("RGB").split()
        lightest = ImageChops.darker(ImageChops.darker(red, green), blue)
        return lightest.point(lambda level: 0 if level > WHITE_LEVEL else 255)


def word_boxes(path: Path) -> list[tuple[str, tuple[int, int, int, int]]]:
    """Every readable word with its box, from the two readings (the picture as it is and only its almost-white pixels). Empty when there is no OCR."""
    if not ocr_available():
        return []
    found = _read_boxes(path)
    with tempfile.TemporaryDirectory() as scratch:
        _white_page(path).save(Path(scratch) / "white.png")
        known = {text for text, _box in found}
        found += [(text, box) for text, box in _read_boxes(Path(scratch) / "white.png") if text not in known]
    return found


def suppress_words(path: Path, margin: int = 12) -> list[str]:
    """Blur, in place, the place of every readable word, as a lens that is out of focus there: no model decides it and no picture is drawn again. The words that were there are returned, and
    the picture is read again by the caller: a word that is still readable is still a defect."""
    boxes = word_boxes(path)
    if not boxes:
        return []
    with Image.open(path) as image:
        picture = image.convert("RGB")
    for _text, (left, top, width, height) in boxes:
        box = (max(0, left - margin), max(0, top - margin), min(picture.width, left + width + margin), min(picture.height, top + height + margin))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        radius = max(8, int(max(width, height) * 0.45))
        patch = picture.crop(box).filter(ImageFilter.GaussianBlur(radius))
        feather = Image.new("L", patch.size, 0)
        inner = (margin // 2, margin // 2, patch.width - margin // 2, patch.height - margin // 2)
        feather.paste(255, inner)
        picture.paste(patch, box[:2], feather.filter(ImageFilter.GaussianBlur(max(2, margin // 2))))
    picture.save(path, format="PNG")
    return [text for text, _box in boxes]


def drawn_words(path: Path) -> list[str] | None:
    """The readable words that the picture shows, or None when there is no OCR to ask (the check is then reported as not made, never as passed).

    Two readings: the picture as it is, and only its almost-white pixels on a white page. The model draws its words in white over a busy photograph,
    and the first reading alone did not see "ICAECTA" over grass; the second read it at 92 and found nothing in eight pictures without words."""
    if not ocr_available():
        return None
    return [text for text, _box in word_boxes(path)]


def difference_hash(path: Path, size: int = 8) -> int:
    with Image.open(path) as image:
        gray = image.convert("L").resize((size + 1, size), Image.LANCZOS)
        pixels = gray.load()
        bits = 0
        for row in range(size):
            for column in range(size):
                bits = (bits << 1) | (pixels[column, row] > pixels[column + 1, row])
        return bits


def thumbnail(path: Path, size: int = 12) -> list[int]:
    with Image.open(path) as image:
        return list(image.convert("RGB").resize((size, size), Image.BILINEAR).tobytes())


def colour_distance(first: list[int], second: list[int]) -> float:
    return sum(abs(a - b) for a, b in zip(first, second)) / len(first)


def fingerprint(path: Path) -> tuple[int, list[int]] | None:
    """What is kept of a picture to compare it with the others: the hash of its structure and a thumbnail of its colours. None when the file does not decode."""
    try:
        return difference_hash(path), thumbnail(path)
    except OSError:
        return None


def distance(first: int, second: int) -> int:
    return bin(first ^ second).count("1")


def stacked_frames(path: Path) -> float:
    """How alike are the two sides of the best horizontal cut (between 25% and 75% of the height). The model sometimes answers with two photographs one over the other, and then both sides show the same scene."""
    with Image.open(path) as image:
        picture = image.convert("RGB")
        if ImageStat.Stat(picture.convert("L")).stddev[0] < MINIMUM_CONTENT:
            return 255.0
        width, height = picture.size
        best = 255.0
        for cut in range(int(height * 0.25), int(height * 0.75), max(1, int(height * 0.02))):
            above = list(picture.crop((0, 0, width, cut)).resize((12, 12), Image.BILINEAR).tobytes())
            below = list(picture.crop((0, cut, width, height)).resize((12, 12), Image.BILINEAR).tobytes())
            best = min(best, sum(abs(a - b) for a, b in zip(above, below)) / len(above))
        return best


def detail_share(path: Path) -> float | None:
    """The share of the picture (in tiles of 64 px at 640 x 960) that has real detail. A picture of a blurred subject is mostly tiles without detail (0.22 against 0.49 to 0.67 in the five of a real video).
    It is only measured and written down, to calibrate against more videos: with one bad picture it is not a limit, and the review that looks at the picture decides."""
    try:
        import numpy
        with Image.open(path) as image:
            gray = numpy.asarray(image.convert("L").resize((640, 960)), dtype=float)
        laplacian = gray[1:-1, 1:-1] * 4 - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
        tiles = [laplacian[y:y + 64, x:x + 64].var() for y in range(0, laplacian.shape[0] - 64, 64) for x in range(0, laplacian.shape[1] - 64, 64)]
        return round(sum(1 for value in tiles if value > 20) / len(tiles), 2)
    except (ImportError, OSError, ValueError, ZeroDivisionError):
        return None


def defects(path: Path, others: dict[str, tuple[int, list[int]]]) -> tuple[list[dict[str, object]], dict[str, object]]:
    """The defects of one picture and what was measured. `others` maps the scene of every picture already kept to its fingerprint."""
    found: list[dict[str, object]] = []
    own = fingerprint(path)
    if own is None:
        return [{"defect": "unreadable-image"}], {"ocr": "not-made", "drawn_words": [], "nearest_picture": None}
    words = drawn_words(path)
    stacked = stacked_frames(path)
    measured: dict[str, object] = {"ocr": "unavailable" if words is None else "made", "drawn_words": words or [], "stacked_frames_distance": round(stacked, 1), "detail_share": detail_share(path)}
    if stacked <= STACKED_FRAMES:
        found.append({"defect": "stacked-frames", "distance": round(stacked, 1)})
    if words is not None and len(words) > MAXIMUM_DRAWN_WORDS:
        found.append({"defect": "text-in-image", "words": words[:8]})
    nearest = min(((distance(own[0], other[0]), scene) for scene, other in others.items()), default=None)
    closest = min(((colour_distance(own[1], other[1]), scene) for scene, other in others.items()), default=None)
    measured["nearest_picture"] = {"scene": nearest[1], "distance": nearest[0], "colour_distance": round(closest[0], 1) if closest else None} if nearest else None
    if nearest is not None and nearest[0] <= NEAR_DUPLICATE_DISTANCE:
        found.append({"defect": "near-duplicate", "of": nearest[1], "distance": nearest[0]})
    elif closest is not None and closest[0] <= NEAR_DUPLICATE_COLOUR:
        found.append({"defect": "near-duplicate", "of": closest[1], "colour_distance": round(closest[0], 1)})
    return found, measured
