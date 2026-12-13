"""The Skill that turns an approved treatment into the plan of every scene."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from factory_adapters.media.atom_skill import AtomSkillError, input_path
from factory_adapters.media.project import Scratch, put_brief, put_profile, read_json
from factory_adapters.media.short_video import _verdict
from newsletter_factory_stages import build_scene_plan
from newsletter_storyboard import StoryboardError, validate_storyboard


def _style_id(profile: Mapping[str, object]) -> str:
    """The name of the storyboard rules that the quality and composition profiles select."""
    if (profile.get("quality") or {}).get("id") == "premium":  # type: ignore[union-attr]
        return "cinematic-premium-v2"
    return "data-newsroom" if (profile.get("composition") or {}).get("id") == "data-story" else "cinematic-editorial"  # type: ignore[union-attr]


def scene_planning(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Check the scenes of the blueprint against the newsletter, compose the timeline of the project and plan every scene."""
    from atom_client import AtomClientError, compose_newsletter_project
    import argparse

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
    try:
        storyboard = validate_storyboard(raw, str(brief["source_text"]), duration, None, _style_id(profile), (profile.get("screen_text") or None))  # type: ignore[arg-type]
    except StoryboardError as error:
        raise AtomSkillError(f"the scenes of the blueprint do not hold against the newsletter: {error}") from error
    project.write_json("storyboard.json", storyboard)
    pattern = str((profile.get("composition_rules") or {}).get("pattern") or "hook-story-cta")  # type: ignore[union-attr]
    arguments = argparse.Namespace(
        output_dir=project.root, pattern=pattern, style=project.path("render-style.json"), newsletter=None, storyboard=project.path("storyboard.json"), source=project.path("source.md"),
        duration=duration, source_url=None, scene_plan=None, audience="", tone="", model=None, name=None, factory_stage=None,
    )
    try:
        compose_newsletter_project(arguments, None)
        # Composing derives a treatment, a narrative and a blueprint from the storyboard. The director's own are the ones that count.
        project.write_json("directorial-treatment.json", treatment)
        project.write_json("video-blueprint.json", blueprint)
        if narrative:
            project.write_json("narrative.json", narrative)
        build_scene_plan(project.root, target_duration_seconds=duration)
    except (AtomClientError, ValueError) as error:
        raise AtomSkillError(str(error)) from error
    # Later Lines have no content brief, so the storyboard carries the text of the newsletter that its quotes come from.
    project.write_json("storyboard.json", {**read_json(project.path("storyboard.json")), "source_text": brief["source_text"]})
    plan = read_json(project.path("scene-plan.json"))
    planned = [str(scene["scene_id"]) for scene in plan["scenes"]]  # type: ignore[index,union-attr]
    wanted = [str(scene["id"]) for scene in scenes if isinstance(scene, dict) and "id" in scene]
    total = sum(float(scene["duration_seconds"]) for scene in plan["scenes"])  # type: ignore[index,union-attr]
    return {"outputs": {"scene-plan": "project/scene-plan.json", "storyboard": "project/storyboard.json"}, "verdicts": {
        "scenes-cover-blueprint": _verdict(set(wanted) <= set(planned), f"{len(wanted)} scenes of the blueprint in {len(planned)} planned scenes"),
        "scene-timing-valid": _verdict(abs(total - float(plan["duration_seconds"])) <= 0.5, f"{total:.1f} s of scenes for {plan['duration_seconds']} s"),  # type: ignore[arg-type]
    }}
