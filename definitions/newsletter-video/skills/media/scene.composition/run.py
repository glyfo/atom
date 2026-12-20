"""Build the reusable components of each planned scene and a preview of each."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.compose import compose_project
from atom_media.project import Scratch
from atom_media.project import bring_project
from atom_media.project import put_profile
from atom_media.project import read_json
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.newsletter_stages import build_scene_components
from atom_media.assets import SceneAssetError
from atom_media.assets import mark_scene_assets_reviewed


def _duration(profile: Mapping[str, object]) -> int:
    seconds = (profile.get("format") or {}).get("target_duration_seconds")  # type: ignore[union-attr]
    if not isinstance(seconds, int):
        raise AtomSkillError("the profile has no target duration")
    return seconds


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Compose the project of the video from its approved assets, and build the component of every scene."""
    profile, plan = read_json(input_path(request, "resolved-media-profile")), read_json(input_path(request, "scene-plan"))
    assets = input_path(request, "approved-asset-set")
    project = Scratch(workspace)
    bring_project(assets, project.root)
    project.write_json("scene-plan.json", plan)
    project.write_json("video-blueprint.json", read_json(input_path(request, "video-blueprint")))
    put_profile(project, profile)
    story = read_json(project.path("storyboard.json"))
    project.write_text("source.md", str(story["source_text"]))
    # That a person approved the asset set is what the Artifact says. The legacy record of the review is written from it.
    try:
        if read_json(project.path("asset-plan.json")).get("assets"):
            mark_scene_assets_reviewed(project.root)
        else:
            project.write_json("asset-plan.json", {**read_json(project.path("asset-plan.json")), "review_status": "approved_by_operator", "reviewed_at": "approved asset set"})
    except SceneAssetError as error:
        raise AtomSkillError(str(error)) from error
    compose_project(project, duration=_duration(profile), pattern=str((profile.get("composition_rules") or {}).get("pattern") or "hook-story-cta"), with_plan=True)  # type: ignore[union-attr]
    # The plan is the one that says how long each scene lasts (the voice gave it its time); composing the project again starts from the estimate.
    timeline = read_json(project.path("scene.json"))
    planned = {str(scene["scene_id"]): scene for scene in plan["scenes"] if isinstance(scene, dict) and "scene_id" in scene}  # type: ignore[union-attr]
    for scene in timeline.get("scenes", []):
        match = planned.get(str(scene.get("id")))
        if match is not None:
            scene["duration_seconds"] = match["duration_seconds"]
            if "start_seconds" in scene and "start_seconds" in match:
                scene["start_seconds"] = match["start_seconds"]
    project.write_json("scene.json", timeline)
    try:
        build_scene_components(project.root)
    except ValueError as error:
        raise AtomSkillError(str(error)) from error
    built = read_json(project.path("scene-components/manifest.json"))["components"]
    limits = profile.get("screen_text") or {}
    longest = [str(scene.get("on_screen_text", "")) for scene in plan["scenes"] if isinstance(scene, dict)]  # type: ignore[union-attr]
    fits = all(len(text) <= int(limits.get("max_characters", 56)) and len(text.split()) <= int(limits.get("max_words", 9)) for text in longest)  # type: ignore[union-attr]
    return {"outputs": {"scene-components": "project"}, "verdicts": {
        "every-scene-built": verdict(len(built) == len(plan["scenes"]), f"{len(built)} components for {len(plan['scenes'])} planned scenes"),  # type: ignore[arg-type,index]
        "text-fits": verdict(fits, f"{len(longest)} headlines against the screen text limits"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
