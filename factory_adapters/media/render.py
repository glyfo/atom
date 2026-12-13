"""The Skills of the Line master-render: the master video, rendered locally from the approved timeline, and the check of its motion."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from factory_adapters.media.atom_skill import AtomSkillError, input_path, produced_path
from factory_adapters.media.project import bring_project, read_json
from factory_adapters.media.scenes import render_project
from factory_adapters.media.short_video import _verdict, has_audio
from local_skills import LocalSkillError, validate_video
from media_motion import MotionDesignError, evaluate_render


def video_rendering(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Render the approved timeline as it is. The master has the picture and no sound: the sound is mixed in the next Stage."""
    project = bring_project(input_path(request, "approved-timeline"), workspace / "project")
    video = workspace / "rendered-video.mp4"
    render_project(project, video)
    canvas = (read_json(input_path(request, "resolved-media-profile")).get("format_rules") or {}).get("canvas") or {}  # type: ignore[union-attr]
    try:
        report = validate_video(video)
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    size = (report.get("width"), report.get("height"))
    return {"outputs": {"rendered-video": video.name}, "verdicts": {
        "media-integrity": _verdict(report.get("full_decode") is True, f"{report.get('frames')} frames decoded"),
        "delivery-format-valid": _verdict(None not in (canvas.get("width"), canvas.get("height")) and size == (canvas["width"], canvas["height"]), f"{size[0]}x{size[1]} against {canvas.get('width')}x{canvas.get('height')}"),  # type: ignore[union-attr]
    }}


def motion_evaluation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Sample frames of the render and compare them with the motion plan."""
    project = bring_project(input_path(request, "approved-timeline"), workspace / "evaluated")
    output = workspace / "motion"
    try:
        evaluate_render(project, produced_path(request, "rendered-video"), output)
    except MotionDesignError as error:
        raise AtomSkillError(str(error)) from error
    report = read_json(output / "motion-evaluation.json")
    return {"outputs": {"motion-report": "motion/motion-evaluation.json"}, "verdicts": {"motion-consistent": _verdict(report.get("result") == "passed", f"result {report.get('result')}")}}
