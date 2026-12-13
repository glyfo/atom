"""What a short video is made of: its format, the scenes of its storyboard and the overlays drawn over them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, Sequence

from atom_media.errors import MediaError
from atom_media.tools import json_object

GAP_SECONDS = 0.25


COVER_TOLERANCE = 0.12


POSITIONS = {"top": 0.14, "center": 0.5, "bottom": 0.74}


FONT = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")


class Format:
    """The canvas, the frame rate and the text limit that the profile gives."""

    def __init__(self, profile: Mapping[str, object]) -> None:
        values = profile.get("format")
        brand = profile.get("brand")
        if not isinstance(values, dict) or not isinstance(brand, dict):
            raise MediaError("the profile needs a 'format' and a 'brand' object")
        try:
            self.width, self.height, self.fps = int(values["width"]), int(values["height"]), int(values["fps"])
            self.max_overlay_characters = int(values["max_overlay_characters"])
            self.background, self.text, self.accent = (color(brand[name]) for name in ("background", "text", "accent"))
        except (KeyError, TypeError, ValueError) as error:
            raise MediaError(f"the profile lacks a value of its format or its brand: {error}") from error
        if min(self.width, self.height, self.fps, self.max_overlay_characters) <= 0:
            raise MediaError("the width, the height, the frame rate and the text limit of the format must be positive")


def color(value: object) -> tuple[int, int, int]:
    text = str(value).lstrip("#")
    if len(text) != 6:
        raise ValueError(f"'{value}' is not a color like #112233")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def hex_color(color: tuple[int, int, int]) -> str:
    return "0x%02x%02x%02x" % color


def write_manifest(workspace: Path, name: str, source: str, duration: float, lines: Sequence[Mapping[str, object]]) -> None:
    (workspace / name).write_text(json.dumps({"source": source, "duration_seconds": round(duration, 3), "lines": list(lines)}, ensure_ascii=False, indent=2), encoding="utf-8")


def lines_timed(lines: Sequence[Mapping[str, object]], duration: float) -> bool:
    previous = 0.0
    for line in lines:
        start, end = float(line["start"]), float(line["end"])  # type: ignore[arg-type]
        if start < previous - 0.001 or end <= start or end > duration + 0.05:
            return False
        previous = end
    return bool(lines)


def cut_spans(plan: Mapping[str, object], seconds: float) -> list[tuple[float, float]]:
    keep = plan.get("keep")
    if not isinstance(keep, list) or not keep:
        raise MediaError("the cut plan keeps nothing")
    spans: list[tuple[float, float]] = []
    previous = 0.0
    for item in keep:
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise MediaError(f"a span of the cut plan needs a start and an end in seconds: {error}") from error
        if not (previous - 0.001 <= start < end <= seconds + 0.05):
            raise MediaError(f"the span {start}-{end} is not ordered, or lies outside the recording of {seconds:.2f} s")
        spans.append((start, min(end, seconds)))
        previous = end
    return spans


def read_storyboard(path: Path, canvas: Format, duration: float) -> list[dict[str, object]]:
    """The scenes of a storyboard, checked: they cover the track in order and every overlay can be read."""
    scenes = json_object(path).get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise MediaError("the storyboard has no scenes")
    previous = 0.0
    for index, scene in enumerate(scenes):
        try:
            start, end = float(scene["start"]), float(scene["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise MediaError(f"scene {index + 1} needs a start and an end in seconds: {error}") from error
        if abs(start - previous) > COVER_TOLERANCE or end <= start:
            raise MediaError(f"scene {index + 1} starts at {start} but the track is covered up to {previous}: scenes must follow each other without gaps or overlaps")
        previous = end
        for overlay in scene.get("overlays", []):
            text = str(overlay.get("text", "")).strip()
            if not text or len(text) > canvas.max_overlay_characters:
                raise MediaError(f"scene {index + 1} has an overlay of {len(text)} characters; the limit is {canvas.max_overlay_characters}")
            if overlay.get("position", "bottom") not in POSITIONS:
                raise MediaError(f"scene {index + 1} has an overlay at '{overlay.get('position')}'; the positions are {', '.join(POSITIONS)}")
    if abs(previous - duration) > COVER_TOLERANCE:
        raise MediaError(f"the scenes end at {previous} s and the track lasts {duration:.2f} s")
    return scenes


def draw_overlay(canvas: Format, text: str, position: str):  # type: ignore[no-untyped-def]
    """A transparent canvas with one overlay: a band in the accent color and the text in the text color. Needs Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), max(24, canvas.height // 26))
    box = canvas.width - 2 * (canvas.width // 10)
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= box or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    heights = font.size + 12
    block = heights * len(lines)
    top = int(canvas.height * POSITIONS[position] - block / 2)
    margin = 28
    draw.rounded_rectangle((canvas.width // 10 - margin, top - margin, canvas.width - canvas.width // 10 + margin, top + block + margin), radius=24, fill=(*canvas.accent, 230))
    for index, line in enumerate(lines):
        width = draw.textlength(line, font=font)
        draw.text(((canvas.width - width) / 2, top + index * heights), line, font=font, fill=(*canvas.text, 255))
    return image
