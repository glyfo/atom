"""Check the scene cards against the rules of the verbs and against the newsletter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media import cards
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    brief = json.loads(input_path(request, "content-brief").read_text(encoding="utf-8"))
    draft = json.loads(input_path(request, "scene-cards-draft").read_text(encoding="utf-8"))
    story = json.loads(input_path(request, "story").read_text(encoding="utf-8"))
    found = cards.problems(draft, str(brief.get("source_text", ""))) or cards.story_problems(draft, story)
    if found:
        raise AtomSkillError("The scene cards do not hold. Write them again and fix each point:\n" + "\n".join(f"- {item}" for item in found))
    (workspace / "scene-cards.json").write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"outputs": {"scene-cards": "scene-cards.json"}, "verdicts": {"cards-hold": verdict(True, f"{len(draft['scenes'])} cards, every figure is in the newsletter or the video is marked as an illustration")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
