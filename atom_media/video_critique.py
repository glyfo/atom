"""A reviewer that looks at the frames of the finished video the way a viewer does.

The deterministic review measures the file (loudness, duration, empty frames). It cannot see that a caption sits on top of a headline, that a headline is clipped, that
the main subject of a picture is a smear, or that two scenes look alike: a real video went out with the captions over the headlines in most of its scenes. Here the frames are
laid in contact sheets (a frame every 2.5 s, 6 to a sheet, each with its second) and one call of `claude -p` reads the sheets and lists what a person would call a mistake.

The findings are advisory for now: they are written in the review report and in the trace, and they decide nothing until several rounds have shown how often the reviewer is wrong."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from atom_media import claude_cli

FRAME_EVERY_SECONDS = 2.5
PER_SHEET = 6
THUMB_WIDTH, THUMB_HEIGHT = 300, 533
TIMEOUT_SECONDS = 240


def use_prompts(sections: dict[str, str]) -> None:
    """The prompts of the critic written in the policies of the set (`policies/video-critic.md`) replace the ones that this code was written with."""
    global SYSTEM, PROMPT
    SYSTEM = sections.get("system") or SYSTEM
    PROMPT = sections.get("prompt") or PROMPT
KINDS = ("caption-overlaps-text", "text-clipped", "text-too-small", "low-contrast", "subject-blurred", "empty-area", "picture-off-message", "scenes-look-alike", "awkward-crop", "other")

SYSTEM = "You are the creative director who signs off a premium vertical video for LinkedIn. You are demanding and concrete, and you answer only with the JSON object that is asked."
PROMPT = """Read the contact sheet images at the paths below. Together they show frames of ONE finished vertical video (1080x1920) taken every {step} s; each frame has its second written on it.
Burned captions (white words, one of them in the accent colour) are meant to sit in the band at the bottom of the frame, below the headline and the cards. Judge the video as a viewer on a phone would.
Answer ONLY with a JSON object:
{{"findings": [{{"second": 0.0, "kind": "{kinds}", "severity": "blocker"|"minor", "note": "what is wrong, in one sentence"}}], "scores": {{"hook": 1-5, "legibility": 1-5, "imagery": 1-5, "polish": 1-5}}, "summary": "two sentences"}}
blocker: a viewer would notice it at once (a caption over a headline, a headline cut by the frame, a subject that is a smear). minor: a refinement. List only what you SEE in the sheets, never what you guess. An empty list is a valid answer.
Sheets:
{paths}"""


def sample_sheets(video: Path, directory: Path, duration: float) -> list[tuple[Path, list[float]]]:
    """The contact sheets of a video: (path, seconds of its frames)."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    seconds = [round(item * FRAME_EVERY_SECONDS + 0.5, 2) for item in range(max(1, int((duration - 0.5) // FRAME_EVERY_SECONDS) + 1)) if item * FRAME_EVERY_SECONDS + 0.5 < duration]
    frames: list[tuple[float, Image.Image]] = []
    for second in seconds:
        target = directory / f"frame-{second:06.2f}.png"
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", str(second), "-i", str(video), "-frames:v", "1", "-vf", f"scale={THUMB_WIDTH}:{THUMB_HEIGHT}", str(target)], check=False, timeout=120)
        if target.is_file():
            frames.append((second, Image.open(target).convert("RGB")))
    sheets: list[tuple[Path, list[float]]] = []
    for index in range(0, len(frames), PER_SHEET):
        group = frames[index:index + PER_SHEET]
        sheet = Image.new("RGB", (THUMB_WIDTH * len(group), THUMB_HEIGHT), (20, 20, 20))
        draw = ImageDraw.Draw(sheet)
        for column, (second, frame) in enumerate(group):
            sheet.paste(frame, (THUMB_WIDTH * column, 0))
            draw.rectangle((THUMB_WIDTH * column, 0, THUMB_WIDTH * column + 70, 22), fill=(0, 0, 0))
            draw.text((THUMB_WIDTH * column + 6, 5), f"{second:.1f} s", fill=(255, 255, 0))
        path = directory / f"sheet-{index // PER_SHEET + 1}.png"
        sheet.save(path)
        sheets.append((path, [second for second, _ in group]))
    return sheets


def critique(video: Path, duration: float) -> dict[str, Any]:
    """The reviewer's findings and what the call cost. `{"unavailable": reason}` when it could not be made."""
    if not claude_cli.available():
        return {"unavailable": "the claude CLI is not available"}
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        sheets = sample_sheets(video, work, duration)
        if not sheets:
            return {"unavailable": "no frame could be taken from the video"}
        prompt = PROMPT.format(step=FRAME_EVERY_SECONDS, kinds="|".join(KINDS), paths="\n".join(str(path.resolve()) for path, _ in sheets))
        account, verdict = claude_cli.run_json(claude_cli.command(prompt, tools=("Read",), system=SYSTEM), work, TIMEOUT_SECONDS)
    if verdict is None:
        return account
    findings = [{"second": float(item.get("second", 0.0)), "kind": str(item.get("kind", "other")), "severity": "blocker" if item.get("severity") == "blocker" else "minor", "note": str(item.get("note", ""))[:300]}
                for item in verdict.get("findings", []) if isinstance(item, dict)]
    scores = {name: int(value) for name, value in (verdict.get("scores") or {}).items() if isinstance(value, (int, float)) and 1 <= value <= 5}
    return {**account, "findings": findings, "scores": scores, "summary": str(verdict.get("summary", ""))[:500], "frames": sum(len(seconds) for _, seconds in sheets), "sheets": len(sheets)}


def event(result: dict[str, Any]) -> dict[str, Any]:
    """The `claude.call` event of the critique, for the cost report."""
    return {"name": "claude.call", "attributes": {"purpose": "video.critique", "scene": "video", "attempt": 1, "model": result.get("model", "default"), "cost_usd": result.get("cost_usd", 0.0), "seconds": result.get("seconds", 0.0),
                                                  **{f"tokens_{name}": value for name, value in (result.get("token_detail") or {}).items()}, "answered": "unavailable" not in result}}


def write(result: dict[str, Any], directory: Path) -> Path:
    target = directory / "critique.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
