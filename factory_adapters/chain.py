"""The chain of a production, one row for each attempt: who did it, under what limits, what it was given, what it cost and why it failed.

It only reads the records of Core and `calls.jsonl`; a production made before the calls were recorded shows its attempts without those columns.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def _seconds(started: object, ended: object) -> float | None:
    try:
        moment = "%Y-%m-%dT%H:%M:%SZ"
        return (datetime.strptime(str(ended), moment) - datetime.strptime(str(started), moment)).total_seconds()
    except ValueError:
        return None


def chain(folder: Path) -> list[dict[str, Any]]:
    calls: dict[tuple[str, str, int], dict[str, Any]] = {}
    journal = folder / "calls.jsonl"
    for line in journal.read_text(encoding="utf-8").splitlines() if journal.is_file() else []:
        try:
            entry = json.loads(line)
            calls[(entry["run"], entry["stage"], int(entry["attempt"]))] = entry
        except (ValueError, KeyError, TypeError):
            continue
    rows: list[dict[str, Any]] = []
    for path in (folder / "records").glob("*/records/attempt/*/*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        key = (str(record.get("run")), str(record.get("stage")), int(record.get("number", 0)))
        entries = record.get("executors") or []
        call = calls.get(key, {})
        rows.append({
            "started": record.get("started_at"), "run": key[0].split("--", 1)[-1], "stage": key[1], "attempt": key[2], "outcome": record.get("outcome"),
            "executor": entries[0].get("executor") if entries else None, "seconds": call.get("seconds") or _seconds(record.get("started_at"), record.get("ended_at")),
            **{name: call.get(name) for name in ("model", "effort", "context", "turns", "cost_usd", "input_tokens", "output_tokens", "given", "told_about_the_last_attempt")},
            "reason": next((str(item["reason"]) for item in entries if item.get("reason") and record.get("outcome") in ("failed", "rejected", "not_covered")), None),
        })
    return sorted(rows, key=lambda row: (str(row["started"]), row["run"], row["attempt"]))


def as_text(rows: list[dict[str, Any]]) -> str:
    lines = [f"{'line':<28}{'stage':<18}{'outcome':<10}{'who':<26}{'sec':>6}{'turns':>6}{'USD':>8}{'tokens in/out':>18}"]
    total, seconds = 0.0, 0.0
    for row in rows:
        who = " ".join(str(part) for part in ((row["model"] or "").replace("claude-", ""), row["effort"], row["context"]) if part) or str(row["executor"] or "")
        tokens = f"{row['input_tokens']}/{row['output_tokens']}" if row["input_tokens"] is not None else ""
        total += float(row["cost_usd"] or 0)
        seconds += float(row["seconds"] or 0)
        cost = format(row["cost_usd"], ".3f") if row["cost_usd"] is not None else ""
        lines.append(f"{row['run'][:27]:<28}{row['stage'][:17]:<18}{str(row['outcome'])[:9]:<10}{who[:25]:<26}{round(row['seconds'] or 0):>6}{str(row['turns'] or ''):>6}{cost:>8}{tokens:>18}")
        if row["reason"]:
            lines.append("    ! " + " ".join(row["reason"].split())[:150])
    lines.append(f"{len(rows)} attempts, {round(seconds)} s, USD {total:.3f} in recorded agent calls")
    return "\n".join(lines)
