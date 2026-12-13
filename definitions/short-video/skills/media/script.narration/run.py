"""Speak the lines of a script and give the voice a plain picture."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.shortvideo import GAP_SECONDS
from atom_media.shortvideo import hex_color
from atom_media.shortvideo import lines_timed
from atom_media.shortvideo import write_manifest
from atom_media.speech import speak
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import canvas_of


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Speak every line of the script locally, join the lines with a short pause and give the track a plain picture."""
    script = json_object(input_path(request, "video-script"))
    canvas = canvas_of(request)
    texts = [str(script["hook"]).strip(), *(str(line).strip() for line in script["lines"])]  # type: ignore[union-attr]
    texts = [text for text in texts if text]
    if not texts:
        raise AtomSkillError("the script has no text to speak")
    language = str(script.get("language", "en"))
    track = workspace / "track"
    track.mkdir()
    parts = workspace / "parts"
    parts.mkdir()
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", str(GAP_SECONDS), "-c:a", "pcm_s16le", str(parts / "gap.wav"))
    lines: list[dict[str, object]] = []
    concat: list[str] = []
    elapsed = 0.0
    for index, text in enumerate(texts):
        spoken = parts / f"line-{index}.wav"
        try:
            speak(text, spoken, language=language)
        except MediaError as error:
            raise AtomSkillError(str(error)) from error
        length = duration_of(spoken)
        lines.append({"text": text, "start": round(elapsed, 3), "end": round(elapsed + length, 3)})
        concat += [f"file '{spoken}'", f"file '{parts / 'gap.wav'}'"]
        elapsed += length + GAP_SECONDS
    total = elapsed - GAP_SECONDS
    listing = parts / "list.txt"
    listing.write_text("\n".join(concat[:-1]) + "\n", encoding="utf-8")
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(track / "audio.wav"))
    ffmpeg("-f", "lavfi", "-i", f"color=c={hex_color(canvas.background)}:s={canvas.width}x{canvas.height}:r={canvas.fps}:d={total:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(track / "picture.mp4"))
    write_manifest(track, "manifest.json", "synthesized", total, lines)
    shutil.rmtree(parts)
    spoken_seconds = duration_of(track / "audio.wav")
    return {"outputs": {"base-track": "track"}, "verdicts": {
        "track-has-voice": verdict(spoken_seconds >= sum(float(line["end"]) - float(line["start"]) for line in lines) - 0.1, f"{spoken_seconds:.1f} s of speech in {len(lines)} lines"),
        "track-timed": verdict(lines_timed(lines, spoken_seconds), f"{len(lines)} lines in {spoken_seconds:.1f} s"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
