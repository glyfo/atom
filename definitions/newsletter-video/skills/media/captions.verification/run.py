"""Check subtitles against the audio and the script."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import produced_path
from atom_skill import verdict
from atom_media.checks import LocalSkillError
from atom_media.checks import verify_captions


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Check that every subtitle is timed inside the video."""
    try:
        result = verify_captions(produced_path(request, "subtitles"), input_path(request, "video"))
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    return {"outputs": {}, "verdicts": {"captions-timed": verdict(result.get("result") == "passed", f"{result.get('cues')} cues in {result.get('video_duration_seconds')} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
