"""Give the composed project the effects of its profile, which makes it the draft of the timeline."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.project import bring_project
from atom_media.project import read_json
from atom_media.tools import duration_of
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.effects import MediaEffectsError
from atom_media.effects import apply_to_bundle


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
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
    return {"outputs": {"timeline-draft": "project"}, "verdicts": {"timeline-matches-plan": verdict(same and voice <= total + 0.6, f"{len(shown)} scenes, {total:.1f} s of picture for {voice:.1f} s of narration")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
