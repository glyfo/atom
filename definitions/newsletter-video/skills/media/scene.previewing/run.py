"""Render the composed project and keep a still of every scene for a person to look at."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Mapping

from atom_media.project import bring_project
from atom_media.project import read_json
from atom_media import render_events
from atom_media.render import render_project
from atom_media.render import stills_of
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.effects import MediaEffectsError
from atom_media.effects import apply_to_bundle


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Render the composed project once, locally, and keep a still of every scene for a person to look at."""
    project = bring_project(Path(request["produced"]["scene-components"]), workspace / "bundle")  # type: ignore[index]
    video = workspace / "preview.mp4"
    # The renderer refuses a composition without its effects, so the preview is made with the effects that the timeline will get.
    recipe = (read_json(input_path(request, "resolved-media-profile")).get("composition_rules") or {}).get("effects_recipe")  # type: ignore[union-attr]
    try:
        apply_to_bundle(project, recipe=str(recipe))
    except MediaEffectsError as error:
        raise AtomSkillError(str(error)) from error
    # The previews are one still of each scene, taken at its middle: the video of the render is not kept. A few frames a second are enough for that, and the render of 30 of them is the time of the whole stage.
    rendered = render_project(project, video, "draft", fps=int(os.environ.get("ATOM_PREVIEW_FPS") or 30))
    render_events.write(workspace, "preview", rendered)
    folder = workspace / "previews"
    records = stills_of(project, video, folder)
    (folder / "manifest.json").write_text(json.dumps({"schema": "atom.scene-previews/v1", "provider": rendered.get("provider", "local.cpu"), "scenes": records}, indent=2), encoding="utf-8")
    stills = list(folder.glob("scene-*.png"))
    planned = len(read_json(project / "scene.json")["scenes"])  # type: ignore[arg-type]
    return {"outputs": {"scene-previews": "previews"}, "verdicts": {"every-scene-built": verdict(len(stills) == planned and all(path.stat().st_size > 0 for path in stills), f"{len(stills)} stills for {planned} scenes")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
