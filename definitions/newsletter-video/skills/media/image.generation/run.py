"""Generate or prepare the images that the scenes need."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Mapping

from atom_media import image_review, images
from atom_skill.instructions import sections_of
from atom_media.animation import Animator, animate_assets
from atom_media.images import Generator
from atom_media.project import Scratch
from atom_media.project import put_profile
from atom_media.project import read_json
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import serve
from atom_skill import verdict
from atom_media.assets import SceneAssetError
from atom_media.assets import build_scene_assets


def handle(request: Mapping[str, object], workspace: Path, generate: Generator | None = None, animator: Animator | None = None) -> dict[str, object]:
    image_review.use_prompts(sections_of(__file__, "image.review"))  # what a picture must be is written in the instructions of the Factory, not in the code of Atom
    storyboard, plan = read_json(input_path(request, "approved-storyboard")), read_json(input_path(request, "scene-plan"))
    profile = read_json(input_path(request, "resolved-media-profile"))
    project = Scratch(workspace)
    mirror = workspace / "trace-events.json"  # what the Skill measures is where the host looks for it, even if the Skill is stopped before it ends
    if not mirror.exists():
        mirror.symlink_to(project.path("trace-events.json"))
    project.write_json("storyboard.json", storyboard)
    project.write_json("scene-plan.json", plan)
    put_profile(project, profile)
    # The plan, not the storyboard, says which scenes need a picture.
    planned = {str(item.get("scene_id")): item for item in plan["scenes"] if isinstance(item, dict)}  # type: ignore[union-attr]
    wanted = [scene for scene in storyboard["scenes"] if isinstance(scene, dict) and scene.get("visual_mode") == "generated_image" and not scene.get("image_path")]  # type: ignore[union-attr]
    plan_path = project.path("asset-plan.json")
    # What a person asked to be corrected after watching the video, and what this Line had delivered then.
    asked = read_json(Path(os.environ["ATOM_CORRECTION"])) if os.environ.get("ATOM_CORRECTION") else {}
    redo = {str(item["target"]): str(item.get("show", "")) for item in asked.get("findings", []) if item.get("defect") == "picture"}  # type: ignore[union-attr]
    delivered = (asked.get("delivered") or {}).get("approved-asset-set")  # type: ignore[union-attr]
    unknown = sorted(set(redo) - {str(item.get("id")) for item in storyboard["scenes"]} - set(storyboard.get("bookend_assets") or {}))  # type: ignore[union-attr,arg-type]
    if unknown:
        raise AtomSkillError(f"There is no scene {', '.join(unknown)} with a picture to make again")
    if wanted:
        try:
            build_scene_assets(
                project.root, generate_missing=True, scene_ids=None, force=False, generate=generate or images.server_generator(),
                style_prompt_rules=(profile.get("imagery") or {}).get("prompt_rules", []),  # type: ignore[union-attr]
                previous=Path(delivered) if delivered else None, redo=redo,
                style_id="cinematic-premium-v2" if (profile.get("quality") or {}).get("id") == "premium" else None, policy=profile.get("imagery") if isinstance(profile.get("imagery"), dict) else None, quality=profile.get("quality_policy") if isinstance(profile.get("quality_policy"), dict) else None,  # type: ignore[union-attr]
            )
        except SceneAssetError as error:
            raise AtomSkillError(str(error)) from error
    elif not plan_path.is_file():
        project.write_json("asset-plan.json", {"schema": "atom.scene-assets/v1", "blueprint": "video-blueprint.json", "assets": [], "review_status": "needs_review",
                                               "scene_plan_sha256": hashlib.sha256(project.path("scene-plan.json").read_bytes()).hexdigest()})
    # The opening and the closing picture move (a camera move drawn by the render); a failed animation leaves the still and says why.
    asset_plan = read_json(plan_path)
    if asset_plan.get("assets"):
        trace_path = project.path("trace-events.json")
        events = read_json(trace_path) if trace_path.is_file() else []
        animate_assets(project.root, asset_plan, events, lambda: (project.write_json("asset-plan.json", asset_plan), project.write_json("trace-events.json", events)), animator)
    assets = asset_plan["assets"]
    out = workspace / "asset-set"
    out.mkdir()
    for name in ("asset-plan.json", "storyboard.json", "asset-review.html", "trace-events.json"):
        if project.path(name).is_file():
            shutil.copyfile(project.path(name), out / name)
    if project.path("assets").is_dir():
        shutil.copytree(project.path("assets"), out / "assets")
    present = [item for item in assets if isinstance(item, dict) and (out / str(item.get("path", ""))).is_file()]  # type: ignore[union-attr]
    story = json.loads((out / "storyboard.json").read_text(encoding="utf-8"))
    needed = [str(scene["id"]) for scene in story["scenes"] if scene.get("visual_mode") == "generated_image" and scene.get("asset_required") is not False]
    have = {str(item.get("scene_id")) for item in present}
    defective = {str(item.get("scene_id")): [found["defect"] for found in item.get("defects", [])] for item in present if item.get("defects")}  # type: ignore[union-attr]
    unchecked = [str(item.get("scene_id")) for item in present if (item.get("quality_checks") or {}).get("ocr") == "unavailable"]  # type: ignore[union-attr]
    spent = sum(float(item.get("cost_usd") or 0.0) for item in present)  # type: ignore[union-attr]
    looked = [try_ for item in present for try_ in item.get("attempts", [])]  # type: ignore[union-attr]
    tokens = {"input": sum(int((try_.get("vision_tokens") or {}).get("input", 0)) for try_ in looked), "output": sum(int((try_.get("vision_tokens") or {}).get("output", 0)) for try_ in looked)}
    reviewed = [try_ for try_ in looked if try_.get("vision_cost_usd")]
    return {"outputs": {"asset-set": "asset-set"}, **({"cost": {"amount": round(spent, 6), "currency": "USD"}, "tokens": tokens} if reviewed else {}), "verdicts": {
        "images-are-clean": verdict(not defective, "no picture draws words and none repeats another" + (f" (text not checked in {', '.join(unchecked)}: no OCR)" if unchecked else "") if not defective
                                    else "after every attempt: " + "; ".join(f"{scene}: {', '.join(found)}" for scene, found in defective.items())),
        "asset-completeness": verdict(set(needed) <= have and len(planned) > 0, f"{len(have)} images for {len(needed)} scenes that need one"),
        "provenance-recorded": verdict(all(isinstance(item.get("provenance"), dict) and item["provenance"].get("kind") for item in present), f"{len(present)} assets with a recorded source"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(handle))
