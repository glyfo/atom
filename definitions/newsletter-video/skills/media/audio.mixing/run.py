"""Mix narration and music into a video."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_media.audio_files import MediaAudioError
from atom_media.audio_files import mix_audio


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        mixed = mix_audio(input_path(request, "rendered-video"), input_path(request, "voice-audio"), workspace / "video.mp4", music=input_path(request, "soundtrack"), duration_policy="fit")
    except MediaAudioError as error:
        raise AtomSkillError(str(error)) from error
    before, after = mixed["audio"]["loudness_before"], mixed["audio"]["measured_levels"]
    normalization = mixed["audio"]["normalization"] or {}
    # What the runtime puts in the trace of the attempt: how loud the mix was, how loud it is now, and what it was brought to.
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "audio.loudness", "attributes": {
        "lufs_before": before.get("integrated_lufs"), "lufs_after": after.get("integrated_lufs"), "true_peak_before_dbtp": before.get("true_peak_dbtp"),
        "true_peak_after_dbtp": after.get("true_peak_dbtp"), "target_lufs": normalization.get("target_lufs"), "normalized": bool(normalization)}}]), encoding="utf-8")
    return {"outputs": {"video": "video.mp4"}, "verdicts": {}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
