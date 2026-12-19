"""Review a finished video against the composition that was approved for it and the quality policy, and bind the review to the video."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.frames import blank_runs
from atom_media.review import scene_review


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Judge the video against the composition that was approved for it. The composition is only read."""
    timeline = input_path(request, "approved-timeline")
    review = workspace / "review"
    report = scene_review(timeline, output_dir=review, video_path=input_path(request, "captioned-video"))
    stored = json.loads((review / "report.json").read_text(encoding="utf-8")) if (review / "report.json").is_file() else {}
    passed = stored.get("result") == "passed"
    empty = blank_runs(input_path(request, "captioned-video"))  # a frame with nothing in it, at any cut: no policy lists it and a viewer sees it
    return {"outputs": {"review-report": "review"}, "verdicts": {
        "no-empty-frames": verdict(not empty, "no frame of the video is empty" if not empty else "empty frames at " + ", ".join(f"{item['start']:.2f} s" for item in empty[:6])),
        "quality-policy-evaluated": verdict("final_video_sha256" in stored, f"report of {len(stored)} fields"),
        "source-backed-visuals": verdict(passed, f"result {stored.get('result')}"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
