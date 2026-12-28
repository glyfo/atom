"""Mix narration and music into a video."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_capabilities.atom_server import AtomClientError, remote_audio_mix


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        mixed = remote_audio_mix(input_path(request, "rendered-video"), input_path(request, "voice-audio"), input_path(request, "soundtrack"), workspace / "video.mp4")
    except AtomClientError as error:
        raise AtomSkillError(str(error)) from error
    audio_report = mixed.get("metadata", {}).get("audio", {})
    before, after = audio_report.get("loudness_before", {}), audio_report.get("measured_levels", {})
    normalization = audio_report.get("normalization") or {}
    # What the runtime puts in the trace of the attempt: how loud the mix was, how loud it is now, and what it was brought to.
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "audio.loudness", "attributes": {
        "lufs_before": before.get("integrated_lufs"), "lufs_after": after.get("integrated_lufs"), "true_peak_before_dbtp": before.get("true_peak_dbtp"),
        "true_peak_after_dbtp": after.get("true_peak_dbtp"), "target_lufs": normalization.get("target_lufs"), "normalized": bool(normalization)}}]), encoding="utf-8")
    return {"outputs": {"video": "video.mp4"}, "execution": mixed.get("execution", {}), "verdicts": {}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
