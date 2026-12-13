"""The Skill of the Line asset-production: the still images that the storyboard asks for, and the record of where each one came from.

Generating an image needs the image service of an Atom Server. A storyboard that asks for no generated image needs no server and
gets an asset set with no images.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
from typing import Callable, Mapping

from factory_adapters.media.atom_skill import AtomSkillError, input_path
from factory_adapters.media.project import Scratch, put_profile, read_json
from factory_adapters.media.short_video import _verdict
from scene_assets import SceneAssetError, build_scene_assets

Generator = Callable[[str, Path, int, int, int], dict]


IMAGE_DEADLINE_SECONDS = 240.0
IMAGE_ATTEMPTS = 3


def with_deadline(call: Callable[[], dict], seconds: float, attempts: int, what: str) -> dict:
    """Run a call that talks to the server and give up on it after `seconds` in all, and not after `seconds` of silence.

    A socket timeout only measures the silence between two reads, so a response that stalls half way never expires. Each attempt
    runs in a thread that is left behind when it is abandoned: the process of the Skill ends soon after.
    """
    import threading

    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        outcome: dict[str, object] = {}

        def work() -> None:
            try:
                outcome["value"] = call()
            except Exception as error:  # noqa: BLE001 - the thread reports it to the caller
                outcome["error"] = error

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(seconds)
        if "value" in outcome:
            return outcome["value"]  # type: ignore[return-value]
        last = outcome.get("error") or TimeoutError(f"no answer in {seconds:.0f} s")  # type: ignore[assignment]
    raise AtomSkillError(f"{what} failed after {attempts} attempts: {last}")


def server_generator() -> Generator:
    from atom_client import AtomClientError, client_for, generate_image

    try:
        client = client_for(None)
    except AtomClientError as error:
        raise AtomSkillError(f"the storyboard asks for generated images and no Atom Server is configured: {error}") from error

    def generate(prompt: str, path: Path, width: int, height: int, steps: int) -> dict:
        return with_deadline(lambda: generate_image(client, prompt, path, width, height, steps), IMAGE_DEADLINE_SECONDS, IMAGE_ATTEMPTS, "the Atom Server image")

    return generate


def produce_assets(request: Mapping[str, object], workspace: Path, generate: Generator | None = None) -> dict[str, object]:
    storyboard, plan = read_json(input_path(request, "approved-storyboard")), read_json(input_path(request, "scene-plan"))
    profile = read_json(input_path(request, "resolved-media-profile"))
    project = Scratch(workspace)
    project.write_json("storyboard.json", storyboard)
    project.write_json("scene-plan.json", plan)
    put_profile(project, profile)
    # The plan, not the storyboard, says which scenes need a picture.
    planned = {str(item.get("scene_id")): item for item in plan["scenes"] if isinstance(item, dict)}  # type: ignore[union-attr]
    wanted = [scene for scene in storyboard["scenes"] if isinstance(scene, dict) and scene.get("visual_mode") == "generated_image" and not scene.get("image_path")]  # type: ignore[union-attr]
    plan_path = project.path("asset-plan.json")
    if wanted:
        try:
            build_scene_assets(
                project.root, generate_missing=True, scene_ids=None, force=False, generate=generate or server_generator(),
                style_prompt_rules=(profile.get("imagery") or {}).get("prompt_rules", []),  # type: ignore[union-attr]
                style_id="cinematic-premium-v2" if (profile.get("quality") or {}).get("id") == "premium" else None,  # type: ignore[union-attr]
            )
        except SceneAssetError as error:
            raise AtomSkillError(str(error)) from error
    elif not plan_path.is_file():
        project.write_json("asset-plan.json", {"schema": "atom.scene-assets/v1", "blueprint": "video-blueprint.json", "assets": [], "review_status": "needs_review",
                                               "scene_plan_sha256": hashlib.sha256(project.path("scene-plan.json").read_bytes()).hexdigest()})
    assets = read_json(plan_path)["assets"]
    out = workspace / "asset-set"
    out.mkdir()
    for name in ("asset-plan.json", "storyboard.json", "asset-review.html"):
        if project.path(name).is_file():
            shutil.copyfile(project.path(name), out / name)
    if project.path("assets").is_dir():
        shutil.copytree(project.path("assets"), out / "assets")
    present = [item for item in assets if isinstance(item, dict) and (out / str(item.get("path", ""))).is_file()]  # type: ignore[union-attr]
    story = json.loads((out / "storyboard.json").read_text(encoding="utf-8"))
    needed = [str(scene["id"]) for scene in story["scenes"] if scene.get("visual_mode") == "generated_image" and scene.get("asset_required") is not False]
    have = {str(item.get("scene_id")) for item in present}
    return {"outputs": {"asset-set": "asset-set"}, "verdicts": {
        "asset-completeness": _verdict(set(needed) <= have and len(planned) > 0, f"{len(have)} images for {len(needed)} scenes that need one"),
        "provenance-recorded": _verdict(all(isinstance(item.get("provenance"), dict) and item["provenance"].get("kind") for item in present), f"{len(present)} assets with a recorded source"),
    }}
