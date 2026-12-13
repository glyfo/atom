"""Bring a recording of narration to the audio format of a production."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.audio import to_wav
from atom_skill import input_path
from atom_skill import local, serve


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    to_wav(input_path(request, "operator-narration"), workspace / "voice.wav")
    return {"outputs": {"voice-audio": "voice.wav"}, "verdicts": {}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
