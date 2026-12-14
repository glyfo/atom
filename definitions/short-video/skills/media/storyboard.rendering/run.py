"""Render an approved storyboard over its base track into a video."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.shortvideo import draw_overlay
from atom_media.shortvideo import read_storyboard
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_media.tools import has_audio
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import canvas_of


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    canvas = canvas_of(request)
    track = input_path(request, "approved-base-track")
    seconds = duration_of(track / "audio.wav")
    scenes = read_storyboard(input_path(request, "approved-short-storyboard") / "storyboard.json", canvas, seconds)
    arguments = ["-i", str(track / "picture.mp4"), "-i", str(track / "audio.wav")]
    steps: list[str] = []
    last, count = "0:v", 0
    for scene in scenes:
        for overlay in scene.get("overlays", []):
            count += 1
            png = workspace / f"overlay-{count}.png"
            draw_overlay(canvas, str(overlay["text"]).strip(), str(overlay.get("position", "bottom"))).save(png)
            arguments += ["-loop", "1", "-t", f"{seconds:.3f}", "-i", str(png)]
            steps.append(f"[{last}][{count + 1}:v]overlay=enable='between(t,{float(scene['start']):.3f},{float(scene['end']):.3f})'[v{count}]")
            last = f"v{count}"
    graph = ";".join(steps)
    command = [*arguments, *(["-filter_complex", graph] if steps else []), "-map", f"[{last}]" if steps else "0:v", "-map", "1:a",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(canvas.fps), "-c:a", "aac", "-t", f"{seconds:.3f}", str(workspace / "short-video.mp4")]
    ffmpeg(*command)
    video = workspace / "short-video.mp4"
    length = duration_of(video)
    return {"outputs": {"short-video": "short-video.mp4"}, "verdicts": {
        "video-has-audio": verdict(has_audio(video), "audio stream present" if has_audio(video) else "no audio stream"),
        "video-matches-storyboard": verdict(abs(length - float(scenes[-1]["end"])) <= 0.3, f"{length:.2f} s of video, storyboard ends at {scenes[-1]['end']}"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
