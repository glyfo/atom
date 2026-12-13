"""The Skills of the Line video-composition: the timeline with its effects, the motion of every scene and the check of the whole."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping

from factory_adapters.media.atom_skill import AtomSkillError, input_path, produced_path
from factory_adapters.media.project import bring_project, read_json
from factory_adapters.media.scenes import render_project
from factory_adapters.media.short_video import _verdict, duration_of, has_audio
from media_effects import MediaEffectsError, apply_to_bundle
from media_motion import MotionDesignError, apply_skill
from media_quality import premium_quality_report

Handler = Callable[[Mapping[str, object], Path], dict[str, object]]
MOTION_SKILLS = ("motion.scene", "motion.composition", "motion.typography", "motion.camera", "motion.transition", "motion.graphics", "motion.effects", "motion.synchronization", "motion.choreography")


def timeline_composition(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Give the composed project the effects of the profile, which makes it the draft of the timeline."""
    project = bring_project(input_path(request, "approved-scene-components"), workspace / "project")
    profile = read_json(input_path(request, "resolved-media-profile"))
    try:
        apply_to_bundle(project, recipe=str((profile.get("composition_rules") or {}).get("effects_recipe")))  # type: ignore[union-attr]
    except MediaEffectsError as error:
        raise AtomSkillError(str(error)) from error
    plan, timeline = read_json(project / "scene-plan.json"), read_json(project / "scene.json")
    planned = {str(item["scene_id"]): float(item["duration_seconds"]) for item in plan["scenes"]}  # type: ignore[union-attr]
    shown = {str(item["id"]): float(item["duration_seconds"]) for item in timeline["scenes"]}  # type: ignore[union-attr]
    same = planned.keys() == shown.keys() and all(abs(planned[key] - shown[key]) <= 0.05 for key in planned)
    voice = duration_of(input_path(request, "voice-audio"))
    total = sum(shown.values())
    return {"outputs": {"timeline-draft": "project"}, "verdicts": {"timeline-matches-plan": _verdict(same and voice <= total + 0.6, f"{len(shown)} scenes, {total:.1f} s of picture for {voice:.1f} s of narration")}}


def motion_skill(name: str) -> Handler:
    """One motion technique, applied to the working project that the Skills before it left in the workspace of the Stage."""
    def run(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
        produced = request.get("produced") or {}
        if name == MOTION_SKILLS[0]:
            project = bring_project(input_path(request, "timeline-draft"), workspace / "project")
            (project / "motion-plan.json").unlink(missing_ok=True)
        else:
            project = produced_path(request, "timeline")
        try:
            apply_skill(project, name)
        except MotionDesignError as error:
            raise AtomSkillError(f"{name}: {error}") from error
        return {"outputs": {"timeline": str(project.relative_to(workspace))}, "verdicts": {}}
    return run


def composition_evaluation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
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
    render_project(project, preview, "draft")
    plays = duration_of(preview) > 0 and abs(duration_of(preview) - sum(float(scene["duration_seconds"]) for scene in timeline["scenes"])) <= 1.0  # type: ignore[index,union-attr]
    return {"outputs": {"motion-plan": str((project / "motion-plan.json").relative_to(workspace)), "timeline": str(project.relative_to(workspace)), "sequence-preview": preview.name}, "verdicts": {
        "quality-policy-passes": _verdict(report.get("result") in ("passed", "not_applicable"), "passed" if not failed else "failed: " + ", ".join(failed)),
        "motion-plan-valid": _verdict(valid, f"{len(tracks)} scene tracks, {len(plan.get('components', {}))} techniques"),  # type: ignore[arg-type]
        "motion-synchronized": _verdict(synchronized, "every scene track has its synchronization"),
        "preview-plays": _verdict(plays, f"{duration_of(preview):.1f} s"),
    }}
