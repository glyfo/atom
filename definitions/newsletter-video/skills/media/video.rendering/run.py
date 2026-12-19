"""Render a timeline to a master video."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.project import bring_project
from atom_media.project import read_json
from atom_media.render import render_project
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.checks import LocalSkillError
from atom_media.checks import validate_video


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Render the approved timeline as it is. The master has the picture and no sound: the sound is mixed in the next Stage."""
    project = bring_project(input_path(request, "approved-timeline"), workspace / "project")
    video = workspace / "rendered-video.mp4"
    rendered = render_project(project, video)
    # What the runtime puts in the trace of the attempt: who drew the video, how long it took and how much travelled to the node and back.
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "render.provider", "attributes": {key: value if not isinstance(value, dict) else json.dumps(value) for key, value in rendered.items() if value is not None}}]), encoding="utf-8")
    canvas = (read_json(input_path(request, "resolved-media-profile")).get("format_rules") or {}).get("canvas") or {}  # type: ignore[union-attr]
    try:
        report = validate_video(video)
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    size = (report.get("width"), report.get("height"))
    return {"outputs": {"rendered-video": video.name}, "verdicts": {
        "media-integrity": verdict(report.get("full_decode") is True, f"{report.get('frames')} frames decoded"),
        "delivery-format-valid": verdict(None not in (canvas.get("width"), canvas.get("height")) and size == (canvas["width"], canvas["height"]), f"{size[0]}x{size[1]} against {canvas.get('width')}x{canvas.get('height')}"),  # type: ignore[union-attr]
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
