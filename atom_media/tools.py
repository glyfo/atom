"""Small tools that the media libraries share: ffmpeg and ffprobe, and JSON that must be an object."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

from atom_media.errors import MediaError


def json_object(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaError(f"{path.name} is not a readable JSON document: {error}") from error
    if not isinstance(value, dict):
        raise MediaError(f"{path.name} must be a JSON object")
    return value


def ffmpeg(*arguments: str) -> None:
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *arguments], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise MediaError(f"ffmpeg failed: {completed.stderr.strip()[:800]}")


def duration_of(path: Path) -> float:
    completed = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=False)
    try:
        return float(completed.stdout.strip())
    except ValueError as error:
        raise MediaError(f"the duration of {path.name} cannot be read: {completed.stderr.strip()[:300]}") from error


def has_audio(path: Path) -> bool:
    completed = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=False)
    return "audio" in completed.stdout
