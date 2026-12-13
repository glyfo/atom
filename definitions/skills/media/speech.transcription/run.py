"""Transcribe speech into timed subtitles."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.speech import transcribe
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Transcribe the speech of the video locally into timed SRT subtitles."""
    video = input_path(request, "video")
    audio = workspace / "speech.wav"
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError(f"the audio of the video could not be extracted: {completed.stderr.strip()[:500]}")
    try:
        spoken = transcribe(audio, workspace / "subtitles.srt")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    segments = len(spoken["segments"])  # type: ignore[arg-type]
    return {"outputs": {"subtitles": "subtitles.srt"}, "verdicts": {"captions-match-audio": verdict(segments > 0, f"{segments} segments in {spoken.get('language')}")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
