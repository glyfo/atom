"""Gather an approved video, its subtitles and its evidence into one delivery."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.packaging import MediaPackageError
from atom_media.packaging import package_video


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    out = workspace / "package"
    try:
        package_video(input_path(request, "approved-video"), input_path(request, "review-report"), out, human_reviewed=True, subtitles_path=input_path(request, "subtitles"))
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    evidence = out / "evidence"
    evidence.mkdir(exist_ok=True)
    for name in ("validation-report", "audio-report", "motion-report"):
        shutil.copyfile(input_path(request, name), evidence / f"{name}.json")
    names = {path.name for path in out.iterdir()}
    return {"outputs": {"video-package": "package"}, "verdicts": {"package-complete": verdict({"video.mp4", "subtitles.srt", "manifest.json"} <= names, ", ".join(sorted(names)))}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
