"""Split a blueprint into scenes with their timing, sources and shots."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.compose import compose_project
from atom_media.project import Scratch
from atom_media.project import put_brief
from atom_media.project import put_profile
from atom_media.project import read_json
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.newsletter_stages import build_scene_plan
from atom_media.storyboard import StoryboardError
from atom_media.storyboard import validate_storyboard
from atom_media.voice_timing import NarrationTooLong, retime


def _style_id(profile: Mapping[str, object]) -> str:
    """The name of the storyboard rules that the quality and composition profiles select."""
    if (profile.get("quality") or {}).get("id") == "premium":  # type: ignore[union-attr]
        return "cinematic-premium-v2"
    return "data-newsroom" if (profile.get("composition") or {}).get("id") == "data-story" else "cinematic-editorial"  # type: ignore[union-attr]


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Check the scenes of the blueprint against the newsletter, compose the timeline of the project and plan every scene."""
    brief, profile = read_json(input_path(request, "content-brief")), read_json(input_path(request, "resolved-media-profile"))
    blueprint, treatment = read_json(input_path(request, "video-blueprint")), read_json(input_path(request, "approved-treatment"))
    project = Scratch(workspace)
    put_brief(project, brief)
    put_profile(project, profile)
    project.write_json("directorial-treatment.json", treatment)
    project.write_json("video-blueprint.json", blueprint)
    narrative = blueprint.get("narrative") if isinstance(blueprint.get("narrative"), dict) else {}
    if narrative:
        project.write_json("narrative.json", narrative)
    duration = int((profile.get("format") or {}).get("target_duration_seconds") or 0)  # type: ignore[union-attr]
    if not duration:
        raise AtomSkillError("the profile has no target duration")
    scenes = blueprint.get("scenes")
    if not isinstance(scenes, list):
        raise AtomSkillError("the blueprint has no scenes")
    raw = {
        "title": blueprint.get("title") or treatment.get("thesis"), "hook": narrative.get("opening") or treatment.get("opening_promise"),
        "closing_cta": narrative.get("closing") or treatment.get("conclusion"), "scenes": scenes,
        "narration": " ".join(str(scene.get("narration", "")).strip() for scene in scenes if isinstance(scene, dict)),
    }
    if isinstance(blueprint.get("bookend_assets"), dict):
        raw["bookend_assets"] = blueprint["bookend_assets"]  # the director's own pictures for the hook and the closing, if it wrote them
    try:
        storyboard = validate_storyboard(raw, str(brief["source_text"]), duration, None, _style_id(profile), (profile.get("screen_text") or None))  # type: ignore[arg-type]
    except StoryboardError as error:
        raise AtomSkillError(f"the scenes of the blueprint do not hold against the newsletter: {error}") from error
    project.write_json("storyboard.json", storyboard)
    pattern = str((profile.get("composition_rules") or {}).get("pattern") or "hook-story-cta")  # type: ignore[union-attr]
    try:
        compose_project(project, duration=duration, pattern=pattern, with_plan=False)
        # Composing derives a treatment, a narrative and a blueprint from the storyboard. The director's own are the ones that count.
        project.write_json("directorial-treatment.json", treatment)
        project.write_json("video-blueprint.json", blueprint)
        if narrative:
            project.write_json("narrative.json", narrative)
        # The scenes change when the voice changes idea: their time comes from the narration spoken (the estimate by words when the voice is not there).
        timeline = read_json(project.path("scene.json"))
        pace = int((profile.get("voice") or {}).get("pace_wpm", 145)) if isinstance(profile.get("voice"), dict) else 145
        try:
            timing = retime(timeline, narrative, workspace, target=duration, pace=pace)
        except NarrationTooLong as error:
            raise AtomSkillError(str(error)) from error
        if timing["source"] == "voice":
            project.write_json("scene.json", timeline)
        build_scene_plan(project.root, target_duration_seconds=duration)
    except ValueError as error:
        raise AtomSkillError(str(error)) from error
    # Later Lines have no content brief, so the storyboard carries the text of the newsletter that its quotes come from.
    project.write_json("storyboard.json", {**read_json(project.path("storyboard.json")), "source_text": brief["source_text"]})
    plan = read_json(project.path("scene-plan.json"))
    plan["timing"] = timing
    project.write_json("scene-plan.json", plan)
    planned = [str(scene["scene_id"]) for scene in plan["scenes"]]  # type: ignore[index,union-attr]
    wanted = [str(scene["id"]) for scene in scenes if isinstance(scene, dict) and "id" in scene]
    total = sum(float(scene["duration_seconds"]) for scene in plan["scenes"])  # type: ignore[index,union-attr]
    return {"outputs": {"scene-plan": "project/scene-plan.json", "storyboard": "project/storyboard.json"}, "verdicts": {
        "scenes-cover-blueprint": verdict(set(wanted) <= set(planned), f"{len(wanted)} scenes of the blueprint in {len(planned)} planned scenes"),
        "scene-timing-valid": verdict(abs(total - float(plan["duration_seconds"])) <= 0.5, f"{total:.1f} s of scenes for {plan['duration_seconds']} s, timed by {timing['source']}" + (f" ({timing['reason']})" if timing.get("reason") else "")),  # type: ignore[arg-type]
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
