#!/usr/bin/env python3
"""Run the delivery slice of the Media Factory on the runtime core with real data, and measure what the core costs.

  python3 scripts/media_slice_experiment.py --run <directory of a finished Media Run>

The slice has four Stages: validate the video, take its still, record an approval, and package it. It uses the real Atom
Skills. The input is the real final video, subtitles and review evidence of a Run that already finished.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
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
from factory_core.trace import build_trace, minimum_problems  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "media_slice"


class Clock:
    def now_unix_nano(self) -> int:
        return time.time_ns()


class Meter:
    """Adds up the time and the bytes of the calls that it wraps."""

    def __init__(self) -> None:
        self.seconds: dict[str, float] = {}
        self.calls: dict[str, int] = {}

    def wrap(self, owner: object, name: str, label: str) -> None:
        original = getattr(owner, name)

        def timed(*args: object, **kwargs: object) -> object:
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                self.seconds[label] = self.seconds.get(label, 0.0) + time.perf_counter() - started
                self.calls[label] = self.calls.get(label, 0) + 1

        setattr(owner, name, timed)


def size_of(path: Path) -> int:
    """The bytes a path takes on disk. A file that is linked from many places is counted once."""
    seen: set[tuple[int, int]] = set()
    total = 0
    for item in ([path] if path.is_file() else path.rglob("*")):
        if item.is_file() and not item.is_symlink():
            stat = item.stat()
            if (stat.st_dev, stat.st_ino) not in seen:
                seen.add((stat.st_dev, stat.st_ino))
                total += stat.st_size
    return total


def direct(run: Path, scratch: Path) -> dict[str, float]:
    """The same three Atom commands run by hand, with no runtime, as the baseline."""
    video, subtitles, review = run / "delivery/video.mp4", run / "delivery/subtitles.srt", run / "project/review"
    commands = {
        "video-validate": ["video-validate", "--input", str(video)],
        "thumbnail-generate": ["thumbnail-generate", "--input", str(video), "--output", str(scratch / "t.png"), "--timestamp", "1.0"],
        "video-package": ["video-package", "--input", str(video), "--subtitles", str(subtitles), "--review-dir", str(review), "--output-dir", str(scratch / "package"), "--human-reviewed"],
    }
    seconds = {}
    for name, arguments in commands.items():
        started = time.perf_counter()
        subprocess.run([sys.executable, str(ROOT / "atom_client.py"), "skill", *arguments], check=True, capture_output=True)
        seconds[name] = time.perf_counter() - started
    return seconds


def run_slice(run: Path, scratch: Path, label: str, store: Path | None = None) -> dict[str, object]:
    snapshot = load_definitions(FIXTURE, "media-slice", "finish-video")
    records, artifacts, gate = RecordStore(scratch / "records"), FileArtifactStore(store or scratch / "store"), FileHumanGate(scratch / "gates")
    logic = CommandSkillExecutor(commands_from_definitions(snapshot), artifacts, timeout_seconds=900)
    meter = Meter()
    meter.wrap(artifacts, "put", "store.put")
    meter.wrap(artifacts, "verify", "store.verify")
    meter.wrap(logic, "execute", "skills")
    meter.wrap(records, "append_run", "records")
    meter.wrap(records, "append_stage_execution", "records")
    meter.wrap(records, "write_attempt", "records")
    coordinator = Coordinator(snapshot, records, artifacts, Executors(logic=logic, human=gate), Clock(), scratch / "work", keep_workspaces=False)
    inputs = {"video": run / "delivery/video.mp4", "subtitles": run / "delivery/subtitles.srt", "review-evidence": run / "project/review"}
    started = time.perf_counter()
    run_id = coordinator.start(inputs, run_id=f"run-{label}")
    after_start = time.perf_counter()
    waiting = coordinator.advance(run_id)
    video = artifacts.get(run_id, next(item for item in records.latest_run(run_id)["inputs"] if item.startswith("video-")))
    gate.record(run_id, "video.approve", video, True, "editor", "approved")
    done = coordinator.advance(run_id)
    total = time.perf_counter() - started
    trace = build_trace(records, artifacts, run_id, list(snapshot.line.stages))
    attempts = {stage: [item["outcome"] for item in records.attempts(run_id, stage)] for stage in snapshot.line.stages}
    return {
        "run": run_id, "waited_for": waiting.get("wait_reason"), "status": done["status"], "attempts": attempts,
        "seconds_total": round(total, 2), "seconds_start_copy_inputs": round(after_start - started, 2),
        "seconds_skills": round(meter.seconds.get("skills", 0), 2), "seconds_store_put": round(meter.seconds.get("store.put", 0), 2),
        "seconds_store_verify": round(meter.seconds.get("store.verify", 0), 2), "seconds_records": round(meter.seconds.get("records", 0), 3),
        "calls": meter.calls, "bytes_inputs": sum(size_of(path) for path in inputs.values()), "bytes_store_now": size_of(store or scratch / "store"),
        "bytes_workspaces": size_of(scratch / "work"),
        "record_files": sum(1 for item in (scratch / "records").rglob("*.json")), "trace_spans": len(trace["resourceSpans"][0]["scopeSpans"][0]["spans"]),
        "trace_problems": minimum_problems(trace),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, required=True, help="the .runtime/workspace directory of a finished Media Run")
    args = parser.parse_args()
    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory() as temporary:
        base = Path(temporary)
        (base / "direct").mkdir()
        results["direct_seconds"] = {key: round(value, 2) for key, value in direct(args.run, base / "direct").items()}
        results["direct_total"] = round(sum(results["direct_seconds"].values()), 2)  # type: ignore[union-attr]
        shared = base / "shared-store"
        for label in ("one", "two"):
            (base / label).mkdir()
            results[f"core_{label}"] = run_slice(args.run, base / label, label, shared)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
