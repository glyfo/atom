"""How much of the Atom Server a production used, and what it asked of Claude, from what the production left on disk.

The seconds of the node are those that the Skills measured while the node worked (a picture, a render); upload and download are not counted in them."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def usage(production: Path) -> dict[str, Any]:
    node: dict[str, dict[str, float]] = {}  # stage -> what -> seconds
    calls: dict[str, dict[str, float]] = {}
    for events_file in sorted(production.glob("records/*/events/*/*.json")):
        stage = events_file.parent.name
        for event in json.loads(events_file.read_text(encoding="utf-8")):
            attributes = event.get("attributes", {})
            if event["name"] == "image.attempt":
                row = node.setdefault(stage, {})
                if attributes.get("made_ahead"):  # drawn in the background before the Stage: the node worked, the Stage only took the picture
                    row["pictures made ahead"] = row.get("pictures made ahead", 0.0) + float(attributes.get("node_seconds_ahead") or 0.0)
                else:  # the node's own seconds when it said them; the wall time of the request also holds the wait in its queue
                    row["pictures"] = row.get("pictures", 0.0) + float(attributes.get("node_seconds") or float(attributes.get("elapsed_ms", 0)) / 1000)
            elif event["name"] == "render.provider" and attributes.get("provider") == "remote.gpu":
                row = node.setdefault(stage, {})
                what = f"render ({attributes.get('purpose', 'master')})"
                row[what] = row.get(what, 0.0) + float(attributes.get("render_elapsed_ms", 0)) / 1000
            elif event["name"] == "claude.call":
                row = calls.setdefault(str(attributes.get("purpose")), {"calls": 0, "usd": 0.0, "seconds": 0.0})
                row["calls"] += 1
                row["usd"] += float(attributes.get("cost_usd") or 0.0)
                row["seconds"] += float(attributes.get("seconds") or 0.0)
    work = 0.0
    starts: list[datetime] = []
    ends: list[datetime] = []
    for attempt_file in production.glob("records/*/records/attempt/*/*.json"):
        attempt = json.loads(attempt_file.read_text(encoding="utf-8"))
        if (attempt.get("executors") or [{}])[0].get("executor") == "human" or not attempt.get("started_at") or not attempt.get("ended_at"):
            continue
        work += (_time(attempt["ended_at"]) - _time(attempt["started_at"])).total_seconds()
        starts.append(_time(attempt["started_at"]))
        ends.append(_time(attempt["ended_at"]))
    agents = []
    for response in sorted((production / "agents").glob("*.response.json")):
        try:
            record = json.loads(response.read_text(encoding="utf-8"))
            envelope = json.loads(record["stdout"])
        except (ValueError, KeyError):
            continue
        usage_ = envelope.get("usage") or {}
        agents.append({"call": response.name.replace(".response.json", "").split("--", 1)[-1], "turns": envelope.get("num_turns"), "model_seconds": round((envelope.get("duration_ms") or 0) / 1000, 1),
                       "wall_seconds": (record.get("timing") or {}).get("wall_seconds"), "usd": round(float(envelope.get("total_cost_usd") or 0.0), 4),
                       "tokens": {name: int(usage_.get(key) or 0) for name, key in (("new_input", "input_tokens"), ("cache_created", "cache_creation_input_tokens"), ("cache_read", "cache_read_input_tokens"), ("output", "output_tokens"))}})
    node_seconds = sum(sum(row.values()) for row in node.values())
    return {"production": production.name, "work_seconds": round(work), "node_seconds": round(node_seconds), "node_share": round(node_seconds / work, 3) if work else None, "node": node, "claude_calls": calls, "agents": agents}


def render(report: dict[str, Any]) -> str:
    lines = [f"{report['production']}: {report['work_seconds']} s of work, {report['node_seconds']} s of them with the Atom Server working"
             + (f" ({100 * report['node_share']:.0f} %)" if report["node_share"] is not None else ""), ""]
    lines.append("Atom Server, by stage:")
    for stage, row in sorted(report["node"].items()):
        lines.append(f"  {stage}: " + ", ".join(f"{what} {seconds:.0f} s" for what, seconds in row.items()))
    if not report["node"]:
        lines.append("  (nothing)")
    lines += ["", "Claude, calls made by Skills:"]
    for purpose, row in sorted(report["claude_calls"].items()):
        lines.append(f"  {purpose}: {int(row['calls'])} calls, USD {row['usd']:.3f}, {row['seconds']:.0f} s")
    lines += ["", "Claude, agents:"]
    for item in report["agents"]:
        tokens = item["tokens"]
        outside = f", {item['wall_seconds'] - item['model_seconds']:.0f} s outside the model" if item.get("wall_seconds") is not None else ""
        lines.append(f"  {item['call']}: {item['turns']} turns, {item['model_seconds']} s{outside}, USD {item['usd']}, tokens new {tokens['new_input']:,} / cache created {tokens['cache_created']:,} / cache re-read {tokens['cache_read']:,} / out {tokens['output']:,}")
    return "\n".join(lines)
