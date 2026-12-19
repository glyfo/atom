"""Build the OpenTelemetry trace of a Run from its records, as OTLP/JSON, following the Core observability mapping.

The trace is a view over the records and decides nothing. Identifiers are derived from the record names, so building the
trace twice gives the same trace, and a span can be found again from the Run, the Stage and the attempt number.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .ports import ArtifactStore
from .records import AttemptRecord, RecordStore

SCHEMA = "aif.trace/1"


def trace_id(run_id: str) -> str:
    return hashlib.sha256(f"trace:{run_id}".encode()).hexdigest()[:32]


def span_id(run_id: str, *parts: object) -> str:
    return hashlib.sha256(":".join(["span", run_id, *map(str, parts)]).encode()).hexdigest()[:16]


def _nano(timestamp: str | None) -> str:
    if not timestamp:
        return "0"
    parsed = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return str(int(parsed.timestamp()) * 1_000_000_000)


def _attribute(key: str, value: object) -> dict[str, object]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _attributes(values: dict[str, object]) -> list[dict[str, object]]:
    return [_attribute(key, value) for key, value in values.items() if value is not None]


def _event(name: str, at: str, **attributes: object) -> dict[str, object]:
    return {"name": name, "timeUnixNano": _nano(at), "attributes": _attributes(attributes)}


def _status(outcome: str) -> dict[str, str]:
    return {"code": "STATUS_CODE_OK" if outcome in ("done", "accepted") else "STATUS_CODE_ERROR" if outcome in ("failed", "rejected") else "STATUS_CODE_UNSET"}


def _skill_events(artifacts: ArtifactStore, ref: object, at: str, seen: set[str] | None = None) -> list[dict[str, object]]:
    """Events that a Skill left in its output, in a `trace-events.json` of [{name, attributes}]: what it measured while it worked (each try of a picture, for example).

    Later Stages inherit the folder with its file, so the same events come back in every Artifact that carries them: each file (by content) counts once."""
    try:
        location = Path(artifacts.resolve(ref))  # type: ignore[arg-type]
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
    return [_event(str(item["name"]), at, **{f"skill.{key}": value for key, value in dict(item.get("attributes", {})).items()}) for item in found if isinstance(item, dict) and "name" in item]


def _attempt_span(run_id: str, stage_span: str, record: AttemptRecord, artifacts: ArtifactStore, producers: dict[str, str], extra: dict[str, object] | None = None, seen: set[str] | None = None, own_events: list[dict[str, object]] | None = None) -> dict[str, object]:
    events: list[dict[str, object]] = []
    for entry in record["executors"]:
        events.append(_event("executor.entry", record["started_at"], **{
            "aif.executor": entry["executor"], "aif.executor.result": entry["result"],
            "aif.executor.confidence": entry.get("confidence"), "aif.executor.role": entry.get("role"),
            "aif.executor.reason": entry.get("reason"),
        }))
    ended = record.get("ended_at", record["started_at"])
    for criterion in record.get("criteria", []):
        events.append(_event("acceptance.verdict", ended, **{
            "aif.criterion.id": criterion["id"], "aif.criterion.passed": criterion["passed"], "aif.criterion.source": criterion.get("source"),
        }))
    for instance_id in record["outputs"]:
        ref = artifacts.get(run_id, instance_id)
        events.append(_event("artifact.produced", ended, **{"aif.artifact.id": ref.artifact_id, "aif.artifact.type": ref.type, "aif.artifact.digest": ref.sha256}))
        events.extend(_skill_events(artifacts, ref, ended, seen))
    events.extend(_event(str(item["name"]), ended, **{f"skill.{key}": value for key, value in dict(item.get("attributes", {})).items()}) for item in (own_events or []) if "name" in item)
    links = [
        {"traceId": trace_id(run_id), "spanId": producers.get(item, span_id(run_id, "run")), "attributes": _attributes({"aif.artifact.id": item})}
        for item in record["inputs"]
    ]
    number = record["number"]
    return {
        "traceId": trace_id(run_id), "spanId": span_id(run_id, record["stage"], number), "parentSpanId": stage_span, "name": f"attempt {number}",
        "kind": "SPAN_KIND_INTERNAL", "startTimeUnixNano": _nano(record["started_at"]), "endTimeUnixNano": _nano(ended),
        "attributes": _attributes({
            "aif.attempt": number, "aif.stage.id": record["stage"], "aif.attempt.outcome": record["outcome"],
            "aif.cost.amount": (record.get("cost") or {}).get("amount"), "aif.cost.currency": (record.get("cost") or {}).get("currency"),
            "aif.tokens.input": (record.get("tokens") or {}).get("input"), "aif.tokens.output": (record.get("tokens") or {}).get("output"),
            **(extra or {}),
        }),
        "events": events, "links": links, "status": _status(record["outcome"]),
    }


def build_trace(records: RecordStore, artifacts: ArtifactStore, run_id: str, stage_order: list[str], service_name: str = "factory-core", attempt_attributes: dict[tuple[str, int], dict[str, object]] | None = None, seen_events: set[str] | None = None,
                attempt_events: dict[tuple[str, int], list[dict[str, object]]] | None = None, run_attributes: dict[str, object] | None = None) -> dict[str, object]:
    """Return the OTLP/JSON trace of one Run. `stage_order` is the order of the Line, so that the view reads like the Line.

    `attempt_attributes` adds what an implementation knows about an Attempt and the records do not hold (for example the agent that ran it), by (Stage, number)."""
    history = records.run_history(run_id)
    run = history[-1]
    root = span_id(run_id, "run")
    spans: list[dict[str, object]] = []
    producers: dict[str, str] = {}
    for stage_id in stage_order:
        for record in records.attempts(run_id, stage_id):
            for instance_id in record["outputs"]:
                if record["outcome"] == "accepted":
                    producers[instance_id] = span_id(run_id, stage_id, record["number"])
    for stage_id in stage_order:
        executions = records.stage_history(run_id, stage_id)
        if not executions:
            continue
        latest = executions[-1]
        stage_span = span_id(run_id, stage_id)
        attempts = records.attempts(run_id, stage_id)
        first = executions[0].get("started_at") or (attempts[0]["started_at"] if attempts else run["started_at"])
        last = latest.get("ended_at") or (attempts[-1].get("ended_at", first) if attempts else first)
        spans.append({
            "traceId": trace_id(run_id), "spanId": stage_span, "parentSpanId": root, "name": f"stage {stage_id}", "kind": "SPAN_KIND_INTERNAL",
            "startTimeUnixNano": _nano(first), "endTimeUnixNano": _nano(last), "status": _status(latest["status"]),
            "attributes": _attributes({"aif.stage.id": stage_id, "aif.stage.version": latest["stage_version"], "aif.stage.status": latest["status"], "aif.stage.attempts": len(attempts)}),
        })
        spans.extend(_attempt_span(run_id, stage_span, record, artifacts, producers, (attempt_attributes or {}).get((stage_id, record["number"])), seen_events,
                                (attempt_events or {}).get((stage_id, record["number"]))) for record in attempts)
    spans.insert(0, {
        "traceId": trace_id(run_id), "spanId": root, "name": f"run {run['line']}", "kind": "SPAN_KIND_INTERNAL",
        "startTimeUnixNano": _nano(run["started_at"]), "endTimeUnixNano": _nano(run.get("ended_at", run["started_at"])), "status": _status(run["status"]),
        "attributes": _attributes({"aif.run.id": run_id, "aif.run.status": run["status"], "aif.run.wait_reason": run.get("wait_reason"), "aif.run.revisions": len(history), **(run_attributes or {}), "aif.definition.digest": run.get("definition_digest")}),
    })
    resource = _attributes({
        "service.name": service_name, "aif.factory.id": run["factory"], "aif.factory.version": run["factory_version"],
        "aif.line.id": run["line"], "aif.line.version": run["line_version"], "aif.run.id": run_id,
    })
    return {"resourceSpans": [{"resource": {"attributes": resource}, "scopeSpans": [{"scope": {"name": SCHEMA}, "spans": spans}]}]}


def minimum_problems(trace: dict[str, object]) -> list[str]:
    """Check a trace against the minimum that the observability reference requires. An empty list means it conforms."""
    problems: list[str] = []
    try:
        resource_spans = trace["resourceSpans"][0]  # type: ignore[index]
        resource = {item["key"] for item in resource_spans["resource"]["attributes"]}
        spans = resource_spans["scopeSpans"][0]["spans"]
    except (KeyError, IndexError, TypeError):
        return ["the trace is not OTLP/JSON with one resource and one scope"]
    for key in ("aif.factory.id", "aif.factory.version", "aif.line.id", "aif.line.version", "aif.run.id"):
        if key not in resource:
            problems.append(f"the resource has no {key}")
    names = [span["name"] for span in spans]
    if sum(name.startswith("run ") for name in names) != 1:
        problems.append("the trace needs exactly one root span named 'run <line>'")
    ids = {span["spanId"] for span in spans}
    if len(ids) != len(spans):
        problems.append("span ids are not unique")
    for span in spans:
        parent = span.get("parentSpanId")
        if parent and parent not in ids:
            problems.append(f"span '{span['name']}' has a parent that is not in the trace")
        for link in span.get("links", []):
            if link["spanId"] not in ids:
                problems.append(f"span '{span['name']}' links to a span that is not in the trace")
        keys = {item["key"] for item in span.get("attributes", [])}
        if span["name"].startswith("stage ") and not {"aif.stage.id", "aif.stage.version"} <= keys:
            problems.append(f"{span['name']} needs aif.stage.id and aif.stage.version")
        if span["name"].startswith("attempt ") and "aif.attempt" not in keys:
            problems.append(f"{span['name']} needs aif.attempt")
        if span["name"].startswith("attempt ") and not any(event["name"] == "executor.entry" for event in span.get("events", [])):
            problems.append(f"{span['name']} needs at least one executor.entry event")
    return problems
