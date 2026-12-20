"""The text that a Skill reads from the instructions of another Skill of its set.

A reviewer that a Skill calls (the judge of a picture, the critic of a video) is told what to look for in words, and those words are the instructions of an instructional Skill of the
Factory (`SKILL.md`, sections `# name`): the same place where the Factory keeps what an agent is told. The code of the Skill only fills in what changes (the scene, the paths)."""
from __future__ import annotations

import re
from pathlib import Path


def sections_of(skill_file: str | Path, skill_id: str) -> dict[str, str]:
    """The sections of the `SKILL.md` of the sibling Skill `skill_id`, found from the file of the Skill that reads them; empty when there is none (the code keeps its default)."""
    target = Path(skill_file).resolve().parent.parent / skill_id / "SKILL.md"
    try:
        text = re.sub(r"<!--.*?-->", "", target.read_text(encoding="utf-8"), flags=re.S)
    except OSError:
        return {}
    return {match.group(1): match.group(2).strip("\n") for match in re.finditer(r"^## (\S+)\n(.*?)(?=^## \S+\n|\Z)", text, flags=re.S | re.M)}
