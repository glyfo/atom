"""Trim, fade and level a track of music to the planned length of a production."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.audio import to_wav
from atom_media.audio import measure_levels
from atom_media.tools import duration_of
from atom_media.tools import ffmpeg
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import limits
from atom_skill.media import planned_seconds


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    seconds, bound = planned_seconds(request), limits(request)
    music = workspace / "music.wav"
    to_wav(input_path(request, "music-audio"), music, f"loudnorm=I={bound['music_target_lufs']}:TP=-3:LRA=11")
    fade = max(0.0, seconds - 0.8)
    ffmpeg("-stream_loop", "-1", "-i", str(music), "-af", f"atrim=duration={seconds:.3f},afade=t=in:st=0:d=0.6,afade=t=out:st={fade:.3f}:d=0.8", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(workspace / "soundtrack.wav"))
    length, levels = duration_of(workspace / "soundtrack.wav"), measure_levels(workspace / "soundtrack.wav")
    lufs = levels.get("integrated_lufs")
    quiet = lufs is not None and float(lufs) <= -20.0  # type: ignore[arg-type]
    return {"outputs": {"soundtrack": "soundtrack.wav"}, "verdicts": {
        "length-matches-plan": verdict(abs(length - seconds) <= bound["plan_tolerance_seconds"], f"{length:.2f} s for a plan of {seconds:.2f} s"),
        "level-within-limits": verdict(quiet, f"music at {lufs} LUFS, under the narration at -16"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
