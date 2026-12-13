"""Check the written deliverables against the facts of the content brief and render them as files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.project import Scratch
from atom_media.project import put_brief
from atom_media.project import read_json
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.deliverables import ContentAdaptError
from atom_media.deliverables import create_deliverables


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    brief, treatment = read_json(input_path(request, "content-brief")), read_json(input_path(request, "approved-treatment"))
    draft = read_json(input_path(request, "content-deliverables-draft"))
    wanted = input_path(request, "deliverable-request")
    items = draft.get("deliverables")
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise AtomSkillError("the draft needs a list of deliverables")
    by_id = {str(item.get("id")): item for item in items}
    project = Scratch(workspace)
    put_brief(project, brief)
    asked = [str(item["id"]) for item in read_json(wanted).get("items", []) if isinstance(item, dict) and "id" in item]  # type: ignore[union-attr]
    queue = iter(asked)

    def generate(_prompt: str) -> str:
        """Hand back the draft of the deliverable that is being checked. A draft that fails is not corrected here: the Stage that wrote it is run again."""
        identifier = next(queue, None)
        if identifier is None:
            raise ContentAdaptError("a draft was asked for more than once")
        if identifier not in by_id:
            raise ContentAdaptError(f"the draft has no deliverable '{identifier}'")
        return json.dumps({"deliverables": [by_id[identifier]]})

    brief_path, treatment_path = project.write_json("content-brief.json", {key: value for key, value in brief.items() if key != "source_text"}), project.write_json("directorial-treatment.json", treatment)
    output = workspace / "deliverables"
    try:
        result = create_deliverables(request_path=wanted, source_path=project.path("source.md"), brief_path=brief_path, treatment_path=treatment_path, output_dir=output, generate=generate)
    except ContentAdaptError as error:
        raise AtomSkillError(str(error)) from error
    extra = sorted(set(by_id) - set(asked))
    return {"outputs": {"content-deliverables": "deliverables"}, "verdicts": {
        "source-grounded": verdict(not extra, f"{result['count']} deliverables checked against the content brief" + (f"; the draft has deliverables nobody asked for: {extra}" if extra else "")),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
