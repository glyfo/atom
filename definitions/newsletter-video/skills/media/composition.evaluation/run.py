"""Judge the composition of a video (quality policy, motion plan, synchronization) and check that its sequence preview plays."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.motion import MOTION_SKILLS
from atom_media.project import read_json
from atom_media import render_events
from atom_media.render import render_project
from atom_media.tools import duration_of
from atom_skill import local, serve
from atom_skill import produced_path
from atom_skill import verdict
from atom_media.quality import premium_quality_report


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    project = produced_path(request, "timeline")
    plan, timeline = read_json(project / "motion-plan.json"), read_json(project / "scene.json")
    report = premium_quality_report(project)
    failed = [check["id"] for check in report.get("checks", []) if not check.get("passed")]
    tracks = plan.get("scene_tracks") or []
    valid = (
        plan.get("schema") == "atom.motion-plan/v1" and set(plan.get("components", {})) == set(MOTION_SKILLS) and len(tracks) == len(timeline["scenes"])  # type: ignore[arg-type,index]
        and plan.get("duration_frames") == sum(int(track["duration_frames"]) for track in tracks)  # type: ignore[union-attr]
    )
    synchronized = bool(tracks) and all(track.get("synchronization") for track in tracks)  # type: ignore[union-attr]
    preview = workspace / "sequence-preview.mp4"
    rendered = render_project(project, preview, "draft")
    render_events.write(workspace, "evaluation", rendered)
    plays = duration_of(preview) > 0 and abs(duration_of(preview) - sum(float(scene["duration_seconds"]) for scene in timeline["scenes"])) <= 1.0  # type: ignore[index,union-attr]
    return {"outputs": {"motion-plan": str((project / "motion-plan.json").relative_to(workspace)), "timeline": str(project.relative_to(workspace)), "sequence-preview": preview.name}, "verdicts": {
        "quality-policy-passes": verdict(report.get("result") in ("passed", "not_applicable"), "passed" if not failed else "failed: " + ", ".join(failed)),
        "motion-plan-valid": verdict(valid, f"{len(tracks)} scene tracks, {len(plan.get('components', {}))} techniques"),  # type: ignore[arg-type]
        "motion-synchronized": verdict(synchronized, "every scene track has its synchronization"),
        "preview-plays": verdict(plays, f"{duration_of(preview):.1f} s"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
