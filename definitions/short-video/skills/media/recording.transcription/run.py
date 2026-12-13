"""Transcribe the speech of a recording into timed segments."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.speech import transcribe
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    recording = input_path(request, "source-recording")
    seconds = duration_of(recording)
    audio = workspace / "speech.wav"
    ffmpeg("-i", str(recording), "-vn", "-ac", "1", "-ar", "16000", str(audio))
    try:
        evidence = transcribe(audio, workspace / "speech.srt")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    segments = [{"start": round(float(item["start"]), 3), "end": round(float(item["end"]), 3), "text": str(item["text"]).strip()} for item in evidence["segments"]]  # type: ignore[union-attr]
    (workspace / "transcript.json").write_text(json.dumps({"language": evidence.get("language"), "duration_seconds": round(seconds, 3), "segments": segments}, ensure_ascii=False, indent=2), encoding="utf-8")
    inside = bool(segments) and all(0 <= item["start"] < item["end"] <= seconds + 0.5 for item in segments)
    return {"outputs": {"transcript": "transcript.json"}, "verdicts": {"transcript-timed": verdict(inside, f"{len(segments)} segments in {seconds:.1f} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
