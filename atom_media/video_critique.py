"""A reviewer that looks at the frames of the finished video the way a viewer does.

The deterministic review measures the file (loudness, duration, empty frames). It cannot see that a caption sits on top of a headline, that a headline is clipped, that
the main subject of a picture is a smear, or that two scenes look alike: a real video went out with the captions over the headlines in most of its scenes. Here the frames are
laid in contact sheets (a frame every 2.5 s, 6 to a sheet, each with its second) and one call of `claude -p` reads the sheets and lists what a person would call a mistake.

The findings are advisory for now: they are written in the review report and in the trace, and they decide nothing until several rounds have shown how often the reviewer is wrong."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from atom_media.later import Later

from atom_media import claude_cli

Image = Later("PIL.Image")
ImageDraw = Later("PIL.ImageDraw")

FRAME_EVERY_SECONDS = 2.5
PER_SHEET = 6
THUMB_WIDTH, THUMB_HEIGHT = 300, 533
TIMEOUT_SECONDS = 240
ATTEMPTS = 2  # an answer that cannot be read is asked for once more: one bad reply does not lose a whole production
MODEL_VARIABLE = "ATOM_VIDEO_CRITIQUE_MODEL"


KINDS = ("caption-overlaps-text", "text-clipped", "text-too-small", "low-contrast", "subject-blurred", "empty-area", "picture-off-message", "scenes-look-alike", "awkward-crop", "other")


class InstructionsMissing(ValueError):
    """The critic was not given its instructions: they are the `SKILL.md` of the Skill video.critique of the set of definitions, and Atom holds no prompt of its own."""


_INSTRUCTIONS: dict[str, str] = {}


def use_prompts(sections: dict[str, str]) -> None:
    """The instructions of the critic, as the Skill video.critique of the set of definitions writes them (sections system and prompt)."""
    _INSTRUCTIONS.clear()
    _INSTRUCTIONS.update({name: text for name, text in sections.items() if text})


def _instruction(name: str) -> str:
    if not _INSTRUCTIONS.get(name):
        raise InstructionsMissing(f"The video critic has no instructions '{name}': write the section `## {name}` in the SKILL.md of the Skill video.critique of the set of definitions")
    return _INSTRUCTIONS[name]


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
        prompt = _instruction("prompt").format(step=FRAME_EVERY_SECONDS, kinds="|".join(KINDS), paths="\n".join(str(path.resolve()) for path, _ in sheets))
        argv = claude_cli.command(prompt, tools=("Read",), system=_instruction("system"), model=os.environ.get(MODEL_VARIABLE))
        calls: list[dict[str, Any]] = []
        verdict = None
        while verdict is None and len(calls) < ATTEMPTS:
            account, verdict = claude_cli.run_json(argv, work, TIMEOUT_SECONDS)
            calls.append(account)
        account = _total(calls)
    if verdict is None:
        return account
    findings = [{"second": float(item.get("second", 0.0)), "kind": str(item.get("kind", "other")), "severity": "blocker" if item.get("severity") == "blocker" else "minor", "note": str(item.get("note", ""))[:300]}
                for item in verdict.get("findings", []) if isinstance(item, dict)]
    scores = {name: int(value) for name, value in (verdict.get("scores") or {}).items() if isinstance(value, (int, float)) and 1 <= value <= 5}
    return {**account, "findings": findings, "scores": scores, "summary": str(verdict.get("summary", ""))[:500], "frames": sum(len(seconds) for _, seconds in sheets), "sheets": len(sheets)}


def _total(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """The account of the last call with what every call spent: a reply that could not be read cost money too."""
    total = dict(calls[-1])
    if len(calls) > 1:
        total["cost_usd"] = round(sum(float(item.get("cost_usd") or 0.0) for item in calls), 6)
        total["seconds"] = round(sum(float(item.get("seconds") or 0.0) for item in calls), 1)
        for key in ("tokens", "token_detail"):
            names = {name for item in calls for name in (item.get(key) or {})}
            total[key] = {name: sum((item.get(key) or {}).get(name, 0) for item in calls) for name in names}
    total["calls"] = len(calls)
    return total


def event(result: dict[str, Any]) -> dict[str, Any]:
    """The `claude.call` event of the critique, for the cost report."""
    return {"name": "claude.call", "attributes": {"purpose": "video.critique", "scene": "video", "attempt": 1, "model": result.get("model", "default"), "cost_usd": result.get("cost_usd", 0.0), "seconds": result.get("seconds", 0.0),
                                                  **{f"tokens_{name}": value for name, value in (result.get("token_detail") or {}).items()}, "answered": "unavailable" not in result}}


def write(result: dict[str, Any], directory: Path) -> Path:
    target = directory / "critique.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
