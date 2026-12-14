"""Draw the overlays of a storyboard over stills of the video."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

from atom_media.shortvideo import draw_overlay
from atom_media.shortvideo import read_storyboard
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import canvas_of


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    canvas = canvas_of(request)
    track = input_path(request, "approved-base-track")
    scenes = read_storyboard(input_path(request, "short-storyboard"), canvas, duration_of(track / "audio.wav"))
    preview = workspace / "preview"
    preview.mkdir()
    shutil.copyfile(input_path(request, "short-storyboard"), preview / "storyboard.json")
    for index, scene in enumerate(scenes, 1):
        middle = (float(scene["start"]) + float(scene["end"])) / 2
        frame = preview / f"scene-{index:02d}.png"
        ffmpeg("-ss", f"{middle:.3f}", "-i", str(track / "picture.mp4"), "-frames:v", "1", str(frame))
        from PIL import Image

        picture = Image.open(frame).convert("RGBA")
        for overlay in scene.get("overlays", []):
            picture = Image.alpha_composite(picture, draw_overlay(canvas, str(overlay["text"]).strip(), str(overlay.get("position", "bottom"))))
        picture.convert("RGB").save(frame)
    stills = sorted(preview.glob("scene-*.png"))
    return {"outputs": {"storyboard-preview": "preview"}, "verdicts": {"every-scene-has-a-still": verdict(len(stills) == len(scenes) and all(path.stat().st_size > 0 for path in stills), f"{len(stills)} stills for {len(scenes)} scenes")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
