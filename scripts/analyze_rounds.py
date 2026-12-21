#!/usr/bin/env python3
"""A self-contained HTML (inline SVG, no libraries, works offline) that compares rounds (productions) of Atom: time, cost, tokens, images, judges, critic, GPU node.

    python3 scripts/analyze_rounds.py OUT.html PRODUCTION_DIR [PRODUCTION_DIR ...]

It reads only what a production leaves on disk (`records/`, `agents/`, the events of the Skills, the review report), so rounds can be compared long after they ran.
It never writes in a production."""
from __future__ import annotations

import html
import json
import math
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

PALETTE = ["#7aa2ff", "#ff7757", "#4cc38a", "#e5c07b", "#c678dd", "#56b6c2", "#e06c75", "#98c379"]
KIND_COLOURS = {"agent": "#7aa2ff", "skill": "#ff7757", "gate": "#6b7785"}
TOKEN_COLOURS = {"input": "#7aa2ff", "cache_creation": "#e5c07b", "cache_read": "#56b6c2", "output": "#ff7757"}
DEFECT_COLOURS = {"none": "#4cc38a", "off-message": "#e5c07b", "text-in-image": "#e06c75", "stacked-frames": "#c678dd", "flat-block": "#ff7757", "weak-subject": "#d19a66", "near-duplicate": "#56b6c2"}


# ---------------------------------------------------------------- reading

def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _atom(*arguments: str) -> Any:
    process = subprocess.run(["atom", *arguments], capture_output=True, text=True, check=False)
    try:
        return json.loads(process.stdout)
    except ValueError:
        return {}


def _kind_of(attempt: dict[str, Any]) -> tuple[str, str]:
    first = (attempt.get("executors") or [{}])[0]
    return {"logic": "skill", "agent": "agent", "human": "gate"}.get(str(first.get("executor")), "skill"), ", ".join(first.get("skills") or [])


def load(production: Path) -> dict[str, Any]:
    cost = _atom("factory", "cost", production.name)
    spend = {(item["run"], item["stage"], item["attempt"]): item for item in cost.get("stages", [])}
    rows: list[dict[str, Any]] = []
    for attempt_file in sorted(production.glob("records/*/records/attempt/*/*.json")):
        attempt = json.loads(attempt_file.read_text(encoding="utf-8"))
        run, stage = str(attempt["run"]), str(attempt["stage"])
        kind, skills = _kind_of(attempt)
        counted = spend.get((run, stage, attempt["number"]), {})
        start = _time(attempt["started_at"]) if attempt.get("started_at") else None
        end = _time(attempt["ended_at"]) if attempt.get("ended_at") else None
        rows.append({"line": run.split("--", 1)[-1], "stage": stage, "attempt": attempt["number"], "kind": kind, "skills": skills, "outcome": attempt["outcome"],
                     "start": start, "end": end, "seconds": (end - start).total_seconds() if start and end else 0.0,
                     "cost": float((counted.get("cost") or {}).get("amount", 0.0)), "tokens": counted.get("tokens") or {}, "from_events": bool(counted.get("cost_from_events"))})
    rows.sort(key=lambda row: (row["start"] is None, row["start"]))
    envelopes: list[dict[str, Any]] = []
    for response in sorted((production / "agents").glob("*.response.json")):
        try:
            record = json.loads(response.read_text(encoding="utf-8"))
            envelope = json.loads(record["stdout"])
        except (ValueError, KeyError):
            continue
        timing = record.get("timing") or {}
        prompt = response.with_name(response.name.replace(".response.json", ".prompt.txt"))
        usage = envelope.get("usage") or {}
        envelopes.append({"call": response.name.replace(".response.json", "").split("--", 1)[-1].replace("--", " / "), "turns": envelope.get("num_turns") or 0, "seconds": round((envelope.get("duration_ms") or 0) / 1000, 1),
                          "cost": float(envelope.get("total_cost_usd") or 0.0), "input": int(usage.get("input_tokens") or 0), "cache_creation": int(usage.get("cache_creation_input_tokens") or 0),
                          "cache_read": int(usage.get("cache_read_input_tokens") or 0), "output": int(usage.get("output_tokens") or 0), "thinking": int((usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0),
                          "wall": timing.get("wall_seconds"), "answered_after": timing.get("answered_after_seconds"), "model": ", ".join((envelope.get("modelUsage") or {}).keys()), "prompt_words": len(prompt.read_text(encoding="utf-8").split()) if prompt.is_file() else 0})
    calls: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    server: list[dict[str, Any]] = []
    loudness: dict[str, Any] = {}
    stage_node: dict[str, float] = {}  # seconds that the GPU node worked for a stage (images, render), as the Skill measured them
    for events_file in sorted(production.glob("records/*/events/*/*.json")):
        for event in json.loads(events_file.read_text(encoding="utf-8")):
            attributes = event.get("attributes", {})
            name = event["name"]
            if name == "image.attempt":
                stage_node[events_file.parent.name] = stage_node.get(events_file.parent.name, 0.0) + picture_node_seconds(attributes)
            elif name == "render.provider":
                stage_node[events_file.parent.name] = stage_node.get(events_file.parent.name, 0.0) + float(attributes.get("render_elapsed_ms", 0)) / 1000
            if name == "claude.call":
                calls.append(attributes)
            elif name == "image.attempt":
                images.append(attributes)
            elif name == "render.provider":
                server.append(attributes)
            elif name == "audio.loudness":
                loudness = attributes
    critique: dict[str, Any] = {}
    for found in sorted(production.glob("store/instances/review-report-*/data/**/critique.json")):
        try:
            critique = json.loads(found.read_text(encoding="utf-8"))
        except ValueError:
            pass
    report = (_atom("factory", "report", production.name).get("productions") or [{}])[0]
    reasons = []
    for path in sorted(production.glob("records/productions/*.revisions/*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        reasons.append({"line": item.get("line"), "reason": str(item.get("reason", ""))[:260]})
    video_seconds = None
    for video in production.glob("store/instances/approved-video-*/data/captioned-video.mp4"):
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=False)
        try:
            video_seconds = float(probe.stdout.strip())
        except ValueError:
            pass
    return {"id": production.name, "rows": rows, "cost": cost, "envelopes": envelopes, "calls": calls, "images": images, "server": server, "loudness": loudness, "critique": critique,
            "report": report, "revisions": reasons, "video_seconds": video_seconds, "stage_node": stage_node, "status": "delivered" if video_seconds else "not delivered"}


# ---------------------------------------------------------------- numbers

def work_rows(production: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in production["rows"] if row["kind"] != "gate"]


def describe(values: Sequence[float]) -> dict[str, float]:
    values = sorted(values)
    if not values:
        return {"n": 0, "sum": 0.0, "mean": 0.0, "p50": 0.0, "p90": 0.0, "max": 0.0}
    p90 = values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))]
    return {"n": len(values), "sum": sum(values), "mean": statistics.fmean(values), "p50": statistics.median(values), "p90": p90, "max": values[-1]}


def picture_node_seconds(item: dict[str, Any]) -> float:
    """What the node worked for a picture: made ahead, the seconds that the worker measured; drawn by the Stage, the node's own seconds when it said them and the wall time of the request when not."""
    if item.get("made_ahead"):
        return float(item.get("node_seconds_ahead") or 0.0)
    return float(item.get("node_seconds") or float(item.get("elapsed_ms", 0)) / 1000)


def node_seconds(production: dict[str, Any]) -> float:
    return sum(picture_node_seconds(item) for item in production["images"]) + sum(float(item.get("render_elapsed_ms", 0)) / 1000 for item in production["server"])


def summary(production: dict[str, Any]) -> dict[str, Any]:
    rows = work_rows(production)
    total_cost = float(((production["cost"].get("total") or {}).get("amount")) or 0.0)
    tokens = production["cost"].get("tokens") or {}
    agent_cost = sum(item["cost"] for item in production["envelopes"])
    judge_cost = sum(float(call.get("cost_usd") or 0.0) for call in production["calls"] if str(call.get("purpose", "")).startswith("image"))
    critic_cost = sum(float(call.get("cost_usd") or 0.0) for call in production["calls"] if call.get("purpose") == "video.critique")
    images = production["images"]
    detail = {name: sum(item[name] for item in production["envelopes"]) + sum(int(call.get(f"tokens_{name}") or 0) for call in production["calls"]) for name in ("input", "cache_creation", "cache_read", "output")}
    work = sum(row["seconds"] for row in rows)
    video = production.get("video_seconds") or 0.0
    return {"work": work, "waited": float(production["report"].get("human_wait_seconds") or 0.0), "cost": total_cost, "agent_cost": agent_cost, "judge_cost": judge_cost, "critic_cost": critic_cost,
            "other_cost": max(0.0, total_cost - agent_cost - judge_cost - critic_cost), "tokens_in": tokens.get("input", 0), "tokens_out": tokens.get("output", 0), "detail": detail,
            "failed": sum(1 for row in production["rows"] if row["outcome"] != "accepted"), "pictures": len(images), "remade": sum(1 for item in images if item.get("defects") not in ("none", None)),
            "image_seconds": sum(picture_node_seconds(item) for item in images), "claude_calls": len(production["envelopes"]) + len(production["calls"]), "video": video,
            "cost_per_second": total_cost / video if video else None, "work_per_second": work / video if video else None, "revisions": len(production["revisions"]),
            "cache_read_share": detail["cache_read"] / max(1, detail["input"] + detail["cache_creation"] + detail["cache_read"]), "lufs": production["loudness"].get("lufs_after"), "node": node_seconds(production)}


# ---------------------------------------------------------------- svg

def esc(value: Any) -> str:
    return html.escape(str(value))


def svg(width: int, height: int, body: str) -> str:
    return f"<svg viewBox='0 0 {width} {height}' width='100%' style='max-width:{width}px' xmlns='http://www.w3.org/2000/svg' font-family='-apple-system,Segoe UI,sans-serif' font-size='11'>{body}</svg>"


def legend(items: Sequence[tuple[str, str]]) -> str:
    return "<div class='legend'>" + "".join(f"<span><i style='background:{colour}'></i>{esc(label)}</span>" for label, colour in items) + "</div>"


def hbars(rows: Sequence[tuple[str, float, str]], unit: str = "", width: int = 760, label_width: int = 210, fmt: str = "{:.1f}") -> str:
    if not rows:
        return "<p class='muted'>no data</p>"
    top = max(value for _, value, _ in rows) or 1.0
    bar_height, gap = 18, 7
    height = len(rows) * (bar_height + gap) + 10
    body = []
    for index, (label, value, colour) in enumerate(rows):
        y = 5 + index * (bar_height + gap)
        length = (width - label_width - 90) * value / top
        body.append(f"<text x='{label_width - 8}' y='{y + 13}' text-anchor='end' fill='#9fb3c8'>{esc(label[:38])}</text><rect x='{label_width}' y='{y}' width='{max(1.5, length):.1f}' height='{bar_height}' rx='3' fill='{colour}'/>"
                    f"<text x='{label_width + length + 6:.1f}' y='{y + 13}' fill='#e6e6e6'>{fmt.format(value)}{unit}</text>")
    return svg(width, height, "".join(body))


def grouped_bars(categories: Sequence[str], series: Sequence[tuple[str, Sequence[float]]], unit: str = "", width: int = 760, height: int = 260, fmt: str = "{:.1f}") -> str:
    top = max([value for _, values in series for value in values] + [0.0001])
    left, bottom = 46, 60
    plot_w, plot_h = width - left - 10, height - bottom - 16
    group_w = plot_w / max(1, len(categories))
    bar_w = max(4, min(34, (group_w - 8) / max(1, len(series))))
    body = [f"<line x1='{left}' y1='{height - bottom}' x2='{width - 6}' y2='{height - bottom}' stroke='#2a3340'/>"]
    for tick in range(5):
        y = height - bottom - plot_h * tick / 4
        body.append(f"<line x1='{left}' y1='{y:.1f}' x2='{width - 6}' y2='{y:.1f}' stroke='#1d2530'/><text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' fill='#8b98a5'>{fmt.format(top * tick / 4)}</text>")
    for index, category in enumerate(categories):
        x0 = left + index * group_w + (group_w - bar_w * len(series)) / 2
        for position, (label, values) in enumerate(series):
            value = values[index] if index < len(values) else 0.0
            h = plot_h * value / top
            body.append(f"<rect x='{x0 + position * bar_w:.1f}' y='{height - bottom - h:.1f}' width='{bar_w - 2:.1f}' height='{h:.1f}' rx='2' fill='{PALETTE[position % len(PALETTE)]}'><title>{esc(label)}: {fmt.format(value)}{unit}</title></rect>")
        cx = left + index * group_w + group_w / 2
        body.append(f"<text x='{cx:.1f}' y='{height - bottom + 14}' text-anchor='end' transform='rotate(-30 {cx:.1f} {height - bottom + 14})' fill='#9fb3c8'>{esc(category[:22])}</text>")
    return svg(width, height, "".join(body)) + legend([(name, PALETTE[i % len(PALETTE)]) for i, (name, _) in enumerate(series)])


def stacked_h(rows: Sequence[tuple[str, Sequence[tuple[str, float, str]]]], width: int = 760, label_width: int = 150, unit: str = "") -> str:
    if not rows:
        return "<p class='muted'>no data</p>"
    top = max([sum(value for _, value, _ in segments) for _, segments in rows] + [0.0001])
    bar_height, gap = 26, 10
    height = len(rows) * (bar_height + gap) + 10
    body = []
    for index, (label, segments) in enumerate(rows):
        y = 5 + index * (bar_height + gap)
        x = float(label_width)
        body.append(f"<text x='{label_width - 8}' y='{y + 17}' text-anchor='end' fill='#9fb3c8'>{esc(label[:40])}</text>")
        for name, value, colour in segments:
            length = (width - label_width - 80) * value / top
            body.append(f"<rect x='{x:.1f}' y='{y}' width='{max(0.0, length):.1f}' height='{bar_height}' fill='{colour}'><title>{esc(name)}: {value:,.1f}{unit}</title></rect>")
            if length > 46:
                body.append(f"<text x='{x + 4:.1f}' y='{y + 17}' fill='#0f1419' font-weight='600'>{value:,.0f}</text>")
            x += length
        body.append(f"<text x='{x + 6:.1f}' y='{y + 17}' fill='#e6e6e6'>{sum(v for _, v, _ in segments):,.1f}{unit}</text>")
    return svg(width, height, "".join(body))


def donut(parts: Sequence[tuple[str, float, str]], size: int = 190, centre: str = "") -> str:
    total = sum(value for _, value, _ in parts) or 1.0
    radius, inner, cx = size / 2 - 6, size / 2 - 38, size / 2
    angle, body = -math.pi / 2, []
    for name, value, colour in parts:
        sweep = 2 * math.pi * value / total
        if sweep <= 0:
            continue
        sweep = min(sweep, 2 * math.pi - 0.001)
        x1, y1, x2, y2 = cx + radius * math.cos(angle), cx + radius * math.sin(angle), cx + radius * math.cos(angle + sweep), cx + radius * math.sin(angle + sweep)
        x3, y3, x4, y4 = cx + inner * math.cos(angle + sweep), cx + inner * math.sin(angle + sweep), cx + inner * math.cos(angle), cx + inner * math.sin(angle)
        large = 1 if sweep > math.pi else 0
        body.append(f"<path d='M{x1:.1f},{y1:.1f} A{radius},{radius} 0 {large} 1 {x2:.1f},{y2:.1f} L{x3:.1f},{y3:.1f} A{inner},{inner} 0 {large} 0 {x4:.1f},{y4:.1f}Z' fill='{colour}'><title>{esc(name)}: {value:.3f} ({100 * value / total:.0f}%)</title></path>")
        angle += sweep
    body.append(f"<text x='{cx}' y='{cx + 5}' text-anchor='middle' fill='#e6e6e6' font-size='15' font-weight='700'>{esc(centre)}</text>")
    return svg(size, size, "".join(body))


def gantt(production: dict[str, Any], width: int = 1000) -> str:
    """Work stages on one time axis; idle gaps longer than two minutes (people deciding) are squeezed to a few seconds."""
    rows = [row for row in production["rows"] if row["start"] and row["end"] and row["kind"] != "gate"]
    if not rows:
        return "<p class='muted'>no data</p>"
    t0, shift, last_end, placed = rows[0]["start"], 0.0, rows[0]["start"], []
    for row in rows:
        gap = (row["start"] - last_end).total_seconds()
        if gap > 120:
            shift += gap - 4
        begin = (row["start"] - t0).total_seconds() - shift
        placed.append((row, begin, begin + row["seconds"]))
        last_end = max(last_end, row["end"])
    horizon = max(end for _, _, end in placed) or 1.0
    label_width, row_height = 230, 20
    height = len(placed) * row_height + 40
    scale = (width - label_width - 20) / horizon
    body = []
    for tick in range(0, int(horizon) + 1, 300 if horizon > 900 else 120):
        x = label_width + tick * scale
        body.append(f"<line x1='{x:.1f}' y1='16' x2='{x:.1f}' y2='{height - 14}' stroke='#1d2530'/><text x='{x:.1f}' y='11' fill='#8b98a5' text-anchor='middle'>{tick // 60} min</text>")
    for index, (row, begin, end) in enumerate(placed):
        y = 22 + index * row_height
        gpu = min(row["seconds"], production.get("stage_node", {}).get(row["stage"], 0.0)) if row["kind"] == "skill" else 0.0
        body.append(f"<text x='{label_width - 8}' y='{y + 12}' text-anchor='end' fill='#9fb3c8'>{esc(row['stage'])}</text><rect x='{label_width + begin * scale:.1f}' y='{y}' width='{max(2.0, (end - begin) * scale):.1f}' height='{row_height - 5}' rx='3' fill='{KIND_COLOURS[row['kind']]}'>"
                    f"<title>{esc(row['stage'])} ({esc(row['line'])}): {row['seconds']:.0f} s, USD {row['cost']:.3f}</title></rect>")
        if gpu > 0:  # the part of the stage in which the GPU node worked, drawn over the stage
            body.append(f"<rect x='{label_width + begin * scale:.1f}' y='{y + 3}' width='{max(2.0, gpu * scale):.1f}' height='{row_height - 11}' rx='2' fill='#4cc38a'><title>{gpu:.0f} s of the GPU node in this stage</title></rect>")
        if (end - begin) * scale > 38:
            body.append(f"<text x='{label_width + begin * scale + 4:.1f}' y='{y + 11}' fill='#0f1419' font-weight='600'>{row['seconds']:.0f}s</text>")
    return svg(width, height, "".join(body)) + legend([("agent (claude -p)", KIND_COLOURS["agent"]), ("skill on the Mac (python)", KIND_COLOURS["skill"]), ("time that the GPU node worked inside a stage", "#4cc38a")])


def line_chart(categories: Sequence[str], series: Sequence[tuple[str, Sequence[float | None]]], width: int = 520, height: int = 230, fmt: str = "{:.1f}") -> str:
    """Lines with a point for each round: how a number goes from round to round."""
    values = [value for _, items in series for value in items if value is not None]
    if not values:
        return "<p class='muted'>no data</p>"
    low, high = min(values + [0.0]), max(values)
    high = high if high > low else low + 1
    left, bottom, top = 48, 34, 14
    plot_w, plot_h = width - left - 14, height - bottom - top
    step = plot_w / max(1, len(categories) - 1)
    body = []
    for tick in range(5):
        y = top + plot_h * (1 - tick / 4)
        body.append(f"<line x1='{left}' y1='{y:.1f}' x2='{width - 10}' y2='{y:.1f}' stroke='#1d2530'/><text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' fill='#8b98a5'>{fmt.format(low + (high - low) * tick / 4)}</text>")
    for index, category in enumerate(categories):
        body.append(f"<text x='{left + index * step:.1f}' y='{height - 12}' text-anchor='middle' fill='#9fb3c8'>{esc(category)}</text>")
    for position, (label, items) in enumerate(series):
        points = [(left + index * step, top + plot_h * (1 - (value - low) / (high - low))) for index, value in enumerate(items) if value is not None]
        colour = PALETTE[position % len(PALETTE)]
        if len(points) > 1:
            body.append(f"<polyline fill='none' stroke='{colour}' stroke-width='2.2' points='{' '.join(f'{x:.1f},{y:.1f}' for x, y in points)}'/>")
        for index, value in enumerate(items):
            if value is not None:
                x, y = left + index * step, top + plot_h * (1 - (value - low) / (high - low))
                body.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='4' fill='{colour}'><title>{esc(label)} {esc(categories[index])}: {fmt.format(value)}</title></circle>")
    return svg(width, height, "".join(body)) + legend([(name, PALETTE[i % len(PALETTE)]) for i, (name, _) in enumerate(series)])


def diverging(rows: Sequence[tuple[str, float]], unit: str = "", width: int = 760, label_width: int = 190) -> str:
    """Bars to the left (better, green) and to the right (worse, orange) of a centre line: what changed from the first round to the last."""
    if not rows:
        return "<p class='muted'>no data</p>"
    top = max(abs(value) for _, value in rows) or 1.0
    centre = label_width + (width - label_width - 60) / 2
    half = (width - label_width - 60) / 2
    bar_height, gap = 17, 7
    height = len(rows) * (bar_height + gap) + 12
    body = [f"<line x1='{centre:.1f}' y1='0' x2='{centre:.1f}' y2='{height}' stroke='#2a3340'/>"]
    for index, (label, value) in enumerate(rows):
        y = 6 + index * (bar_height + gap)
        length = half * abs(value) / top
        x = centre - length if value < 0 else centre
        colour = "#4cc38a" if value < 0 else "#ff7757"
        body.append(f"<text x='{label_width - 8}' y='{y + 13}' text-anchor='end' fill='#9fb3c8'>{esc(label[:30])}</text><rect x='{x:.1f}' y='{y}' width='{max(1.5, length):.1f}' height='{bar_height}' rx='3' fill='{colour}'/>"
                    f"<text x='{(centre + length + 6) if value >= 0 else (centre - length - 6):.1f}' y='{y + 13}' text-anchor='{'start' if value >= 0 else 'end'}' fill='#e6e6e6'>{value:+.0f}{unit}</text>")
    return svg(width, height, "".join(body)) + legend([("faster / cheaper / fewer (better)", "#4cc38a"), ("slower / dearer / more (worse)", "#ff7757")])


def scatter(points: Sequence[tuple[float, float, str, str]], x_label: str, y_label: str, width: int = 620, height: int = 300) -> str:
    """(x, y, colour, title) points: each call of Claude by its seconds and its cost."""
    if not points:
        return "<p class='muted'>no data</p>"
    top_x, top_y = max(p[0] for p in points) or 1.0, max(p[1] for p in points) or 1.0
    left, bottom = 52, 40
    plot_w, plot_h = width - left - 14, height - bottom - 14
    body = [f"<line x1='{left}' y1='{height - bottom}' x2='{width - 8}' y2='{height - bottom}' stroke='#2a3340'/><line x1='{left}' y1='10' x2='{left}' y2='{height - bottom}' stroke='#2a3340'/>",
            f"<text x='{width / 2}' y='{height - 6}' text-anchor='middle' fill='#8b98a5'>{esc(x_label)}</text><text x='12' y='{height / 2}' fill='#8b98a5' transform='rotate(-90 12 {height / 2})' text-anchor='middle'>{esc(y_label)}</text>"]
    for tick in range(5):
        x, y = left + plot_w * tick / 4, height - bottom - plot_h * tick / 4
        body.append(f"<text x='{x:.1f}' y='{height - bottom + 14}' text-anchor='middle' fill='#8b98a5'>{top_x * tick / 4:.0f}</text><text x='{left - 6}' y='{y + 4:.1f}' text-anchor='end' fill='#8b98a5'>{top_y * tick / 4:.2f}</text>")
    for x, y, colour, title in points:
        body.append(f"<circle cx='{left + plot_w * x / top_x:.1f}' cy='{height - bottom - plot_h * y / top_y:.1f}' r='5' fill='{colour}' fill-opacity='.8'><title>{esc(title)}</title></circle>")
    return svg(width, height, "".join(body))


def heat(rows: Sequence[tuple[str, Sequence[float]]], columns: Sequence[str], unit: str = " s") -> str:
    """A table whose cells are shaded by their value, per row: where each round spends its time."""
    head = "".join(f"<th>{esc(item)}</th>" for item in columns)
    body = []
    for label, values in rows:
        top = max(values) or 1.0
        cells = "".join(f"<td style='background:rgba(255,119,87,{0.08 + 0.7 * value / top:.2f})'>{value:.0f}{unit}</td>" for value in values)
        body.append(f"<tr><td>{esc(label)}</td>{cells}</tr>")
    return f"<table class='heat'><thead><tr><th>Stage</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def table(headers: Sequence[str], body: Sequence[Sequence[Any]], cls: str = "") -> str:
    head = "".join(f"<th>{esc(item)}</th>" for item in headers)
    lines = "".join("<tr>" + "".join(f"<td>{item if str(item).startswith('<') else esc(item)}</td>" for item in row) + "</tr>" for row in body)
    return f"<table class='{cls}'><thead><tr>{head}</tr></thead><tbody>{lines}</tbody></table>"


def money(value: float) -> str:
    return f"{value:.3f}"


def minutes(seconds: float) -> str:
    return f"{seconds / 60:.1f} min" if seconds >= 90 else f"{seconds:.0f} s"


def delta(current: float, base: float) -> str:
    if not base:
        return ""
    change = 100 * (current - base) / base
    return f"<small class='{'good' if change <= 0 else 'bad'}'>{change:+.0f}% vs first</small>"


# ---------------------------------------------------------------- page

def build(productions: list[dict[str, Any]]) -> str:
    sums = [summary(item) for item in productions]
    names = [item["id"].replace("ai-factory-", "") for item in productions]
    expected = max([len([row for row in item["rows"] if row["outcome"] == "accepted"]) for item in productions] + [1])
    for item, total in zip(productions, sums):
        total["stages_done"] = len({(row["line"], row["stage"]) for row in item["rows"] if row["outcome"] == "accepted"})
        total["partial"] = item["status"] != "delivered"
    base = next((total for total in sums if not total["partial"]), sums[0])
    cards = []
    for index, (name, production, total) in enumerate(zip(names, productions, sums)):
        partial = f"<div class='warn'>INCOMPLETE round: {total['stages_done']} stages done, it never delivered a video. Its time, cost and tokens are those of the part that ran; do not compare them with a delivered round.</div>" if total["partial"] else ""
        detail = total["detail"]
        cards.append(f"<div class='card kpi'><h3>{esc(name)} <span class='tag {'ok' if production['status'] == 'delivered' else 'ko'}'>{production['status']}</span></h3>{partial}<div class='big'>{minutes(total['work'])}<small>work</small></div>"
                     f"<div class='big'>USD {money(total['cost'])}{delta(total['cost'], base['cost']) if (index and not total['partial'] and base is not total) else ''}<small>cost</small></div>"
                     f"<div class='mini'>tokens: new input {detail['input']:,} · cache created {detail['cache_creation']:,} · cache re-read {detail['cache_read']:,} · output {detail['output']:,}<br>claude calls {total['claude_calls']} · pictures {total['pictures']} ({total['remade']} remade)<br>"
                     f"auto repairs {total['revisions']} · failed attempts {total['failed']}<br>video {total['video']:.1f} s · loudness {total['lufs'] if total['lufs'] is not None else '–'} LUFS</div></div>")

    kind_rows = []
    for name, production, total in zip(names, productions, sums):
        agent = sum(row["seconds"] for row in work_rows(production) if row["kind"] == "agent")
        skill = sum(row["seconds"] for row in work_rows(production) if row["kind"] == "skill")
        kind_rows.append((name, [("claude agents", agent, KIND_COLOURS["agent"]), ("GPU node (images + render)", total["node"], "#4cc38a"), ("local skills on the Mac", max(0.0, skill - total["node"]), KIND_COLOURS["skill"])]))
    time_chart = stacked_h(kind_rows, unit=" s") + legend([("claude agents", KIND_COLOURS["agent"]), ("GPU node (images + render)", "#4cc38a"), ("local skills on the Mac", KIND_COLOURS["skill"])])

    stage_names: list[str] = []
    for production in productions:
        for row in work_rows(production):
            if row["stage"] not in stage_names and row["seconds"] >= 5:
                stage_names.append(row["stage"])
    stage_chart = grouped_bars(stage_names, [(name, [sum(row["seconds"] for row in work_rows(production) if row["stage"] == stage) for stage in stage_names]) for name, production in zip(names, productions)], " s", height=300, fmt="{:.0f}")

    donuts = "".join(f"<div class='donutbox'>{donut([('agents (director, extraction)', t['agent_cost'], '#7aa2ff'), ('image judge', t['judge_cost'], '#ff7757'), ('video critic', t['critic_cost'], '#c678dd'), ('other', t['other_cost'], '#6b7785')], centre='$' + money(t['cost']))}<b>{esc(n)}</b></div>" for n, t in zip(names, sums))
    cost_legend = legend([("agents (director, extraction)", "#7aa2ff"), ("image judge", "#ff7757"), ("video critic", "#c678dd"), ("other", "#6b7785")])

    token_rows = []
    for name, production in zip(names, productions):
        for item in production["envelopes"]:
            token_rows.append((f"{name} · {item['call'].split(' / ')[1] if ' / ' in item['call'] else item['call']}", [(label, float(item[label]), TOKEN_COLOURS[label]) for label in TOKEN_COLOURS]))
        by_purpose: dict[str, dict[str, float]] = {}
        for call in production["calls"]:
            row = by_purpose.setdefault(str(call.get("purpose")), {"n": 0, "input": 0, "cache_creation": 0, "cache_read": 0, "output": 0})
            row["n"] += 1
            for label in TOKEN_COLOURS:
                row[label] += int(call.get(f"tokens_{label}") or 0)
        for purpose, row in by_purpose.items():
            token_rows.append((f"{name} · {purpose} x{int(row['n'])}", [(label, float(row[label]), TOKEN_COLOURS[label]) for label in TOKEN_COLOURS]))
    token_chart = stacked_h(token_rows, label_width=250, width=900) + legend(list(TOKEN_COLOURS.items()))

    image_blocks = []
    for name, production in zip(names, productions):
        per_scene: dict[str, list[dict[str, Any]]] = {}
        for item in production["images"]:
            per_scene.setdefault(str(item.get("scene")), []).append(item)
        rows = []
        for scene, attempts in per_scene.items():
            segments = []
            for item in attempts:
                defect = str(item.get("defects", "none")).split(",")[0].split(" ")[0] or "none"
                segments.append((defect, float(item.get("elapsed_ms", 0)) / 1000, DEFECT_COLOURS.get(defect, "#6b7785")))
            rows.append((scene, segments))
        if rows:
            image_blocks.append(f"<h4>{esc(name)}: seconds on the GPU node; one segment per attempt, coloured by the defect found</h4>" + stacked_h(rows, unit=" s", label_width=110))
    defect_counts: dict[str, list[float]] = {}
    for index, production in enumerate(productions):
        for item in production["images"]:
            defect = str(item.get("defects", "none")).split(",")[0].split(" ")[0] or "none"
            defect_counts.setdefault(defect, [0.0] * len(productions))[index] += 1
    defect_chart = grouped_bars(list(defect_counts), [(n, [defect_counts[d][i] for d in defect_counts]) for i, n in enumerate(names)], height=240, fmt="{:.0f}") if defect_counts else ""

    judge_rows = [(f"{name} {call.get('purpose')} {call.get('scene')}#{call.get('attempt')}", float(call.get("cost_usd") or 0.0), PALETTE[index % len(PALETTE)])
                  for index, (name, production) in enumerate(zip(names, productions)) for call in production["calls"]]
    judge_chart = hbars(judge_rows[:40], " USD", fmt="{:.3f}", label_width=270)

    critic_blocks = []
    score_names = ["hook", "legibility", "imagery", "polish"]
    scored = [(n, p["critique"]) for n, p in zip(names, productions) if p["critique"]]
    if scored:
        critic_blocks.append("<h4>Scores of the video critic (1 to 5)</h4>" + grouped_bars(score_names, [(n, [float((c.get("scores") or {}).get(s, 0)) for s in score_names]) for n, c in scored], width=620, height=230, fmt="{:.0f}"))
        kinds: dict[str, list[float]] = {}
        for index, (_, c) in enumerate(scored):
            for finding in c.get("findings", []):
                kinds.setdefault(finding["kind"], [0.0] * len(scored))[index] += 1
        if kinds:
            critic_blocks.append("<h4>Findings by kind</h4>" + grouped_bars(list(kinds), [(n, [kinds[k][i] for k in kinds]) for i, (n, _) in enumerate(scored)], height=240, fmt="{:.0f}"))
        for n, c in scored:
            critic_blocks.append(f"<h4>{esc(n)}: {esc(c.get('summary', ''))}</h4>" + table(["Second", "Kind", "Severity", "What is wrong"], [[f["second"], f["kind"], f["severity"], f["note"]] for f in c.get("findings", [])]))

    server_rows = []
    for name, production in zip(names, productions):
        for item in production["server"]:
            node, total = float(item.get("render_elapsed_ms", 0)) / 1000, float(item.get("elapsed_ms", 0)) / 1000
            up, down = float(item.get("project_bytes", 0)) / 1e6, float(item.get("video_bytes", 0)) / 1e6
            server_rows.append([name, item.get("provider"), f"{node:.0f} s", f"{max(0.0, total - node):.0f} s", f"{total:.0f} s", f"{up:.1f} MB", f"{down:.1f} MB", f"{(up + down) / max(0.1, total - node):.1f} MB/s"])

    stat_rows = []
    for name, production in zip(names, productions):
        for label, values in (("stage seconds (work)", [row["seconds"] for row in work_rows(production)]), ("image generation s/attempt", [float(i.get("elapsed_ms", 0)) / 1000 for i in production["images"]]),
                              ("claude call seconds", [float(c.get("seconds") or 0) for c in production["calls"]] + [e["seconds"] for e in production["envelopes"]]),
                              ("claude call USD", [float(c.get("cost_usd") or 0) for c in production["calls"]] + [e["cost"] for e in production["envelopes"]]),
                              ("tokens per claude call", [sum(int(c.get(f"tokens_{k}") or 0) for k in TOKEN_COLOURS) for c in production["calls"]] + [e["input"] + e["cache_creation"] + e["cache_read"] + e["output"] for e in production["envelopes"]])):
            d = describe(values)
            stat_rows.append([name, label, d["n"], f"{d['sum']:,.1f}", f"{d['mean']:,.2f}", f"{d['p50']:,.2f}", f"{d['p90']:,.2f}", f"{d['max']:,.2f}"])
    stats = table(["Round", "Metric", "n", "sum", "mean", "p50", "p90", "max"], stat_rows, "stats")

    efficiency = table(["Metric", *names], [
        ["Work time (min)", *[f"{t['work'] / 60:.1f}" for t in sums]],
        ["Waiting at gates (min)", *[f"{t['waited'] / 60:.1f}" for t in sums]],
        ["Cost USD", *[money(t["cost"]) for t in sums]],
        ["Cost per second of video (USD)", *[f"{t['cost_per_second']:.3f}" if t["cost_per_second"] else "–" for t in sums]],
        ["Work seconds per second of video", *[f"{t['work_per_second']:.1f}" if t["work_per_second"] else "–" for t in sums]],
        ["Share of the work on the GPU node", *[f"{100 * t['node'] / max(1, t['work']):.0f} %" for t in sums]],
        ["Claude context tokens (cache read + created) share", *[f"{100 * (t['detail']['cache_read'] + t['detail']['cache_creation']) / max(1, sum(t['detail'].values())):.0f} %" for t in sums]],
        ["Tokens in / out", *[f"{t['tokens_in']:,} / {t['tokens_out']:,}" for t in sums]],
        ["Claude calls (agents + Skills)", *[t["claude_calls"] for t in sums]],
        ["Pictures generated / remade", *[f"{t['pictures']} / {t['remade']}" for t in sums]],
        ["Seconds of GPU on pictures", *[f"{t['image_seconds']:.0f}" for t in sums]],
        ["Automatic repairs of a Line", *[t["revisions"] for t in sums]],
        ["Integrated loudness (LUFS)", *[t["lufs"] if t["lufs"] is not None else "–" for t in sums]],
    ], "kpi")

    purposes: list[str] = []
    for production in productions:
        for call in production["calls"]:
            if str(call.get("purpose")) not in purposes:
                purposes.append(str(call.get("purpose")))
    call_rows = []
    for purpose in ["agent: source.extract", "agent: treatment.design (director)", *purposes]:
        row: list[Any] = [purpose]
        for production in productions:
            if purpose.startswith("agent: source"):
                items = [e for e in production["envelopes"] if "source.extract" in e["call"]]
                row.append(f"{len(items)} calls · USD {sum(e['cost'] for e in items):.3f} · {sum(e['turns'] for e in items)} turns" if items else "0")
            elif purpose.startswith("agent: treatment"):
                items = [e for e in production["envelopes"] if "treatment.design" in e["call"]]
                row.append(f"{len(items)} calls · USD {sum(e['cost'] for e in items):.3f} · {sum(e['turns'] for e in items)} turns" if items else "0")
            else:
                items = [c for c in production["calls"] if str(c.get("purpose")) == purpose]
                row.append(f"{len(items)} calls · USD {sum(float(c.get('cost_usd') or 0) for c in items):.3f}" if items else "0")
        call_rows.append(row)
    calls_table = table(["Why claude is called", *names], call_rows) + "<p class='muted'>An image judge call happens once per picture attempt: more attempts, more calls. The director and the extraction are the only agents of a production.</p>"
    gpu_stage_rows = []
    for stage in sorted({row["stage"] for production in productions for row in work_rows(production)}):
        cells: list[Any] = [stage]
        any_node = False
        for production in productions:
            rows = [row for row in work_rows(production) if row["stage"] == stage]
            seconds = sum(row["seconds"] for row in rows)
            node = production.get("stage_node", {}).get(stage, 0.0)
            any_node = any_node or node > 0
            cells.append(f"{seconds:.0f} s" + (f" · <b class='good'>{node:.0f} s on the GPU node</b>" if node else "") if rows else "–")
        gpu_stage_rows.append((any_node, cells))
    gpu_table = table(["Stage", *names], [cells for node, cells in sorted(gpu_stage_rows, key=lambda item: not item[0])])
    wall_rows = []
    for name, production, total in zip(names, productions, sums):
        gpu = {"images": sum(picture_node_seconds(i) for i in production["images"]), "final render": sum(float(s.get("render_elapsed_ms", 0)) / 1000 for s in production["server"])}
        wall_rows.append((name, [("pictures", gpu["images"], "#4cc38a"), ("final render", gpu["final render"], "#56b6c2"), ("rest of the work (Mac and Claude)", max(0.0, total["work"] - total["node"]), "#6b7785")]))
    gpu_chart = stacked_h(wall_rows, unit=" s") + legend([("pictures (node)", "#4cc38a"), ("final render (node)", "#56b6c2"), ("rest of the work (Mac and Claude)", "#6b7785")])
    health = []
    for name, production in zip(names, productions):
        drawn = [item for item in production["images"] if item.get("gpu_peak_temperature_c") is not None]
        if drawn:
            labels = [f"{item.get('scene')}#{item.get('attempt')}" for item in drawn]
            health.append(f"<h4>{esc(name)}: the GPU while each picture was drawn</h4>" + line_chart(labels, [("seconds the node worked", [picture_node_seconds(item) for item in drawn]), ("peak temperature (C)", [float(item["gpu_peak_temperature_c"]) for item in drawn]),
                         ("mean clock (MHz / 10)", [float(item.get("gpu_mean_clock_mhz") or 0) / 10 for item in drawn])], width=720, fmt="{:.0f}"))
            slowed = sorted({str(item.get("gpu_slowed_by")) for item in drawn if item.get("gpu_slowed_by")})
            health.append(f"<p class='muted'>Slowed by: {esc(', '.join(slowed) or 'nothing was reported')}.</p>")
    gpu_health = "".join(health) or "<p class='muted'>No round of this comparison has the temperature and the clock of the GPU: they come from Atom Server 0.6.5.</p>"
    repairs = "".join(f"<li><b>{esc(n)}</b> · {esc(r['line'])}: {esc(r['reason'])}</li>" for n, p in zip(names, productions) for r in p["revisions"]) or "<li class='muted'>none</li>"

    sections = []
    for name, production in zip(names, productions):
        body = [[row["line"], row["stage"], f"<span class='chip' style='background:{KIND_COLOURS[row['kind']]}'>{row['kind']}</span>", row["skills"][:70], row["attempt"], row["outcome"], f"{row['seconds']:.0f}",
                 money(row["cost"]) + (" *" if row["from_events"] else ""), f"{row['tokens'].get('input', 0):,} / {row['tokens'].get('output', 0):,}" if row["tokens"] else "–"] for row in production["rows"]]
        envelopes = table(["Agent call", "Turns", "Prompt words", "Model seconds", "Wall seconds (outside the model)", "Input", "Cache created", "Cache read", "Output (thinking)", "USD", "Context tokens per prompt word"],
                          [[e["call"], e["turns"], e["prompt_words"], e["seconds"], (f"{e['wall']:.0f} ({e['wall'] - e['seconds']:.0f} outside)" if e.get("wall") is not None else "not recorded"), e["input"], f"{e['cache_creation']:,}", f"{e['cache_read']:,}", f"{e['output']:,} ({e['thinking']:,})", money(e["cost"]),
                            f"{(e['input'] + e['cache_creation'] + e['cache_read']) / max(1, e['prompt_words']):.0f}"] for e in production["envelopes"]])
        calls = table(["Purpose", "Scene", "Try", "Seconds", "Input", "Cache created", "Cache read", "Output", "USD", "Answered"],
                      [[c.get("purpose"), c.get("scene"), c.get("attempt"), c.get("seconds"), c.get("tokens_input"), c.get("tokens_cache_creation"), c.get("tokens_cache_read"), c.get("tokens_output"), money(float(c.get("cost_usd") or 0)),
                        "yes" if c.get("answered", True) else "no"] for c in production["calls"]])
        sections.append(f"<h3>{esc(name)}: timeline of the work (idle gaps squeezed)</h3>{gantt(production)}<h4>Stage by stage</h4>"
                        + table(["Line", "Stage", "Who", "Skills", "Try", "Outcome", "Seconds", "USD", "Tokens in / out"], body, "stages") + "<p class='muted'>* cost recovered from the claude calls of an attempt that reported none.</p>"
                        + f"<h4>Agent calls (claude -p)</h4>{envelopes}<h4>Claude calls made by Skills</h4>{calls}")

    # ---- did it improve? ------------------------------------------------------------------------------------------------------------------
    delivered = [i for i, total in enumerate(sums) if not total["partial"]] or list(range(len(sums)))
    stage_seconds = [{} for _ in productions]
    for index, production in enumerate(productions):
        for row in work_rows(production):
            stage_seconds[index][row["stage"]] = stage_seconds[index].get(row["stage"], 0.0) + row["seconds"]
    image_stage = [seconds.get("assets.produce", 0.0) for seconds in stage_seconds]
    scores = [(p["critique"].get("scores") or {}) for p in productions]
    blockers = [sum(1 for f in p["critique"].get("findings", []) if f["severity"] == "blocker") if p["critique"] else None for p in productions]
    findings = [len(p["critique"].get("findings", [])) if p["critique"] else None for p in productions]
    metrics: list[tuple[str, list[Any], bool | None, str]] = [  # name, value per round, lower is better, format
        ("Work time (s)", [t["work"] for t in sums], True, "{:.0f}"),
        ("Work time without the pictures (s)", [t["work"] - image_stage[i] for i, t in enumerate(sums)], True, "{:.0f}"),
        ("Stage of the pictures (s)", image_stage, True, "{:.0f}"),
        ("Narration stage (s)", [seconds.get("narration.produce", 0.0) for seconds in stage_seconds], True, "{:.0f}"),
        ("Captions burn + subtitles (s)", [seconds.get("captions.burn", 0.0) + seconds.get("subtitles.generate", 0.0) for seconds in stage_seconds], True, "{:.0f}"),
        ("Cost USD", [t["cost"] for t in sums], True, "{:.3f}"),
        ("Cost of the agents USD", [t["agent_cost"] for t in sums], True, "{:.3f}"),
        ("Cost of the image judge USD", [t["judge_cost"] for t in sums], True, "{:.3f}"),
        ("Pictures drawn (attempts)", [t["pictures"] for t in sums], True, "{:.0f}"),
        ("Pictures made again", [t["remade"] for t in sums], True, "{:.0f}"),
        ("Seconds that the node worked (rounds before 0.5.73 count its queue)", [t["node"] for t in sums], None, "{:.0f}"),
        ("Claude calls", [t["claude_calls"] for t in sums], True, "{:.0f}"),
        ("Tokens: cache created", [t["detail"]["cache_creation"] for t in sums], True, "{:,.0f}"),
        ("Tokens: cache re-read", [t["detail"]["cache_read"] for t in sums], True, "{:,.0f}"),
        ("Automatic repairs of a Line", [t["revisions"] for t in sums], True, "{:.0f}"),
        ("Critic: hook (1-5)", [s.get("hook") for s in scores], False, "{:.0f}"),
        ("Critic: legibility (1-5)", [s.get("legibility") for s in scores], False, "{:.0f}"),
        ("Critic: imagery (1-5)", [s.get("imagery") for s in scores], False, "{:.0f}"),
        ("Critic: polish (1-5)", [s.get("polish") for s in scores], False, "{:.0f}"),
        ("Critic: blockers", blockers, True, "{:.0f}"),
        ("Critic: findings", findings, True, "{:.0f}"),
    ]
    first, last = (delivered[0], delivered[-1]) if len(delivered) > 1 else (0, len(sums) - 1)
    improve_rows = []
    for label, values, lower_better, fmt in metrics:
        a, b = values[first], values[last]
        change = ""
        if a is not None and b is not None and a != b:
            percent = 100 * (b - a) / abs(a) if a else 0
            better = None if lower_better is None else (b < a) == lower_better
            colour = "muted" if better is None else "good" if better else "bad"
            change = f"<b class='{colour}'>{'▲' if b > a else '▼'} {percent:+.0f}%</b>" if a else f"<b class='{colour}'>{b - a:+.1f}</b>"
        improve_rows.append([label, *[("–" if v is None else fmt.format(v)) for v in values], change])
    improvement_table = table(["Metric", *names, f"{names[first]} → {names[last]}"], improve_rows, "kpi")
    deltas = [(stage, stage_seconds[last].get(stage, 0.0) - stage_seconds[first].get(stage, 0.0)) for stage in sorted({s for item in stage_seconds for s in item})]
    deltas = sorted([item for item in deltas if abs(item[1]) >= 3], key=lambda item: item[1])
    trend_names = [n for n in names]
    trend_work = line_chart(trend_names, [("work (min)", [t["work"] / 60 for t in sums]), ("without the pictures (min)", [(t["work"] - image_stage[i]) / 60 for i, t in enumerate(sums)])], fmt="{:.0f}")
    trend_cost = line_chart(trend_names, [("cost (USD)", [t["cost"] for t in sums]), ("agents (USD)", [t["agent_cost"] for t in sums]), ("image judge (USD)", [t["judge_cost"] for t in sums])], fmt="{:.2f}")
    trend_critic = line_chart(trend_names, [(label, [s.get(key) for s in scores]) for label, key in (("hook", "hook"), ("legibility", "legibility"), ("imagery", "imagery"), ("polish", "polish"))], fmt="{:.0f}") if any(scores) else "<p class='muted'>no critic</p>"
    trend_pictures = line_chart(trend_names, [("pictures drawn", [float(t["pictures"]) for t in sums]), ("made again", [float(t["remade"]) for t in sums]), ("blockers of the critic", [float(b) if b is not None else None for b in blockers])], fmt="{:.0f}")
    all_stages = sorted({s for item in stage_seconds for s in item}, key=lambda s: -max(item.get(s, 0.0) for item in stage_seconds))
    stage_stack = stacked_h([(name, [(stage, stage_seconds[i].get(stage, 0.0), PALETTE[j % len(PALETTE)]) for j, stage in enumerate(all_stages[:8])] + [("other stages", sum(v for k, v in stage_seconds[i].items() if k not in all_stages[:8]), "#6b7785")]) for i, name in enumerate(names)], unit=" s") + legend([(stage, PALETTE[j % len(PALETTE)]) for j, stage in enumerate(all_stages[:8])] + [("other stages", "#6b7785")])
    heatmap = heat([(stage, [item.get(stage, 0.0) for item in stage_seconds]) for stage in all_stages], names)
    purpose_colours = {purpose: PALETTE[i % len(PALETTE)] for i, purpose in enumerate(["image.review", "image.repeat-review", "video.critique", "agent"])}
    dots = [(float(c.get("seconds") or 0), float(c.get("cost_usd") or 0), purpose_colours.get(str(c.get("purpose")), "#999"), f"{names[i]} {c.get('purpose')} {c.get('scene')}#{c.get('attempt')}: {c.get('seconds')} s, USD {float(c.get('cost_usd') or 0):.3f}")
            for i, p in enumerate(productions) for c in p["calls"]]
    dots += [(e["seconds"], e["cost"], purpose_colours["agent"], f"{names[i]} agent {e['call']}: {e['seconds']} s, USD {e['cost']:.3f}, {e['turns']} turns") for i, p in enumerate(productions) for e in p["envelopes"]]
    scatter_chart = scatter(dots, "seconds of the call", "USD of the call") + legend([(k, v) for k, v in purpose_colours.items()])
    util = grouped_bars(["node busy (share of the work)", "pictures (share of the work)", "Claude agents (share of the work)"], [(n, [100 * t["node"] / max(1, t["work"]), 100 * t["image_seconds"] / max(1, t["work"]), 100 * sum(r["seconds"] for r in work_rows(p) if r["kind"] == "agent") / max(1, t["work"])]) for n, t, p in zip(names, sums, productions)], " %", width=640, height=240, fmt="{:.0f}")
    token_split = stacked_h([(n, [("new input", float(t["detail"]["input"]), TOKEN_COLOURS["input"]), ("cache created", float(t["detail"]["cache_creation"]), TOKEN_COLOURS["cache_creation"]), ("cache re-read", float(t["detail"]["cache_read"]), TOKEN_COLOURS["cache_read"]), ("output", float(t["detail"]["output"]), TOKEN_COLOURS["output"])]) for n, t in zip(names, sums)], label_width=90, width=900) + legend(list(TOKEN_COLOURS.items()))
    attempts_scene = {}
    for index, production in enumerate(productions):
        for item in production["images"]:
            attempts_scene.setdefault(str(item.get("scene")), [0.0] * len(productions))[index] += 1
    scene_attempts = grouped_bars(list(attempts_scene), [(n, [attempts_scene[s][i] for s in attempts_scene]) for i, n in enumerate(names)], width=640, height=230, fmt="{:.0f}") if attempts_scene else ""
    improve_html = (f"<p class='muted'>Compared from {esc(names[first])} (first delivered round) to {esc(names[last])} (last delivered round). Green is better, orange is worse.</p>{improvement_table}"
                    f"<div class='grid2'><div><h4>Work time and work without the pictures (min), round by round</h4>{trend_work}</div><div><h4>Cost, round by round (USD)</h4>{trend_cost}</div>"
                    f"<div><h4>Scores of the video critic, round by round</h4>{trend_critic}</div><div><h4>Pictures drawn, made again and critic blockers</h4>{trend_pictures}</div></div>"
                    f"<h4>What changed stage by stage, {esc(names[first])} → {esc(names[last])} (seconds)</h4>{diverging(deltas, ' s')}"
                    f"<h4>Where each round spends its time (seconds, darker is more)</h4>{heatmap}<h4>Work time by stage, stacked</h4>{stage_stack}"
                    f"<div class='grid2'><div><h4>Share of the work: node, pictures, agents</h4>{util}</div><div><h4>Pictures drawn by scene</h4>{scene_attempts}</div></div>"
                    f"<h4>Every call of Claude: seconds against cost</h4>{scatter_chart}<h4>Tokens of each round by kind</h4>{token_split}")
    replacements = {"%IMPROVE%": improve_html, "%GENERATED%": datetime.now().strftime("%Y-%m-%d %H:%M"), "%CARDS%": "".join(cards), "%EFFICIENCY%": efficiency, "%TIME%": time_chart, "%STAGES%": stage_chart,
                    "%DONUTS%": f"<div class='donuts'>{donuts}</div>{cost_legend}", "%TOKENS%": token_chart, "%JUDGE%": judge_chart,
                    "%IMAGES%": "".join(image_blocks) + legend(list(DEFECT_COLOURS.items())) + "<h4>Attempts by defect</h4>" + defect_chart,
                    "%CRITIC%": "".join(critic_blocks) or "<p class='muted'>no critic ran in these rounds</p>",
                    "%SERVER%": table(["Round", "Provider", "Render on node", "Transfer", "Total", "Project up", "Video down", "Link speed"], server_rows) if server_rows else "<p class='muted'>no render</p>",
                    "%GPUHEALTH%": gpu_health, "%STATS%": stats, "%CALLS%": calls_table, "%GPUTABLE%": gpu_table, "%GPUCHART%": gpu_chart, "%REPAIRS%": repairs, "%SECTIONS%": "".join(sections)}
    page = PAGE
    for key, value in replacements.items():
        page = page.replace(key, value)
    return page


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Atom: rounds compared</title>
<style>
body{font:14px/1.5 -apple-system,Segoe UI,sans-serif;margin:0;background:#0f1419;color:#e6e6e6}
main{max-width:1180px;margin:0 auto;padding:28px 26px 80px}nav{position:sticky;top:0;background:#0f1419ee;padding:10px 26px;border-bottom:1px solid #2a3340;z-index:5;font-size:13px}nav a{color:#9fb3c8;margin-right:16px;text-decoration:none}
h1{font-size:28px;margin:8px 0 4px}h2{margin-top:52px;border-top:1px solid #2a3340;padding-top:22px;font-size:21px}h3{margin:26px 0 8px;color:#9fb3c8;font-size:15px}h4{margin:20px 0 6px;color:#cbd5df;font-size:13px}
.muted{color:#8b98a5}.good{color:#4cc38a}.bad{color:#ff7757}small{font-size:11px;color:#8b98a5;margin-left:6px}small.good{color:#4cc38a}small.bad{color:#ff7757}
table{border-collapse:collapse;width:100%;margin:8px 0 16px;font-size:12.5px}th{text-align:left;color:#9fb3c8;font-weight:600;border-bottom:1px solid #2a3340;padding:6px 8px}td{border-bottom:1px solid #1d2530;padding:5px 8px;vertical-align:top}tr:hover td{background:#151c25}
.kpi td:first-child{color:#9fb3c8}.chip{padding:1px 8px;border-radius:10px;color:#0f1419;font-size:11.5px;font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:14px;margin-bottom:14px}.card{background:#151c25;border:1px solid #2a3340;border-radius:10px;padding:14px 18px}
.kpi h3{margin:0 0 6px;color:#fff;font-size:17px}.big{font-size:24px;font-weight:700;margin:4px 0}.big small{font-size:12px;font-weight:400}.mini{font-size:12px;color:#9fb3c8;margin-top:8px}
.tag{font-size:11px;padding:1px 8px;border-radius:10px;margin-left:8px}.tag.ok{background:#1f4d38;color:#4cc38a}.tag.ko{background:#4d2a1f;color:#ff7757}
.legend{display:flex;flex-wrap:wrap;gap:14px;margin:4px 0 14px;font-size:12px;color:#9fb3c8}.legend i{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:5px;vertical-align:-1px}
.donuts{display:flex;flex-wrap:wrap;gap:24px}.donutbox{text-align:center}.donutbox b{display:block;margin-top:4px}
.flow{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0}.box{background:#151c25;border:1px solid #2a3340;border-radius:8px;padding:10px 12px;min-width:150px;flex:1;font-size:12.5px}.box b{display:block;color:#fff}.arrow{align-self:center;color:#8b98a5}
.warn{background:#4d3a1f;color:#e5c07b;border-radius:6px;padding:6px 10px;margin:6px 0;font-size:12px}.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(480px,1fr));gap:18px}table.heat td{text-align:right;font-variant-numeric:tabular-nums}table.heat td:first-child{text-align:left;background:none}.mac{border-color:#7aa2ff}.gpu{border-color:#4cc38a}.claude{border-color:#ff7757}code{background:#1d2530;padding:1px 5px;border-radius:4px}ol li{margin:6px 0}
</style></head><body>
<nav><a href="#kpi">Summary</a><a href="#improve-now">Did it improve?</a><a href="#time">Time</a><a href="#cost">Cost and tokens</a><a href="#images">Images</a><a href="#critic">Critic</a><a href="#server">GPU node</a><a href="#stats">Statistics</a><a href="#repairs">Repairs</a><a href="#detail">Detail</a><a href="#improve">Improve</a></nav>
<main>
<h1>Atom: rounds compared</h1><p class="muted">Generated %GENERATED% from what each production leaves on disk (records, agent envelopes, Skill events, review report). Hover a bar for its numbers.</p>
<h2 id="kpi">1. Summary</h2><div class="cards">%CARDS%</div>%EFFICIENCY%
<div class="flow"><div class="box mac"><b>atom CLI + Coordinator (Mac)</b>14 Lines, each a list of Stages; a Stage is done by an agent, a Skill or a person.</div><div class="arrow">→</div>
<div class="box claude"><b>agent = <code>claude -p</code></b>director and extraction; Skills also call it as image judge and video critic.</div><div class="arrow">→</div>
<div class="box mac"><b>Skills (Python, Mac)</b>storyboard, voice (TTS + Whisper), captions, loudness, music.</div><div class="arrow">→</div>
<div class="box gpu"><b>Atom Server (Windows, RTX 5060)</b>port 9077: image model (stable-diffusion.cpp) and HyperFrames render (WebGL + NVENC).</div></div>

<h2 id="improve-now">1b. Did it improve?</h2>%IMPROVE%
<h2 id="time">2. Where the time goes</h2><h3>Work time by who does it (seconds)</h3>%TIME%<h3>Seconds by stage (stages of 5 s or more)</h3>%STAGES%
<h2 id="cost">3. Cost and tokens</h3><h3>Where the money goes</h3>%DONUTS%<h3>Tokens of every call of <code>claude</code> (input, cache created, cache read, output)</h3>%TOKENS%<h3>Cost of every call of an image judge (USD)</h3>%JUDGE%
<h2 id="images">4. Images</h2>%IMAGES%
<h2 id="critic">5. Video critic</h2>%CRITIC%
<h2 id="server">6. GPU node: what it does and what it does not</h2><p class="muted">Four kinds of work go to the node: the pictures (<code>assets.produce</code>), the scene previews (<code>scenes.build</code>), the draft that evaluates the composition (<code>motion.design</code>) and the master render (<code>video.render</code>), because the set of definitions asks for <code>remote.gpu</code>. Rounds made before CLI 0.5.72 only recorded the pictures and the master render, so the other two renders show no node time here even though the node did them. A time here is what the Skill measured as the node working; a render that a stage reports as 160 s has 105 s of it on the node and the rest is upload and download.</p><h3>Seconds that the node worked, against the rest of the work</h3>%GPUCHART%<h3>Stage by stage: what ran on the node</h3>%GPUTABLE%<h3>Health of the GPU while the pictures were drawn</h3>%GPUHEALTH%<h3>Render round trip</h3>%SERVER%
<h2 id="stats">7. Statistics</h2><h3>Why claude is called</h3>%CALLS%<h3>Distributions</h3>%STATS%
<h2 id="repairs">8. Automatic repairs (a rule failed a Line and it was made again)</h2><ul>%REPAIRS%</ul>
<h2 id="detail">9. Detail by round</h2>%SECTIONS%
<h2 id="improve">10. What would improve it most</h2><ol>
<li><b>Lean <code>claude -p</code></b> (system prompt of the Stage, no unused tools, no settings): measured x10 fewer tokens on a trivial call and -34 % USD on the image judge. The agents re-read 23-25 k tokens of Claude Code context at every turn.</li>
<li><b>Fewer turns per agent</b>: inputs in the prompt and the answer as structured output, one turn instead of 5 to 9.</li>
<li><b>Images are the largest block of work time</b> (see the charts): the GPU node draws one picture at a time; a premium picture takes 93 s at 16 steps and 156 s at 28.</li>
<li><b>Repairs</b>: every automatic repair of a Line costs a full run of it; the checks that run before (voice length, subjects with writing) are cheaper than the repair.</li>
<li><b>Gates</b>: six approvals per production; an auto-approve policy when every criterion passes would let a production run unattended.</li></ol>
</main></body></html>"""


def main(arguments: list[str]) -> int:
    if len(arguments) < 2:
        print(__doc__)
        return 2
    output, productions = Path(arguments[0]), [Path(item).expanduser().resolve() for item in arguments[1:]]
    for production in productions:
        if not (production / "records").is_dir():
            print(f"{production} is not a production")
            return 2
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build([load(item) for item in productions]), encoding="utf-8")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
