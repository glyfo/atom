"""Look at the frames of a finished video for what a viewer would call a mistake and no policy lists: an empty screen."""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

SAMPLES_PER_SECOND = 30  # every frame of the video
WIDTH, HEIGHT = 72, 128
FLAT_STANDARD_DEVIATION = 4.0  # the empty first frame of every scene of a real video was at 1.8; the frames of its scenes at 26 or more
MINIMUM_RUN_SECONDS = 0.03  # one frame: at a cut it shows as a flash


def blank_runs(video: Path) -> list[dict[str, float]]:
    """The stretches of the video in which the whole frame is flat, with their start and length in seconds."""
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    process = subprocess.run([ffmpeg, "-v", "error", "-i", str(video), "-an", "-vf", f"fps={SAMPLES_PER_SECOND},scale={WIDTH}:{HEIGHT},format=gray", "-f", "rawvideo", "-"],
                             capture_output=True, check=False, timeout=600)
    size = WIDTH * HEIGHT
    data = process.stdout
    runs: list[dict[str, float]] = []
    start: int | None = None
    count = len(data) // size
    for index in range(count + 1):
        flat = False
        if index < count:
            frame = data[index * size:(index + 1) * size]
            mean = sum(frame) / size
            flat = math.sqrt(sum((value - mean) ** 2 for value in frame) / size) < FLAT_STANDARD_DEVIATION
        if flat and start is None:
            start = index
        elif not flat and start is not None:
            length = (index - start) / SAMPLES_PER_SECOND
            if length >= MINIMUM_RUN_SECONDS:
                runs.append({"start": round(start / SAMPLES_PER_SECOND, 3), "seconds": round(length, 3)})
            start = None
    return runs
