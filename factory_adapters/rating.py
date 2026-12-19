"""What a person thinks of a finished video, in numbers, and a report that puts it next to what the production cost and what went wrong in it.

Nothing measures whether a video is good unless someone says it: the checks tell that a rule was kept, not that the first three seconds hook. Five criteria from 1 to 5, kept with
the production (`ratings/<time>.json`, never replaced), so that a change to the pipeline can be judged by the videos that it makes and not by an opinion."""
from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from factory_core.safety import create_text_exclusive

CRITERIA = {
    "hook": "do the first three seconds make you want to keep watching?",
    "clarity": "is the idea understood without reading the newsletter?",
    "pacing": "does each scene stay as long as it should, no more and no less?",
    "imagery": "do the pictures and graphics say something, beyond being clean?",
    "brand": "does it look like the brand, and would you publish it?",
}


class RatingError(ValueError):
    pass


def rate(production: Path, scores: Mapping[str, int], note: str = "", who: str = "editor") -> Path:
    missing = [name for name in CRITERIA if name not in scores]
    if missing:
        raise RatingError("A rating needs every criterion: missing " + ", ".join(missing))
    unknown = [name for name in scores if name not in CRITERIA]
    if unknown:
        raise RatingError("Unknown criterion: " + ", ".join(unknown))
    bad = [name for name, value in scores.items() if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5]
    if bad:
        raise RatingError("Each score is a whole number from 1 to 5: " + ", ".join(bad))
    moment = datetime.now(timezone.utc)
    path = production / "ratings" / f"{moment.strftime('%Y%m%dT%H%M%S')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"who": who, "at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "scores": dict(scores), "average": round(sum(scores.values()) / len(scores), 2), "note": note}
    try:
        create_text_exclusive(path, json.dumps(body, indent=2, sort_keys=True) + "\n")
    except FileExistsError as error:
        raise RatingError("A rating was already made in this second") from error
    return path


def ratings(production: Path) -> list[dict[str, Any]]:
    folder = production / "ratings"
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))] if folder.is_dir() else []


def _attributes(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {item["key"]: next(iter(item["value"].values())) for item in items}


def summarize(production: Path) -> dict[str, Any]:
    """One production in a line: what it cost, how long it took, how many times pictures were made again and for what, what a person found, and what it was rated."""
    result: dict[str, Any] = {"production": production.name, "trace": False}
    trace_path = production / "trace.json"
    marks = ratings(production)
    if marks:
        result["rating"] = {"count": len(marks), "average": round(sum(item["average"] for item in marks) / len(marks), 2), "last": marks[-1]["scores"]}
    if not trace_path.is_file():
        return result
    trace = json.loads(trace_path.read_text(encoding="utf-8"))
    spans = [span for resource in trace["resourceSpans"] for span in resource["scopeSpans"][0]["spans"]]
    starts = [int(span["startTimeUnixNano"]) for span in spans if int(span["startTimeUnixNano"])]
    ends = [int(span["endTimeUnixNano"]) for span in spans if int(span["endTimeUnixNano"])]
    cost = tokens = retries = findings = wait = 0.0
    outcomes: dict[str, int] = {}
    defects: dict[str, int] = {}
    revisions = 0
    for span in spans:
        values = _attributes(span.get("attributes", []))
        if span["name"].startswith("attempt"):
            outcomes[values.get("aif.attempt.outcome", "?")] = outcomes.get(values.get("aif.attempt.outcome", "?"), 0) + 1
            cost += float(values.get("aif.cost.amount") or 0)
            tokens += int(values.get("aif.tokens.input") or 0) + int(values.get("aif.tokens.output") or 0)
            findings += int(values.get("aif.human.finding_count") or 0)
            wait += int(values.get("aif.human.wait_seconds") or 0)
        elif "aif.run.revision" in values:
            revisions += 1
        for event in span.get("events", []):
            if event["name"] == "image.attempt":
                event_values = _attributes(event["attributes"])
                if int(event_values.get("skill.attempt", 1)) > 1:
                    retries += 1
                for name in str(event_values.get("skill.defects", "none")).split(", "):
                    if name and name != "none":
                        defects[name] = defects.get(name, 0) + 1
    result.update({
        "trace": True, "minutes": round((max(ends) - min(starts)) / 6e10, 1) if starts and ends else None, "cost_usd": round(cost, 3), "tokens": int(tokens),
        "attempts": outcomes, "pictures_made_again": int(retries), "picture_defects": defects, "revisions": revisions, "human_findings": int(findings), "human_wait_seconds": int(wait),
    })
    return result


def report(root: Path, ids: list[str] | None = None) -> list[dict[str, Any]]:
    folders = [root / name for name in ids] if ids else sorted(path for path in root.iterdir() if path.is_dir()) if root.is_dir() else []
    return [summarize(path) for path in folders if path.is_dir()]
