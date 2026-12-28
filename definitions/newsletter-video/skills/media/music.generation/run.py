"""Generate an original ambient bed as long as the target duration of the format, and check it."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_capabilities.atom_server import AtomClientError, remote_music_generate
from atom_media.music import TARGET_LUFS
from atom_skill import AtomSkillError, local, serve, verdict
from atom_skill.media import target_seconds

TAIL_SECONDS = 0.5  # the mix trims the bed to the video; a little extra avoids looping if the video runs a hair long
LUFS_WINDOW = 2.0
MAX_TRUE_PEAK = -3.0
SILENT_BELOW = -50.0


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    seconds = target_seconds(request) + TAIL_SECONDS
    try:
        generated = remote_music_generate(seconds, workspace / "soundtrack.wav")
    except AtomClientError as error:
        raise AtomSkillError(str(error)) from error
    metadata = generated.get("metadata", {})
    length = float(metadata.get("seconds", 0))
    lufs, peak = metadata.get("integrated_lufs"), metadata.get("true_peak_dbtp")
    measured = lufs is not None and peak is not None
    return {"outputs": {"soundtrack": "soundtrack.wav"}, "execution": generated.get("execution", {}), "verdicts": {
        "length-matches-target": verdict(abs(length - seconds) <= 0.1, f"{length:.2f} s for a target of {seconds:.2f} s (target plus a {TAIL_SECONDS:g} s tail)"),
        "level-within-window": verdict(measured and abs(float(lufs) - TARGET_LUFS) <= LUFS_WINDOW, f"{lufs} LUFS, window {TARGET_LUFS:g} ±{LUFS_WINDOW:g}"),  # type: ignore[arg-type]
        "true-peak-below-limit": verdict(measured and float(peak) <= MAX_TRUE_PEAK, f"true peak {peak} dBTP, limit {MAX_TRUE_PEAK:g}"),  # type: ignore[arg-type]
        "not-silent": verdict(measured and float(lufs) > SILENT_BELOW, f"{lufs} LUFS"),  # type: ignore[arg-type]
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
