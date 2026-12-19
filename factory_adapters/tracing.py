"""The trace of a production, with what the Atom runtime knows and the records of Core do not hold.

Core builds the trace of a Run from its records (`factory_core.trace.build_trace`) and is not changed here: the cost, the agent that ran an attempt, what a person found, the
events that a Skill left and the link between a Run and its revision are added to the spans that Core made."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from factory_core.records import RecordStore
from factory_core.trace import build_trace, span_id


def _nano(timestamp: str | None) -> str:
    if not timestamp:
        return "0"
    return str(int(datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()) * 1_000_000_000)


def _attribute(key: str, value: object) -> dict[str, object]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _event(name: str, at: str, attributes: Mapping[str, object]) -> dict[str, object]:
    return {"name": name, "timeUnixNano": _nano(at), "attributes": [_attribute(key, value) for key, value in attributes.items() if value is not None]}


def skill_events_in(artifacts: Any, ref: object, seen: set[str] | None) -> list[dict[str, Any]]:
    """Events that a Skill left in its output, in a `trace-events.json` of [{name, attributes}]. Later Stages inherit the folder with its file, so each file counts once (by content)."""
    try:
        location = Path(artifacts.resolve(ref))
        path = location / "trace-events.json"
        content = path.read_text(encoding="utf-8") if location.is_dir() and path.is_file() else ""
        found = json.loads(content) if content else []
    except (OSError, ValueError):
        return []
    if seen is not None and content:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if digest in seen:
            return []
        seen.add(digest)
    return [item for item in found if isinstance(item, dict) and "name" in item]


def build_production_trace(
    records: RecordStore, artifacts: Any, run_id: str, stage_order: Sequence[str], *, service_name: str = "atom-factory",
    attempt_attributes: Mapping[tuple[str, int], Mapping[str, object]] | None = None, attempt_events: Mapping[tuple[str, int], Sequence[Mapping[str, Any]]] | None = None,
    run_attributes: Mapping[str, object] | None = None, seen_events: set[str] | None = None,
) -> dict[str, Any]:
    trace = build_trace(records, artifacts, run_id, list(stage_order), service_name)
    spans = {span["spanId"]: span for span in trace["resourceSpans"][0]["scopeSpans"][0]["spans"]}
    if run_attributes and span_id(run_id, "run") in spans:
        spans[span_id(run_id, "run")]["attributes"].extend(_attribute(key, value) for key, value in run_attributes.items() if value is not None)
    for stage_id in stage_order:
        for record in records.attempts(run_id, stage_id):
            span = spans.get(span_id(run_id, stage_id, record["number"]))
            if span is None:
                continue
            number, ended = record["number"], record.get("ended_at", record["started_at"])
            cost, tokens = record.get("cost") or {}, record.get("tokens") or {}
            extra = {"aif.cost.amount": cost.get("amount"), "aif.cost.currency": cost.get("currency"), "aif.tokens.input": tokens.get("input"), "aif.tokens.output": tokens.get("output"),
                     **dict((attempt_attributes or {}).get((stage_id, number), {}))}
            span["attributes"].extend(_attribute(key, value) for key, value in extra.items() if value is not None)
            events = [item for ref_id in record["outputs"] for item in skill_events_in(artifacts, artifacts.get(run_id, ref_id), seen_events)]
            events.extend(dict(item) for item in (attempt_events or {}).get((stage_id, number), []) if "name" in item)
            span.setdefault("events", []).extend(_event(str(item["name"]), ended, {f"skill.{key}": value for key, value in dict(item.get("attributes", {})).items()}) for item in events)
    return trace
