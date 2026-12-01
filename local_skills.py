"""Deterministic local Skills for LinkedIn video production."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


class LocalSkillError(Exception):
    pass


def load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise LocalSkillError(f"Cannot read JSON input: {path}") from error
    if not isinstance(value, dict):
        raise LocalSkillError("Input must be a JSON object")
    return value


def probe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LocalSkillError(f"Media file does not exist: {path}")
    if not shutil.which("ffprobe"):
        raise LocalSkillError("ffprobe is required. Install it with: brew install ffmpeg")
    result = subprocess.run([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path),
    ], capture_output=True, text=True, check=False)
    if result.returncode:
        raise LocalSkillError(f"FFprobe failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def script_to_captions(request_path: Path, output: Path) -> dict[str, Any]:
    request = load_object(request_path)
    cues = request.get("cues")
    if not isinstance(cues, list) or not cues:
        raise LocalSkillError("cues must be a nonempty array")
    def stamp(seconds: float) -> str:
        millis = round(seconds * 1000)
        return f"{millis // 3600000:02}:{millis // 60000 % 60:02}:{millis // 1000 % 60:02},{millis % 1000:03}"
    lines: list[str] = []
    previous_end = 0.0
    for number, cue in enumerate(cues, 1):
        if not isinstance(cue, dict) or not isinstance(cue.get("text"), str):
            raise LocalSkillError("Every cue requires text")
        start, end = cue.get("start_seconds"), cue.get("end_seconds")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or start < 0 or end <= start:
            raise LocalSkillError("Every cue requires valid start_seconds and end_seconds")
        if float(start) < previous_end:
            raise LocalSkillError("Cues must be ordered and cannot overlap")
        previous_end = float(end)
        lines.extend([str(number), f"{stamp(float(start))} --> {stamp(float(end))}", cue["text"].strip(), ""])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    return {"status": "succeeded", "skill": "script-to-captions", "output": str(output), "cues": len(cues)}


def inspect_audio(path: Path) -> dict[str, Any]:
    data = probe(path)
    stream = next((item for item in data.get("streams", []) if item.get("codec_type") == "audio"), None)
    if not isinstance(stream, dict):
        raise LocalSkillError("Media file has no audio stream")
    return {
        "status": "succeeded", "skill": "audio-inspect", "input": str(path),
        "duration_seconds": float(data["format"]["duration"]),
        "codec": stream.get("codec_name"), "channels": stream.get("channels"),
        "sample_rate": stream.get("sample_rate"),
    }


def validate_video(path: Path) -> dict[str, Any]:
    data = probe(path)
    video = next((item for item in data.get("streams", []) if item.get("codec_type") == "video"), None)
    if not isinstance(video, dict) or path.suffix.lower() != ".mp4":
        raise LocalSkillError("Input must be an MP4 with a video stream")
    return {
        "status": "succeeded", "skill": "video-validate", "input": str(path),
        "duration_seconds": float(data["format"]["duration"]), "codec": video.get("codec_name"),
        "width": video.get("width"), "height": video.get("height"),
        "has_audio": any(item.get("codec_type") == "audio" for item in data.get("streams", [])),
    }


def linkedin_render_plan(request_path: Path, output: Path) -> dict[str, Any]:
    request = load_object(request_path)
    scenes = request.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise LocalSkillError("scenes must be a nonempty array")
    for scene in scenes:
        if (
            not isinstance(scene, dict)
            or not isinstance(scene.get("video"), str)
            or not isinstance(scene.get("duration_seconds"), (int, float))
            or scene["duration_seconds"] <= 0
        ):
            raise LocalSkillError("Every scene requires video and duration_seconds")
    plan = {
        "format": {"width": 1080, "height": 1920, "fps": 30},
        "safe_area": {"top": 180, "bottom": 260, "left": 72, "right": 72},
        "scenes": scenes,
        "captions": request.get("captions"),
        "voiceover": request.get("voiceover"),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    return {"status": "succeeded", "skill": "linkedin-render-plan", "output": str(output), "scenes": len(scenes)}
