"""Generate a silent track as long as a production."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import limits
from atom_skill.media import planned_seconds


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    seconds = planned_seconds(request)
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(workspace / "soundtrack.wav"))
    length = duration_of(workspace / "soundtrack.wav")
    return {"outputs": {"soundtrack": "soundtrack.wav"}, "verdicts": {"length-matches-plan": verdict(abs(length - seconds) <= limits(request)["plan_tolerance_seconds"], f"{length:.2f} s for a plan of {seconds:.2f} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
