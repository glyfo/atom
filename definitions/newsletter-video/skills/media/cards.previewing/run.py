"""One frame of every card, drawn on this machine before anything is spoken or rendered on the node."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media import cards
from atom_media.errors import MediaError
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    checked = json.loads(input_path(request, "scene-cards").read_text(encoding="utf-8"))
    out = workspace / "cards-preview"
    try:
        frames = cards.preview(checked, out, workspace / "work")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    return {"outputs": {"cards-preview": "cards-preview"}, "verdicts": {"every-scene-has-a-frame": verdict(frames == len(checked["scenes"]), f"{frames} frames")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
