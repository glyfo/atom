#!/usr/bin/env python3
"""Run the whole Line video-delivery with the real Skills on the real data of a Media Run that already finished.

  python3 scripts/media_delivery_golden.py --run <the .runtime/workspace directory of a finished Media Run>

It prints the outcome of every Stage and compares the package with the one the old runtime made.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from factory_core.artifacts import FileArtifactStore  # noqa: E402
from factory_core.coordinator import Coordinator, Executors  # noqa: E402
from factory_core.definitions import load_definitions  # noqa: E402
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions  # noqa: E402
from factory_core.gates import FileHumanGate  # noqa: E402
from factory_core.records import RecordStore  # noqa: E402


class Clock:
    def now_unix_nano(self) -> int:
        return time.time_ns()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True)
    args = parser.parse_args()
    run = args.run
    snapshot = load_definitions(ROOT / "definitions", "media", "video-delivery")
    with tempfile.TemporaryDirectory() as temporary:
        base = Path(temporary)
        records, artifacts, gate = RecordStore(base / "records"), FileArtifactStore(base / "store"), FileHumanGate(base / "gates")
        logic = CommandSkillExecutor(commands_from_definitions(snapshot), artifacts, timeout_seconds=1800)
        coordinator = Coordinator(snapshot, records, artifacts, Executors(logic=logic, human=gate), Clock(), base / "work", keep_workspaces=False)
        project = run / "project"
        inputs = {
            "video": run / "delivery/video.mp4", "approved-timeline": project, "resolved-media-profile": project / "resolved-media-profile.json",
            "motion-report": project / "review/motion/motion-evaluation.json", "audio-report": project / "review/audio-report.json",
        }
        started = time.perf_counter()
        run_id = coordinator.start(inputs, run_id="golden")
        waiting = coordinator.advance(run_id)
        print("waiting for:", waiting.get("wait_reason"), f"({time.perf_counter() - started:.0f} s)")
        video = artifacts.get(run_id, next(item for item in records.latest_run(run_id)["inputs"] if item.startswith("video-")))
        gate.record(run_id, "video.approve", video, True, "editor", "approved")
        done = coordinator.advance(run_id)
        print("status:", done["status"], f"({time.perf_counter() - started:.0f} s)")
        for stage in snapshot.line.stages:
            print(" ", stage, [item["outcome"] for item in records.attempts(run_id, stage)])
        if done["status"] != "done":
            print(json.dumps(done, indent=2)[:3000])
            return 1
        package = artifacts.resolve(artifacts.get(run_id, next(item for item in (base / "store" / "instances").iterdir() if item.name.startswith("video-package-")).name))
        old = run / "delivery/package"
        print("new package:", sorted(p.name for p in package.iterdir()))
        print("old package:", sorted(p.name for p in old.iterdir()) if old.is_dir() else "(none)")
        print("subtitles:", len((run / "delivery/subtitles.srt").read_text().splitlines()), "lines old,", len((package / "subtitles.srt").read_text().splitlines()), "lines new")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
