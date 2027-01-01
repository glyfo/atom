"""What the Skills of the Media Factories read from a request: the profile, the plan, the limits, and the motion techniques."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.audio import LIMITS
from atom_media.errors import MediaError
from atom_media.project import bring_project
from atom_media.shortvideo import Format
from atom_media.tools import json_object
from atom_skill import AtomSkillError, Handler, input_path, produced_path
from atom_media.motion import MOTION_SKILLS
from media_motion import MotionDesignError, apply_skill


PROFILE_ARTIFACTS = ("resolved-media-profile", "short-media-profile")


def profile_path(request):  # type: ignore[no-untyped-def]
    """The media profile of the production, under the name that its Factory gives it."""
    kinds = {item["type"] for item in request["inputs"]}
    for name in PROFILE_ARTIFACTS:
        if name in kinds:
            return input_path(request, name)
    return input_path(request, PROFILE_ARTIFACTS[0])


def limits(request: Mapping[str, object]) -> dict[str, float]:
    try:
        profile = json_object(profile_path(request))
    except AtomSkillError:
        return dict(LIMITS)
    audio = (profile.get("format_rules") or {}).get("audio") or {}  # type: ignore[union-attr]
    return {name: float(audio.get(name, default)) for name, default in LIMITS.items()}


def planned_seconds(request: Mapping[str, object]) -> float:
    plan = json_object(input_path(request, "scene-plan"))
    try:
        return float(plan["duration_seconds"])  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError) as error:
        raise AtomSkillError(f"the scene plan has no duration: {error}") from error


def target_seconds(request: Mapping[str, object]) -> float:
    format_ = json_object(profile_path(request)).get("format")
    seconds = format_.get("target_duration_seconds") if isinstance(format_, dict) else None
    if not isinstance(seconds, (int, float)):
        raise AtomSkillError("the profile has no target duration")
    return float(seconds)


def canvas_of(request: Mapping[str, object]) -> Format:
    """The canvas, the frame rate, the colors and the text limit that the profile of the request gives."""
    return Format(json_object(profile_path(request)))


def motion_technique(name: str) -> Handler:
    """One motion technique, applied to the working project that the Skills before it left in the workspace of the Stage."""
    def run(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
        if name == MOTION_SKILLS[0]:
            project = bring_project(input_path(request, "timeline-draft"), workspace / "project")
            (project / "motion-plan.json").unlink(missing_ok=True)
        else:
            project = produced_path(request, "timeline")
        try:
            apply_skill(project, name)
        except MotionDesignError as error:
            raise MediaError(f"{name}: {error}") from error
        return {"outputs": {"timeline": str(project.relative_to(workspace))}, "verdicts": {}}
    return run
