"""The Skills of the Line scene-assembly: the composed project of a video, its scene components and a still of every scene."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from typing import Mapping

from factory_adapters.media.atom_skill import AtomSkillError, input_path
from factory_adapters.media.project import Scratch, bring_project, put_profile, read_json
from factory_adapters.media.short_video import _ffmpeg, _verdict
from media_effects import MediaEffectsError, apply_to_bundle
from media_render import RenderError, render
from newsletter_factory_stages import build_scene_components
from scene_assets import SceneAssetError, mark_scene_assets_reviewed


def _compose(project: Scratch, duration: int, pattern: str) -> None:
    from atom_client import AtomClientError, compose_newsletter_project

    arguments = argparse.Namespace(
        output_dir=project.root, pattern=pattern, style=project.path("render-style.json"), newsletter=None, storyboard=project.path("storyboard.json"), source=project.path("source.md"),
        duration=duration, source_url=None, scene_plan=project.path("scene-plan.json"), audience="", tone="", model=None, name=None, factory_stage=None,
    )
    try:
        compose_newsletter_project(arguments, None)
    except AtomClientError as error:
        raise AtomSkillError(str(error)) from error


def _duration(profile: Mapping[str, object]) -> int:
    seconds = (profile.get("format") or {}).get("target_duration_seconds")  # type: ignore[union-attr]
    if not isinstance(seconds, int):
        raise AtomSkillError("the profile has no target duration")
    return seconds


def scene_composition(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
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
    _compose(project, _duration(profile), str((profile.get("composition_rules") or {}).get("pattern") or "hook-story-cta"))  # type: ignore[union-attr]
    try:
        build_scene_components(project.root)
    except ValueError as error:
        raise AtomSkillError(str(error)) from error
    built = read_json(project.path("scene-components/manifest.json"))["components"]
    limits = profile.get("screen_text") or {}
    longest = [str(scene.get("on_screen_text", "")) for scene in plan["scenes"] if isinstance(scene, dict)]  # type: ignore[union-attr]
    fits = all(len(text) <= int(limits.get("max_characters", 56)) and len(text.split()) <= int(limits.get("max_words", 9)) for text in longest)  # type: ignore[union-attr]
    return {"outputs": {"scene-components": "project"}, "verdicts": {
        "every-scene-built": _verdict(len(built) == len(plan["scenes"]), f"{len(built)} components for {len(plan['scenes'])} planned scenes"),  # type: ignore[arg-type,index]
        "text-fits": _verdict(fits, f"{len(longest)} headlines against the screen text limits"),
    }}


def needs_gpu(project: Path) -> bool:
    """Whether the plan has a scene that only a GPU can draw (a WebGL graphic), which this machine's renderer cannot."""
    plan = project / "scene-plan.json"
    if not plan.is_file():
        return False
    return any(isinstance(item, dict) and (item.get("render_requirements") or {}).get("webgl") is True for item in read_json(plan).get("scenes", []))  # type: ignore[union-attr]


def render_project(project: Path, output: Path, quality: str = "high") -> None:
    """Render the project here, or on the GPU of the Atom Server when a scene needs WebGL. A preview asks for `draft` quality; the server takes `draft`, `standard` or `high`."""
    # The renderer builds `hyperframes-project/` from the project. One that an earlier render left in the Artifact holds links to the same files,
    # and the build refuses to copy a file onto itself. It is a product of the render, so it goes.
    shutil.rmtree(project / "hyperframes-project", ignore_errors=True)
    if needs_gpu(project):
        from atom_client import AtomClientError, remote_hyperframes_render
        from media_hyperframes import HyperFramesRenderError, build_hyperframes_project

        try:
            remote_hyperframes_render(build_hyperframes_project(project), output, "remote.gpu", fps=30, quality=quality)
        except (AtomClientError, HyperFramesRenderError) as error:
            raise AtomSkillError(f"a scene needs the GPU of an Atom Server to be drawn, and the render failed: {error}") from error
        return
    try:
        render(project, output, "linkedin")
    except RenderError as error:
        raise AtomSkillError(str(error)) from error


def stills_of(project: Path, video: Path, folder: Path) -> list[dict[str, object]]:
    """One still at the middle of every scene of the timeline."""
    folder.mkdir(parents=True, exist_ok=True)
    elapsed, records = 0.0, []
    for index, scene in enumerate(read_json(project / "scene.json")["scenes"], 1):  # type: ignore[union-attr]
        middle = elapsed + float(scene["duration_seconds"]) / 2
        target = folder / f"scene-{index:02d}-{scene['id']}.png"
        _ffmpeg("-ss", f"{middle:.3f}", "-i", str(video), "-frames:v", "1", str(target))
        records.append({"scene_id": scene["id"], "path": target.name, "seconds": round(middle, 3)})
        elapsed += float(scene["duration_seconds"])
    return records


def video_composition(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Render the composed project once, locally, and keep a still of every scene for a person to look at."""
    project = bring_project(Path(request["produced"]["scene-components"]), workspace / "bundle")  # type: ignore[index]
    video = workspace / "preview.mp4"
    # The renderer refuses a composition without its effects, so the preview is made with the effects that the timeline will get.
    recipe = (read_json(input_path(request, "resolved-media-profile")).get("composition_rules") or {}).get("effects_recipe")  # type: ignore[union-attr]
    try:
        apply_to_bundle(project, recipe=str(recipe))
    except MediaEffectsError as error:
        raise AtomSkillError(str(error)) from error
    render_project(project, video, "draft")
    folder = workspace / "previews"
    records = stills_of(project, video, folder)
    (folder / "manifest.json").write_text(json.dumps({"schema": "atom.scene-previews/v1", "provider": "local.cpu", "scenes": records}, indent=2), encoding="utf-8")
    stills = list(folder.glob("scene-*.png"))
    planned = len(read_json(project / "scene.json")["scenes"])  # type: ignore[arg-type]
    return {"outputs": {"scene-previews": "previews"}, "verdicts": {"every-scene-built": _verdict(len(stills) == planned and all(path.stat().st_size > 0 for path in stills), f"{len(stills)} stills for {planned} scenes")}}
