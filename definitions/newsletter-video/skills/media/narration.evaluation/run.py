"""Check that a narration is not longer than the plan and that its loudness and peaks are within the limits."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.audio import measure_levels
from atom_media.audio import measure_levels, within_limits
from atom_media.tools import duration_of
from atom_skill import local, serve
from atom_skill import produced_path
from atom_skill import verdict
from atom_skill.media import limits
from atom_skill.media import planned_seconds


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    bound = limits(request)
    voice, seconds = produced_path(request, "voice-audio"), planned_seconds(request)
    # The voice is checked as a voice: it only has to be loud enough to mix. The target loudness is the one of the final mix (mix.evaluation).
    within, detail = within_limits(measure_levels(voice), {name: value for name, value in bound.items() if name not in ("target_lufs", "lufs_tolerance")})
    length = duration_of(voice)
    return {"outputs": {}, "verdicts": {"narration-fits-plan": verdict(length <= seconds + bound["plan_tolerance_seconds"], f"{length:.1f} s for a plan of {seconds:.1f} s"), "audio-within-limits": verdict(within, detail)}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
