#!/usr/bin/env python3
"""Run the short-video Factory from its input to the approved video, with the real Skills and a real agent.

  python3 scripts/short_video_run.py --source faceless --work <directory>
  python3 scripts/short_video_run.py --source talking-head --recording <video> --work <directory>

The agent Stages call `claude -p`. The three human decisions are recorded by this script when --auto-approve is given, which
stands for the person in a test run; without it the run stops at the first decision and can be resumed with the same --work.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from factory_core.artifacts import FileArtifactStore  # noqa: E402
from factory_core.coordinator import Executors  # noqa: E402
from factory_core.definitions import Snapshot, load_definitions  # noqa: E402
from factory_core.executors.agent import ClaudeCodeCli, HeadlessAgentExecutor  # noqa: E402
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions  # noqa: E402
from factory_core.gates import FileHumanGate  # noqa: E402
from factory_core.production import Production  # noqa: E402
from factory_core.recipe import load_recipe  # noqa: E402
from factory_core.records import RecordStore  # noqa: E402

DEFINITIONS = ROOT / "definitions-short-video"
FACTORY = DEFINITIONS / "factories" / "media"
PROFILE = {
    "schema": "1",
    "brand": {"background": "#14213D", "text": "#FFFFFF", "accent": "#E63946", "voice": "Plain, direct and warm. Short sentences. No hype and no jargon."},
    "format": {"width": 1080, "height": 1920, "fps": 30, "max_overlay_characters": 48},
}
BRIEF = {"topic": "Why a short video should say one thing only", "audience": "Small business owners who want to try short video", "goal": "Convince them to plan each video around a single idea", "tone": "friendly and practical"}


def login_identity() -> dict[str, str]:
    """The agent CLI finds its login in the keychain of the user, which it looks up by user name. No secret is passed."""
    return {name: os.environ[name] for name in ("USER", "LOGNAME") if name in os.environ}


class Clock:
    def now_unix_nano(self) -> int:
        return time.time_ns()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=("faceless", "talking-head"), required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--brief", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--auto-approve", action="store_true")
    parser.add_argument("--id", default="short-video-1")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    inputs_dir = work / "inputs"
    inputs_dir.mkdir(exist_ok=True)
    profile = args.profile or inputs_dir / "profile.json"
    if not args.profile:
        profile.write_text(json.dumps(PROFILE, indent=2), encoding="utf-8")
    if args.source == "faceless":
        brief = args.brief or inputs_dir / "brief.json"
        if not args.brief:
            brief.write_text(json.dumps(BRIEF, indent=2), encoding="utf-8")
        inputs = {"video-brief": brief, "resolved-media-profile": profile}
    else:
        if not args.recording:
            parser.error("--recording is required for talking-head")
        inputs = {"source-recording": args.recording.resolve(), "resolved-media-profile": profile}

    snapshots = {path.stem: load_definitions(DEFINITIONS, "media", path.stem) for path in sorted((FACTORY / "lines").glob("*.yaml"))}
    recipe = load_recipe(FACTORY / "recipes" / "short-video.yaml")
    records, artifacts, gate = RecordStore(work / "records"), FileArtifactStore(work / "store"), FileHumanGate(work / "gates")

    def executors_for(snapshot: Snapshot) -> Executors:
        logic = CommandSkillExecutor(commands_from_definitions(snapshot), artifacts, timeout_seconds=1800)
        return Executors(logic=logic, agent=HeadlessAgentExecutor(ClaudeCodeCli(), artifacts, environment=login_identity()), human=gate)

    production = Production(recipe, snapshots, records, artifacts, executors_for, Clock(), work / "workspaces", keep_workspaces=False)
    if not (records.root / "productions" / f"{args.id}.json").exists():
        plan = production.start(args.id, inputs, {"source": args.source})
        print("plan:", " -> ".join(plan.lines))
    started = time.perf_counter()
    while True:
        status = production.advance(args.id)
        print(f"[{time.perf_counter() - started:5.0f} s] {status.status}", [(state.line, state.status, state.waiting_at) for state in status.lines])
        if status.status != "waiting":
            break
        wanted = production.decisions_wanted(args.id)
        for run_id, stage_id, ref in wanted:
            print(f"  decision wanted: {stage_id} on {ref.artifact_id} ({artifacts.resolve(ref)})")
            if args.auto_approve:
                gate.record(run_id, stage_id, ref, True, "test-operator", "approved by the run script")
        if not args.auto_approve:
            return 2
    if status.status == "done":
        final = next(item for item in sorted((work / "store" / "instances").iterdir()) if item.name.startswith("approved-short-video-"))
        print("approved video:", next((final / "data").iterdir()))
    return 0 if status.status == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
