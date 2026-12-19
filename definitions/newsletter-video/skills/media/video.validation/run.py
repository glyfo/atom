"""Decode a video completely and check its format, audio and duration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.checks import LocalSkillError
from atom_media.checks import validate_video


def _profile(request: Mapping[str, object]) -> dict[str, object]:
    return json.loads(input_path(request, "resolved-media-profile").read_text(encoding="utf-8"))


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        report = validate_video(input_path(request, "captioned-video"))
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    (workspace / "validation-report.json").write_text(json.dumps(report), encoding="utf-8")
    audio = report.get("audio") or {}
    canvas = (_profile(request).get("format_rules") or {}).get("canvas") or {}  # type: ignore[union-attr]
    expected = (canvas.get("width"), canvas.get("height"))
    found = (report.get("width"), report.get("height"))
    return {"outputs": {"validation-report": "validation-report.json"}, "verdicts": {
        "decodes-completely": verdict(report.get("full_decode") is True, f"{report.get('frames')} frames"),
        "has-audio": verdict(bool(report.get("has_audio")) and audio.get("decoded") is True, f"codec {audio.get('codec')}"),
        "format-matches-profile": verdict(None not in expected and found == expected, f"{found[0]}x{found[1]} against {expected[0]}x{expected[1]}"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
