"""Review a finished video against the composition that was approved for it and the quality policy, and bind the review to the video."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_skill import input_path
from atom_skill import serve
from atom_skill import verdict
import os

from atom_media import video_critique
from atom_skill.instructions import sections_of
from atom_media.frames import blank_runs
from atom_media.tools import duration_of
from atom_media.review import scene_review


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Judge the video against the composition that was approved for it. The composition is only read."""
    timeline = input_path(request, "approved-timeline")
    review = workspace / "review"
    report = scene_review(timeline, output_dir=review, video_path=input_path(request, "captioned-video"))
    stored = json.loads((review / "report.json").read_text(encoding="utf-8")) if (review / "report.json").is_file() else {}
    passed = stored.get("result") == "passed"
    critique_note = "not requested (ATOM_VIDEO_CRITIQUE is not on)"
    critique_made = True
    spent, tokens = 0.0, None
    if os.environ.get("ATOM_VIDEO_CRITIQUE", "off").lower() == "on":  # a reviewer that looks at the frames; its findings are advisory until several rounds show how often it is wrong
        video = input_path(request, "captioned-video")
        video_critique.use_prompts(sections_of(__file__, "video.critique"))
        result = video_critique.critique(video, duration_of(video))
        (review).mkdir(parents=True, exist_ok=True)
        video_critique.write(result, review)
        spent, tokens = float(result.get("cost_usd") or 0.0), result.get("tokens")
        (workspace / "trace-events.json").write_text(json.dumps([video_critique.event(result), {"name": "video.critique", "attributes": {
            "findings": len(result.get("findings", [])), "blockers": sum(1 for item in result.get("findings", []) if item["severity"] == "blocker"), **{f"score_{name}": value for name, value in (result.get("scores") or {}).items()}}}]), encoding="utf-8")
        critique_made = "unavailable" not in result
        critique_note = (f"{len(result['findings'])} findings ({sum(1 for item in result['findings'] if item['severity'] == 'blocker')} blockers), scores {result['scores']}" if critique_made else f"the reviewer did not answer: {result['unavailable']}")
    empty = blank_runs(input_path(request, "captioned-video"))  # a frame with nothing in it, at any cut: no policy lists it and a viewer sees it
    return {"outputs": {"review-report": "review"}, "cost": {"amount": round(spent, 6), "currency": "USD"}, **({"tokens": {"input": int(tokens.get("input", 0)), "output": int(tokens.get("output", 0))}} if tokens else {}), "verdicts": {
        "no-empty-frames": verdict(not empty, "no frame of the video is empty" if not empty else "empty frames at " + ", ".join(f"{item['start']:.2f} s" for item in empty[:6])),
        "visual-critique-recorded": verdict(critique_made, critique_note),
        "quality-policy-evaluated": verdict("final_video_sha256" in stored, f"report of {len(stored)} fields"),
        "source-backed-visuals": verdict(passed, f"result {stored.get('result')}"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(handle))
