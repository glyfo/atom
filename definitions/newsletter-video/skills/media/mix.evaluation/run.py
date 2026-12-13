"""Measure the loudness, the peaks and the silences of a mixed video and write the audio report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.audio import find_silences, measure_levels, within_limits
from atom_media.tools import duration_of
from atom_skill import local, serve
from atom_skill import produced_path
from atom_skill import verdict
from atom_skill.media import limits


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    bound = limits(request)
    video = produced_path(request, "video")
    total = duration_of(video)
    levels, silences = measure_levels(video), find_silences(video, total, bound["max_silence_seconds"], bound["max_tail_silence_seconds"])
    within, detail = within_limits(levels, bound)
    report = {"status": "succeeded", "skill": "audio-evaluate", "result": "passed" if within and not silences else "failed", "audio": {"measured_levels": levels, "silences": silences, "limits": bound}, "video_duration_seconds": total}
    (workspace / "audio-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return {"outputs": {"audio-report": "audio-report.json"}, "verdicts": {"audio-within-limits": verdict(within, detail), "no-unplanned-silence": verdict(not silences, f"{len(silences)} silences that nobody planned (more than {bound['max_silence_seconds']} s inside, or {bound['max_tail_silence_seconds']} s at the end)")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
