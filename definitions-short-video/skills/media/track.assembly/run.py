"""Cut a recording to the spans that were chosen and make its picture and its audio."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.shortvideo import cut_spans
from atom_media.shortvideo import lines_timed
from atom_media.shortvideo import write_manifest
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_media.tools import json_object
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import canvas_of


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    recording = input_path(request, "source-recording")
    canvas = canvas_of(request)
    spans = cut_spans(json_object(input_path(request, "cut-plan")), duration_of(recording))
    transcript = json_object(input_path(request, "transcript"))
    track = workspace / "track"
    track.mkdir()
    video, sound = [], []
    for index, (start, end) in enumerate(spans):
        video.append(f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS,scale={canvas.width}:{canvas.height}:force_original_aspect_ratio=increase,crop={canvas.width}:{canvas.height},fps={canvas.fps}[v{index}]")
        sound.append(f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{index}]")
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(spans)))
    graph = ";".join([*video, *sound, f"{joined}concat=n={len(spans)}:v=1:a=1[v][a]"])
    ffmpeg("-i", str(recording), "-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(track / "picture.mp4"),
            "-map", "[a]", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(track / "audio.wav"))
    lines: list[dict[str, object]] = []
    offset = 0.0
    for start, end in spans:
        for segment in transcript["segments"]:  # type: ignore[union-attr]
            middle = (float(segment["start"]) + float(segment["end"])) / 2
            if start <= middle < end:
                lines.append({"text": segment["text"], "start": round(offset + max(float(segment["start"]), start) - start, 3), "end": round(offset + min(float(segment["end"]), end) - start, 3)})
        offset += end - start
    sound_seconds = duration_of(track / "audio.wav")
    write_manifest(track, "manifest.json", "cut", sound_seconds, lines)
    return {"outputs": {"base-track": "track"}, "verdicts": {
        "track-has-audio": verdict(abs(sound_seconds - offset) <= 0.3, f"{sound_seconds:.2f} s of audio for {offset:.2f} s of kept spans"),
        "track-timed": verdict(lines_timed(lines, sound_seconds), f"{len(lines)} lines kept"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
