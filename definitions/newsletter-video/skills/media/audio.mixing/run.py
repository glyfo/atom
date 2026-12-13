"""Mix narration and music into a video."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_media.audio_files import MediaAudioError
from atom_media.audio_files import mix_audio


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        mix_audio(input_path(request, "rendered-video"), input_path(request, "voice-audio"), workspace / "video.mp4", music=input_path(request, "soundtrack"), duration_policy="fit")
    except MediaAudioError as error:
        raise AtomSkillError(str(error)) from error
    return {"outputs": {"video": "video.mp4"}, "verdicts": {}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
