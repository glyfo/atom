"""Local Mac renderer for Atom's image-to-motion Skill."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

WIDTH, HEIGHT, FPS = 1920, 1080, 30
PRESETS = {"cinematic": (1.0, 1.12), "gentle": (1.0, 1.05), "static": (1.0, 1.0)}


class MotionImageError(Exception):
    pass


def _program(name: str) -> str:
    value = shutil.which(name)
    if not value:
        raise MotionImageError(f"{name} is required on the Mac")
    return value


def _rate(value: str) -> float:
    numerator, denominator = value.split("/", 1)
    return float(numerator) / float(denominator)


def render(image: Path, output: Path, preset: str, duration: float) -> dict[str, Any]:
    """Animate one still image and return verified media metadata."""
    if not image.is_file():
        raise MotionImageError(f"Image does not exist: {image}")
    if preset not in PRESETS:
        raise MotionImageError("Motion preset must be cinematic, gentle, or static")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not math.isfinite(duration) or not 0.1 <= duration <= 300:
        raise MotionImageError("Motion duration must be from 0.1 through 300 seconds")
    if output.suffix.lower() != ".mp4":
        raise MotionImageError("Motion output must use the .mp4 extension")
    ffmpeg, ffprobe = _program("ffmpeg"), _program("ffprobe")
    frames = round(float(duration) * FPS)
    start, end = PRESETS[preset]
    zoom = f"{start:.8f}" if frames < 2 else f"{start:.8f}+{end - start:.8f}*(0.5-0.5*cos(PI*on/{frames - 1}))"
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=f".{output.stem}.", suffix=".mp4", dir=output.parent)
    os.close(descriptor)
    temporary = Path(name)
    temporary.unlink()
    filters = (f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},"
               f"loop=loop={frames - 1}:size=1:start=0,zoompan=z='{zoom}':d=1:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p")
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(image), "-vf", filters,
               "-frames:v", str(frames), "-r", str(FPS), "-an", "-c:v", "libx264", "-preset", "ultrafast",
               "-crf", "18", "-movflags", "+faststart", str(temporary)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        temporary.unlink(missing_ok=True)
        raise MotionImageError(f"FFmpeg failed: {result.stderr.strip() or 'unknown error'}")
    probe = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,width,height,avg_frame_rate", "-show_entries", "format=duration,format_name",
                            "-of", "json", str(temporary)], capture_output=True, text=True, check=False)
    try:
        metadata = json.loads(probe.stdout)
        stream, container = metadata["streams"][0], metadata["format"]
        valid = (probe.returncode == 0 and stream["codec_name"] == "h264" and stream["width"] == WIDTH and
                 stream["height"] == HEIGHT and abs(_rate(stream["avg_frame_rate"]) - FPS) < .01 and
                 str(container["format_name"]).startswith("mov,mp4"))
    except (KeyError, IndexError, ValueError, ZeroDivisionError, json.JSONDecodeError) as error:
        valid = False
    if not valid:
        temporary.unlink(missing_ok=True)
        raise MotionImageError("FFprobe did not validate the MP4 output")
    os.replace(temporary, output)
    return {"path": str(output), "codec": "h264", "format": "mp4", "width": WIDTH, "height": HEIGHT,
            "fps": FPS, "frames": frames, "duration_seconds": float(container["duration"]), "preset": preset}
