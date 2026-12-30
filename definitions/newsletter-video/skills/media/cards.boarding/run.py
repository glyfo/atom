"""The board of a video: the cards, one frame of each and what the reviewer found."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Mapping

from atom_media import cards
from atom_media import library
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    out = workspace / "cards-board"
    shutil.copytree(input_path(request, "cards-preview"), out, copy_function=shutil.copyfile)
    shutil.copyfile(input_path(request, "cards-critique"), out / "critique.json")
    defects = json.loads((out / "critique.json").read_text(encoding="utf-8")).get("defects") or []
    drawn = json.loads((out / "cards.json").read_text(encoding="utf-8"))
    scored = drawn.get("premium") or library.score(drawn)
    grade = max(0, scored["score"] - 5 * len(defects))
    notes = [f"Grade {grade}/100 = premium use {scored['score']} - 5 x {len(defects)} findings", library.report(drawn), *[f"Missing: {item}" for item in scored["missing"]], *[f"Not in the library: {item}" for item in drawn.get("wanted") or []]]
    cards.annotate(out / "sheet.png", [*notes, *[f"Scene {item.get('scene')}: {item.get('problem')}" for item in defects if isinstance(item, dict)]])
    if len(defects) > 1 or grade < 90:  # the factory makes the design again with these before a person is asked
        reason = " ".join(f"Scene {item.get('scene')}: {item.get('problem')} Fix: {item.get('fix', '')}" for item in defects if isinstance(item, dict))
        reason += f" Keep every block that has no finding, and keep the premium use at {scored['score']} or more: never answer a finding with a plainer block."
        (out / "polish.json").write_text(json.dumps({"grade": grade, "reason": reason}), encoding="utf-8")
    complete = all((out / name).is_file() for name in ("cards.json", "sheet.png", "critique.json"))
    return {"outputs": {"cards-board": "cards-board"}, "verdicts": {"board-is-complete": verdict(complete, "cards, frames and findings")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
