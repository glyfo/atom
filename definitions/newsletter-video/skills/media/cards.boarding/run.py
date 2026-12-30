"""The board of a video: the cards, one frame of each and what the reviewer found."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Mapping

from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    out = workspace / "cards-board"
    shutil.copytree(input_path(request, "cards-preview"), out, copy_function=shutil.copyfile)
    shutil.copyfile(input_path(request, "cards-critique"), out / "critique.json")
    complete = all((out / name).is_file() for name in ("cards.json", "sheet.png", "critique.json"))
    return {"outputs": {"cards-board": "cards-board"}, "verdicts": {"board-is-complete": verdict(complete, "cards, frames and findings")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
