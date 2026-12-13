"""Inspect sampled frames and render evidence of a composed motion timeline."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.project import bring_project
from atom_media.project import read_json
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import produced_path
from atom_skill import verdict
from media_motion import MotionDesignError
from media_motion import evaluate_render


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Sample frames of the render and compare them with the motion plan."""
    project = bring_project(input_path(request, "approved-timeline"), workspace / "evaluated")
    output = workspace / "motion"
    try:
        evaluate_render(project, produced_path(request, "rendered-video"), output)
    except MotionDesignError as error:
        raise AtomSkillError(str(error)) from error
    report = read_json(output / "motion-evaluation.json")
    return {"outputs": {"motion-report": "motion/motion-evaluation.json"}, "verdicts": {"motion-consistent": verdict(report.get("result") == "passed", f"result {report.get('result')}")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
