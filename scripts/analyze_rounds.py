#!/usr/bin/env python3
"""A self-contained HTML that compares rounds (productions) of Atom stage by stage: time, cost, tokens, who did the work (Claude CLI, a Skill, a person, the GPU node).

    python3 scripts/analyze_rounds.py OUT.html PRODUCTION_DIR [PRODUCTION_DIR ...]

It reads only what a production leaves on disk (`records/`, `agents/`, the events of the Skills), so rounds can be compared long after they ran.
It never writes in a production."""
from __future__ import annotations

import html
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _cost_report(production: Path) -> dict[str, Any]:
    process = subprocess.run(["atom", "factory", "cost", production.name], capture_output=True, text=True, check=False)
    try:
        return json.loads(process.stdout)
    except ValueError:
        return {"stages": [], "tokens": {}, "total": None}


def _executor_of(attempt: dict[str, Any]) -> tuple[str, str]:
    first = (attempt.get("executors") or [{}])[0]
    kind = {"logic": "Skill (Python on the Mac)", "agent": "Claude CLI (agent)", "human": "Person (gate)"}.get(str(first.get("executor")), str(first.get("executor")))
    return kind, ", ".join(first.get("skills") or [])


def load(production: Path) -> dict[str, Any]:
    """Everything the analysis needs from one production."""
    cost = _cost_report(production)
    rows: list[dict[str, Any]] = []
    spend = {(item["run"], item["stage"], item["attempt"]): item for item in cost.get("stages", [])}
    for attempt_file in sorted(production.glob("records/*/records/attempt/*/*.json")):
        attempt = json.loads(attempt_file.read_text(encoding="utf-8"))
        run, stage = str(attempt["run"]), str(attempt["stage"])
        kind, skills = _executor_of(attempt)
        counted = spend.get((run, stage, attempt["number"]), {})
        seconds = (_time(attempt["ended_at"]) - _time(attempt["started_at"])).total_seconds() if attempt.get("ended_at") and attempt.get("started_at") else 0.0
        rows.append({
            "run": run.split("--", 1)[-1], "stage": stage, "attempt": attempt["number"], "kind": kind, "skills": skills, "outcome": attempt["outcome"], "seconds": seconds,
            "started": attempt.get("started_at", ""), "cost": float((counted.get("cost") or {}).get("amount", 0.0)), "tokens": counted.get("tokens") or {},
            "model": counted.get("agent_model", ""), "from_events": bool(counted.get("cost_from_events")),
        })
    rows.sort(key=lambda row: row["started"])
    envelopes: list[dict[str, Any]] = []
    for response in sorted((production / "agents").glob("*.response.json")):
        try:
            envelope = json.loads(json.loads(response.read_text(encoding="utf-8"))["stdout"])
        except (ValueError, KeyError):
            continue
        prompt = response.with_name(response.name.replace(".response.json", ".prompt.txt"))
        usage = envelope.get("usage") or {}
        envelopes.append({
            "call": response.name.replace(".response.json", "").split("--", 1)[-1], "turns": envelope.get("num_turns"), "seconds": round((envelope.get("duration_ms") or 0) / 1000, 1),
            "cost": float(envelope.get("total_cost_usd") or 0.0), "input": int(usage.get("input_tokens") or 0), "cache_creation": int(usage.get("cache_creation_input_tokens") or 0),
            "cache_read": int(usage.get("cache_read_input_tokens") or 0), "output": int(usage.get("output_tokens") or 0), "thinking": int((usage.get("output_tokens_details") or {}).get("thinking_tokens") or 0),
            "model": ", ".join((envelope.get("modelUsage") or {}).keys()), "prompt_words": len(prompt.read_text(encoding="utf-8").split()) if prompt.is_file() else 0,
        })
    calls: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    server: list[dict[str, Any]] = []
    for events_file in sorted(production.glob("records/*/events/*/*.json")):
        for event in json.loads(events_file.read_text(encoding="utf-8")):
            attributes = event.get("attributes", {})
            if event["name"] == "claude.call":
                calls.append(attributes)
            elif event["name"] == "image.attempt":
                images.append(attributes)
            elif event["name"] == "render.provider":
                server.append(attributes)
    critique: dict[str, Any] = {}
    for found in sorted(production.glob("store/instances/review-report-*/data/**/critique.json")):
        try:
            critique = json.loads(found.read_text(encoding="utf-8"))
        except ValueError:
            pass
    report = production.joinpath("trace.json").is_file()
    waited = 0.0
    process = subprocess.run(["atom", "factory", "report", production.name], capture_output=True, text=True, check=False)
    try:
        waited = float(json.loads(process.stdout)["productions"][0].get("human_wait_seconds") or 0.0)
    except (ValueError, KeyError, IndexError):
        pass
    return {"critique": critique, "waited": waited, "id": production.name, "rows": rows, "cost": cost, "envelopes": envelopes, "calls": calls, "images": images, "server": server, "trace": report}


def _money(value: float) -> str:
    return f"{value:.3f}"


def _minutes(seconds: float) -> str:
    return f"{seconds / 60:.1f} min" if seconds >= 90 else f"{seconds:.0f} s"


def _table(headers: list[str], body: list[list[Any]], cls: str = "") -> str:
    head = "".join(f"<th>{html.escape(str(item))}</th>" for item in headers)
    lines = "".join("<tr>" + "".join(f"<td>{item if ('<span' in str(item) or str(item).startswith('<')) else html.escape(str(item))}</td>" for item in row) + "</tr>" for row in body)
    return f"<table class='{cls}'><thead><tr>{head}</tr></thead><tbody>{lines}</tbody></table>"


def _bar(value: float, maximum: float, colour: str = "#ff7757") -> str:
    width = 0 if maximum <= 0 else max(1, round(100 * value / maximum))
    return f"<span class='bar'><i style='width:{width}%;background:{colour}'></i></span>"


COLOURS = {"Claude CLI (agent)": "#7aa2ff", "Skill (Python on the Mac)": "#ff7757", "Person (gate)": "#999"}


def summary(production: dict[str, Any]) -> dict[str, Any]:
    rows = [row for row in production["rows"] if row["kind"] != "Person (gate)"]
    total_cost = float(((production["cost"].get("total") or {}).get("amount")) or 0.0)
    agent = sum(row["cost"] for row in rows if row["kind"] == "Claude CLI (agent)")
    judge = sum(float(call.get("cost_usd") or 0.0) for call in production["calls"])
    tokens = production["cost"].get("tokens") or {}
    waited = float(production.get("waited") or 0.0)
    return {"work": sum(row["seconds"] for row in rows), "waited": waited, "cost": total_cost, "agent_cost": agent, "judge_cost": judge, "tokens_in": tokens.get("input", 0), "tokens_out": tokens.get("output", 0),
            "failed": sum(1 for row in production["rows"] if row["outcome"] != "accepted"), "pictures": len(production["images"]), "remade": sum(1 for item in production["images"] if item.get("defects") not in ("none", None)),
            "claude_calls": len(production["envelopes"]) + len(production["calls"])}


def build(productions: list[dict[str, Any]]) -> str:
    sums = [summary(item) for item in productions]
    head = ["", *[item["id"] for item in productions]]
    kpi = _table(head, [
        ["Work time (without waiting for people)", *[_minutes(item["work"]) for item in sums]],
        ["Waiting at gates (a person approves)", *[_minutes(item["waited"]) for item in sums]],
        ["Cost USD (everything counted)", *[_money(item["cost"]) for item in sums]],
        ["… of which agents (director, extraction)", *[_money(item["agent_cost"]) for item in sums]],
        ["… of which Skill calls of Claude (image judge)", *[_money(item["judge_cost"]) for item in sums]],
        ["Tokens in (cache counted)", *[f"{item['tokens_in']:,}" for item in sums]],
        ["Tokens out", *[f"{item['tokens_out']:,}" for item in sums]],
        ["Calls of the `claude` CLI", *[item["claude_calls"] for item in sums]],
        ["Attempts that did not pass", *[item["failed"] for item in sums]],
        ["Pictures generated (attempts) / made again", *[f"{item['pictures']} / {item['remade']}" for item in sums]],
    ], "kpi")
    sections = []
    for production, total in zip(productions, sums):
        rows = production["rows"]
        longest = max([row["seconds"] for row in rows if row["kind"] != "Person (gate)"] or [1])
        biggest = max([row["cost"] for row in rows] or [0.0001])
        body = []
        for row in rows:
            colour = COLOURS.get(row["kind"], "#999")
            body.append([row["run"], row["stage"], f"<span class='chip' style='background:{colour}'>{html.escape(row['kind'])}</span>", row["skills"], row["attempt"], row["outcome"],
                         f"{row['seconds']:.0f} s " + (_bar(row["seconds"], longest, colour) if row["kind"] != "Person (gate)" else ""), _money(row["cost"]) + (" *" if row["from_events"] else "") + " " + _bar(row["cost"], biggest, "#4cc38a"),
                         f"{row['tokens'].get('input', 0):,} / {row['tokens'].get('output', 0):,}" if row["tokens"] else "–"])
        stage_table = _table(["Line", "Stage", "Who works", "Skills", "Try", "Outcome", "Seconds", "USD", "Tokens in / out"], body, "stages")
        envelopes = _table(["Call of the agent", "Model", "Turns", "Prompt words", "Seconds", "Input", "Cache created", "Cache read", "Output (thinking)", "USD"],
                           [[item["call"], item["model"], item["turns"], item["prompt_words"], item["seconds"], item["input"], f"{item['cache_creation']:,}", f"{item['cache_read']:,}", f"{item['output']:,} ({item['thinking']:,})", _money(item["cost"])]
                            for item in production["envelopes"]], "calls")
        judge = _table(["Purpose", "Scene", "Try", "Model", "Seconds", "Input", "Cache created", "Cache read", "Output", "USD", "Answered"],
                       [[call.get("purpose"), call.get("scene"), call.get("attempt"), call.get("model"), call.get("seconds"), call.get("tokens_input"), call.get("tokens_cache_creation"), call.get("tokens_cache_read"),
                         call.get("tokens_output"), _money(float(call.get("cost_usd") or 0)), "yes" if call.get("answered", True) else "no"] for call in production["calls"]], "calls")
        pictures = _table(["Scene", "Try", "Seconds on the GPU node", "Defects", "Judge"], [[item.get("scene"), item.get("attempt"), round(float(item.get("elapsed_ms", 0)) / 1000), item.get("defects"), item.get("vision")] for item in production["images"]], "calls")
        render = _table(["Provider", "Why", "Server seconds", "Total seconds", "Project up (MB)", "Video down (MB)", "GPU"],
                        [[item.get("provider"), item.get("reason"), round(float(item.get("render_elapsed_ms", 0)) / 1000), round(float(item.get("elapsed_ms", 0)) / 1000), round(float(item.get("project_bytes", 0)) / 1e6, 1),
                          round(float(item.get("video_bytes", 0)) / 1e6, 1), str(item.get("gpu", ""))[:90]] for item in production["server"]], "calls")
        critique = production.get("critique") or {}
        critic = ""
        if critique:
            critic = ("<h3>Video critic (reads contact sheets of the finished video; advisory)</h3><p class='muted'>" + html.escape(str(critique.get("summary", ""))) + f" Scores (1-5): {html.escape(json.dumps(critique.get('scores', {})))}. Cost USD {_money(float(critique.get('cost_usd') or 0))}.</p>"
                      + _table(["Second", "Kind", "Severity", "What is wrong"], [[item["second"], item["kind"], item["severity"], item["note"]] for item in critique.get("findings", [])], "calls"))
        sections.append(f"<section><h2>{html.escape(production['id'])}</h2><p class='muted'>Work {_minutes(total['work'])}, cost USD {_money(total['cost'])}. "
                        "* = the cost of an attempt that did not report it, recovered from the calls of `claude` it made.</p>"
                        f"<h3>Stage by stage</h3>{stage_table}<h3>Agents (one `claude -p` each)</h3>{envelopes}"
                        f"{critic}<h3>Calls of `claude -p` made by Skills (image judge)</h3>{judge or ''}<h3>Image model on the GPU node</h3>{pictures}<h3>Video render on the GPU node</h3>{render}</section>")
    return PAGE.replace("%KPI%", kpi).replace("%SECTIONS%", "".join(sections)).replace("%GENERATED%", datetime.now().strftime("%Y-%m-%d %H:%M"))


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Atom: rounds compared</title>
<style>
body{font:14px/1.5 -apple-system,Segoe UI,sans-serif;margin:0;background:#0f1419;color:#e6e6e6}
main{max-width:1280px;margin:0 auto;padding:32px 28px 80px}
h1{font-size:28px;margin:0 0 6px}h2{margin-top:48px;border-top:1px solid #2a3340;padding-top:24px}h3{margin:26px 0 8px;color:#9fb3c8}
.muted{color:#8b98a5}table{border-collapse:collapse;width:100%;margin:8px 0 16px;font-size:12.5px}
th{text-align:left;color:#9fb3c8;font-weight:600;border-bottom:1px solid #2a3340;padding:6px 8px;white-space:nowrap}
td{border-bottom:1px solid #1d2530;padding:5px 8px;vertical-align:top}tr:hover td{background:#151c25}
.kpi td:first-child{color:#9fb3c8}.chip{padding:1px 8px;border-radius:10px;color:#0f1419;font-size:11.5px;font-weight:600;white-space:nowrap}
.bar{display:inline-block;width:90px;height:7px;background:#1d2530;border-radius:4px;vertical-align:middle;margin-left:6px}.bar i{display:block;height:100%;border-radius:4px}
.card{background:#151c25;border:1px solid #2a3340;border-radius:10px;padding:16px 20px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:14px}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:stretch;margin:14px 0}.box{background:#151c25;border:1px solid #2a3340;border-radius:8px;padding:10px 12px;min-width:150px;flex:1}
.box b{display:block;color:#fff}.arrow{align-self:center;color:#8b98a5}.mac{border-color:#7aa2ff}.gpu{border-color:#4cc38a}.claude{border-color:#ff7757}
code{background:#1d2530;padding:1px 5px;border-radius:4px}.good{color:#4cc38a}.bad{color:#ff7757}
</style></head><body><main>
<h1>Atom: rounds compared, stage by stage</h1><p class="muted">Generated %GENERATED% from what each production leaves on disk (records, agent envelopes, Skill events).</p>

<h2>1. How a production runs</h2>
<div class="flow">
<div class="box mac"><b>atom CLI (Mac)</b>`atom factory produce / decide`. Starts a Production of one Factory and writes records and a trace.</div><div class="arrow">→</div>
<div class="box mac"><b>Coordinator (Core, generic)</b>Runs 14 Lines in order of their artifacts. Each Line is a list of Stages. A failed Run is final: a new Run is made by the adapter.</div><div class="arrow">→</div>
<div class="box mac"><b>Stage</b>One of three executors: an <b>agent</b>, a <b>Skill</b> (Python) or a <b>person</b> at a gate. Its criteria decide if the attempt is accepted.</div>
</div>
<div class="flow">
<div class="box claude"><b>Agent = <code>claude -p</code></b>One process per Stage: director (treatment.design), extraction. It reads inputs and writes its answer with tools (Read, Write) over several turns. Tokens and cost come from the JSON envelope.</div>
<div class="box mac"><b>Skill = Python on the Mac</b>Storyboard checks, scene planning with the real voice (TTS + Whisper, local), captions, loudness, music, captions burn. Some Skills also call <code>claude -p</code> (the image judge).</div>
<div class="box gpu"><b>Atom Server (Windows, RTX 5060)</b>HTTP API on port 9077. Image model (stable-diffusion.cpp, 1280×1920, 16 steps, ~93 s a picture), HyperFrames render with WebGL and NVENC (<code>remote.gpu</code>), the project goes up (≈18 MB) and the video comes down (≈53 MB). Its local text models are not used by the Lines.</div>
</div>
<h3>Rounds</h3>%KPI%

<h2>2. Where the time and the tokens go</h2>
<div class="grid">
<div class="card"><b>The cost of context, measured</b> (same prompt, <code>claude -p</code>, today). A call of one word costs 24 k tokens by default: Claude Code sends its own system prompt, 20+ tool definitions, skills and settings every time.
<table><thead><tr><th>Configuration</th><th>Tokens (create + read)</th><th>USD</th></tr></thead><tbody>
<tr><td>default</td><td>24,181</td><td>0.0480</td></tr>
<tr><td><code>--strict-mcp-config --disable-slash-commands --setting-sources ""</code></td><td>22,796</td><td>0.0385</td></tr>
<tr><td>… plus <code>--tools ""</code></td><td>3,138</td><td>0.0201</td></tr>
<tr><td>… plus <code>--system-prompt "…"</code></td><td class="good">575</td><td class="good">0.0047</td></tr></tbody></table></div>
<div class="card"><b>The same for the image judge</b> (reads one 1280×1920 picture with <code>Read</code>).
<table><thead><tr><th>Configuration</th><th>Tokens</th><th>USD</th></tr></thead><tbody>
<tr><td>as in the Lines now</td><td>54,960</td><td>0.0700</td></tr>
<tr><td><code>--tools "Read" --system-prompt … --setting-sources ""</code></td><td class="good">6,918</td><td class="good">0.0460</td></tr></tbody></table>
<p class="muted">What is left is mostly the picture (the first call of the lean run created about 5 k tokens of cache with it): it can be sent smaller.</p></div>
</div>

<h2>3. What would improve it most</h2>
<div class="card"><ol>
<li><b>Lean <code>claude -p</code> for every call</b> (system prompt of the Stage instead of Claude Code's, no unused tools, no settings, no slash commands). The agents spend 130–205 k tokens per call, most of it Claude Code's own context re-read at every turn (about 23-25 k tokens a turn). Measured: ×10 fewer tokens on a trivial call, −34 % USD and −87 % tokens on the judge. It lives in the adapter (a subclass of the CLI wrapper), not in Core.</li>
<li><b>Fewer turns per agent.</b> The director takes 9 turns and the extraction 5, each turn re-reading the whole context from cache. Giving the inputs in the prompt and asking for the structured answer directly (no Read/Write turns) makes it one turn.</li>
<li><b>Judge with smaller pictures and one call per scene</b> (the technical judge and the message judge are one call already; the pair judge is a second one). A 640×960 copy keeps all that the judge looks at.</li>
<li><b>Images are 45 % of the work time</b> (≈93 s a picture on the node). The node does one at a time: pictures of different scenes are independent and the image runtime could be asked for several while the judge reads the previous one (pipeline the judge and the next picture).</li>
<li><b>Server round trip of the render</b>: 18 MB up and 53 MB down for a 35 s video; the render itself is ≈105 s of ≈118 s. The rest is transfer: send only the changed assets, or compress the video on the node before download.</li>
<li><b>People at gates</b>: six approvals per production. They were 251 s in a round without sleep: not a cost, but each one is a place where a production can wait for hours. A gate policy (auto-approve when every criterion passed) would make a production run unattended.</li></ol></div>

%SECTIONS%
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
