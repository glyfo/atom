"""Check that every claim and number of a draft quotes the newsletter word for word, and drop the numbers that are not complete measurements."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Mapping

from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


MOST_BYTES = 2 * 1024 * 1024


NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")


def _metric_problem(item: object, source: str) -> str:
    """Why a metric cannot be kept, or an empty string. A metric that is not a complete measurement is dropped and reported, not fatal."""
    if not isinstance(item, dict):
        return "metric is not an object"
    excerpt = item.get("evidence_excerpt")
    if not isinstance(excerpt, str) or not excerpt.strip() or excerpt not in source:
        return "evidence excerpt does not exactly match the newsletter"
    if not isinstance(item.get("value"), (str, int, float)) or not str(item["value"]).strip():
        return "metric value is empty or non-numeric"
    if not isinstance(item.get("label"), str) or not item["label"].strip():
        return "metric label is empty"
    stated = {number.replace(",", ".") for number in NUMBER.findall(excerpt)}
    if not any(number.replace(",", ".") in stated for number in NUMBER.findall(str(item["value"]))):
        return "metric value is not stated in its source excerpt"
    if not isinstance(item.get("id"), str) or not item["id"].strip():
        return "metric id is empty"
    return ""


def _process_problem(item: object, source: str) -> str:
    """Why a process cannot be kept, or an empty string. A process whose steps do not all quote the newsletter is dropped and reported, not fatal."""
    if not isinstance(item, dict):
        return "process is not an object"
    if not isinstance(item.get("name"), str) or not item["name"].strip():
        return "process name is empty"
    steps = item.get("steps")
    if not isinstance(steps, list) or not 2 <= len(steps) <= 5:
        return "a process has 2 to 5 steps"
    for step in steps:
        if not isinstance(step, str) or not step.strip():
            return "a step is empty"
        if step.strip() not in source:
            return f"step '{step.strip()[:60]}' does not exactly match the newsletter"
    return ""


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    newsletter = input_path(request, "newsletter")
    source = newsletter.read_text(encoding="utf-8")
    if not source.strip() or len(source.encode("utf-8")) > MOST_BYTES:
        raise AtomSkillError("the newsletter must contain text and be 2 MB or smaller")
    draft = json_object(input_path(request, "content-brief-draft"))
    claims, metrics, entities = draft.get("claims"), draft.get("metrics"), draft.get("entities")
    if not all(isinstance(value, list) for value in (claims, metrics, entities)):
        raise AtomSkillError("the draft must have the arrays claims, metrics and entities")
    for item in claims:  # type: ignore[union-attr]
        if not isinstance(item, dict) or not isinstance(item.get("evidence_excerpt"), str) or not item["evidence_excerpt"].strip() or item["evidence_excerpt"] not in source:
            raise AtomSkillError("a claim has an excerpt that does not exactly match the newsletter")
        if not isinstance(item.get("text"), (str, int, float)) or not str(item["text"]).strip():
            raise AtomSkillError("a claim has an empty text")
    dropped: list[dict[str, str]] = []
    kept: list[dict[str, object]] = []
    for index, item in enumerate(metrics, 1):  # type: ignore[arg-type]
        problem = _metric_problem(item, source)
        if problem:
            dropped.append({"index": str(index), "reason": problem})
        else:
            kept.append(item)  # type: ignore[arg-type]
    processes: list[dict[str, object]] = []
    dropped_processes: list[dict[str, str]] = []
    for index, item in enumerate(draft.get("processes") or [], 1):  # a draft without processes is a draft of a newsletter that names none
        problem = _process_problem(item, source)
        if problem:
            dropped_processes.append({"index": str(index), "reason": problem})
        else:
            processes.append({"name": str(item["name"]).strip(), "steps": [str(step).strip() for step in item["steps"]]})  # type: ignore[index,union-attr]
    identifiers = [str(item.get("id")) for group in (claims, kept) for item in group if isinstance(item, dict)]  # type: ignore[union-attr]
    if any(name in {"", "None"} for name in identifiers) or len(identifiers) != len(set(identifiers)):
        raise AtomSkillError("claim and metric ids must be present and unique")
    topic = str(draft.get("topic", "")).strip()
    if not topic or not claims:
        raise AtomSkillError("a content brief needs a topic and at least one source-backed claim")
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    brief = {
        "schema": "atom.content-brief/v1", "topic": topic, "key_points": [str(item["text"]).strip() for item in claims],  # type: ignore[index,union-attr]
        "claims": claims, "metrics": kept, "entities": entities, "processes": processes, "source_sha256": digest, "sources": [{"path": newsletter.name, "sha256": digest}],
        "source_text": source, "extraction": {"discarded_incomplete_metrics": dropped, "discarded_processes": dropped_processes},
    }
    (workspace / "content-brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"outputs": {"content-brief": "content-brief.json"}, "verdicts": {"brief-is-grounded": verdict(True, f"{len(claims)} claims and {len(kept)} metrics quote the newsletter, {len(dropped)} metrics dropped, {len(processes)} processes kept and {len(dropped_processes)} dropped")}}  # type: ignore[arg-type]


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
