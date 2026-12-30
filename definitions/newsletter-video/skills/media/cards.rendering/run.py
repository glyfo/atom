"""Draw the approved scene cards into a video: voice and frames from the Atom Server, sound mixed here."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_capabilities.atom_server import AtomClientError, remote_hyperframes_render, remote_music_generate, remote_voice_synthesis
from atom_media import cards
from atom_media.errors import MediaError
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    approved = json.loads((input_path(request, "approved-scene-cards") / "cards.json").read_text(encoding="utf-8"))

    def speak(text: str, path: Path) -> None:
        remote_voice_synthesis(text, "en", 155, max(1.2, len(text.split()) / 2.4), path)

    def draw(project: Path, target: Path) -> Mapping[str, object]:
        return remote_hyperframes_render(project, target, "remote.gpu", fps=30, quality="high", max_render_ms=900000)

    def music(seconds: float, target: Path) -> None:
        remote_music_generate(seconds, target)

    try:
        video, report = cards.render(approved, workspace / "work", speak, draw, music)
    except (AtomClientError, MediaError) as error:
        raise AtomSkillError(str(error)) from error
    video.replace(workspace / "cards-video.mp4")
    (workspace / "cards-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return {"outputs": {"cards-video": "cards-video.mp4", "cards-report": "cards-report.json"}, "verdicts": {
        "nothing-overlaps": verdict(report["overlaps"] == 0, "measured in a browser at the end of every scene"),
        "video-is-complete": verdict((workspace / "cards-video.mp4").stat().st_size > 0, f"{report['scenes']} scenes, {report['seconds']} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
