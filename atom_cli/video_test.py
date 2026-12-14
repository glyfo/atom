"""`atom test video`: make the smallest video that each Wan model can make on the node, and check it, to know whether video generation works at all.

Text-to-video and image-to-video each get one request at the smallest size that the node accepts, a few frames and a few steps. This is a check of the
pipeline (the models, the runtime and the GPU memory), not of the quality. A failure keeps the error of the node, which says whether the model is not
installed, the memory is short or the runtime failed.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from atom_capabilities.atom_server import AtomClient, AtomClientError, generate_image, generate_video

SIZE = 256  # the smallest side that the node accepts
FRAMES = 9
FPS = 8
STEPS = 4
MINIMUM_CONTRAST = 15


def probe_stream(path: Path) -> dict[str, Any]:
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries", "stream=codec_name,width,height,nb_read_frames", "-of", "json", str(path)], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise AtomClientError(f"ffprobe cannot read the video: {done.stderr.strip()[:300]}")
    streams = json.loads(done.stdout).get("streams") or []
    if not streams:
        raise AtomClientError("the file has no video stream")
    return streams[0]


def contrast(path: Path, at_seconds: float) -> float | None:
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-ss", f"{at_seconds:.2f}", "-i", str(path), "-frames:v", "1", "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-"], capture_output=True, text=True, check=False)
    low, high = (re.search(rf"lavfi.signalstats.{name}=(\d+)", done.stdout) for name in ("YLOW", "YHIGH"))
    return float(high.group(1)) - float(low.group(1)) if low and high else None


def check_video(path: Path) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    add("file", path.is_file() and path.stat().st_size > 200, f"{path.stat().st_size if path.is_file() else 0} bytes")
    if not checks[0]["passed"]:
        return checks
    stream = probe_stream(path)
    add("size", (int(stream.get("width", 0)), int(stream.get("height", 0))) == (SIZE, SIZE), f"{stream.get('width')}x{stream.get('height')}, expected {SIZE}x{SIZE}")
    frames = int(stream.get("nb_read_frames") or 0)
    add("frames", abs(frames - FRAMES) <= 1, f"{frames} frames, expected {FRAMES}")
    seen = contrast(path, (FRAMES / FPS) / 2)
    add("frame is not blank", seen is not None and seen >= MINIMUM_CONTRAST, "unreadable" if seen is None else f"contrast {seen:.0f}")
    return checks


class GpuWatch:
    """The peak of GPU memory and use while one request runs, from the node's own telemetry."""

    def __init__(self, client: AtomClient) -> None:
        self.client, self.stop, self.memory, self.use, self.total = client, threading.Event(), 0, 0, 0
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                gpu = self.client.require("GET", "/system").get("gpu", {})
                self.total = int(gpu.get("memory_total_mb") or self.total)
                self.memory = max(self.memory, int(gpu.get("memory_used_mb") or 0))
                self.use = max(self.use, int(gpu.get("utilization_gpu_percent") or 0))
            except (AtomClientError, ValueError):
                pass
            self.stop.wait(1.0)

    def __enter__(self) -> "GpuWatch":
        self.thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop.set()
        self.thread.join(timeout=5)


def run_video_test(client: AtomClient, output_dir: Path, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise AtomClientError(f"{tool} is needed to check the video. Install it with: brew install ffmpeg")
    say = progress or (lambda _message: None)
    run_dir = output_dir.expanduser().resolve() / "video-test"
    run_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    readiness = client.require("GET", "/video/status")
    tasks = readiness.get("tasks", {}) if isinstance(readiness, dict) else {}
    results: list[dict[str, Any]] = []

    def attempt(name: str, task: str, make: Callable[[], dict[str, Any]], output: Path) -> None:
        entry: dict[str, Any] = {"capability": name, "task": task, "node_says": tasks.get(task, "unknown"), "size": f"{SIZE}x{SIZE}", "frames": FRAMES, "steps": STEPS}
        say(f"Generating {FRAMES} frames of {SIZE}x{SIZE} video: {name} (the node says: {entry['node_says']})")
        begun = time.monotonic()
        with GpuWatch(client) as watch:
            try:
                made = make()
                entry["profile"] = made.get("profile")
                entry["checks"] = check_video(Path(made["file"]))
                entry["result"] = "passed" if all(check["passed"] for check in entry["checks"]) else "failed"
            except AtomClientError as error:
                entry.update(result="failed", error=str(error))
        entry.update(seconds=round(time.monotonic() - begun, 1), gpu_memory_peak_mb=watch.memory, gpu_memory_total_mb=watch.total, gpu_use_peak_percent=watch.use)
        say(f"{name}: {entry['result']} in {entry['seconds']} s")
        results.append(entry)

    still = run_dir / "start-image.png"
    attempt("text-to-video", "text_to_video", lambda: generate_video(client, "a red ball rolling across a wooden floor", run_dir / "text-to-video.webm", SIZE, SIZE, FRAMES, FPS, STEPS, announce=False), run_dir / "text-to-video.webm")

    def image_to_video() -> dict[str, Any]:
        generate_image(client, "a red ball on a wooden floor, studio light", still, SIZE, SIZE, 4)
        return generate_video(client, "the red ball starts to roll", run_dir / "image-to-video.webm", SIZE, SIZE, FRAMES, FPS, STEPS, announce=False, input_image=still)

    attempt("image-to-video", "image_to_video", image_to_video, run_dir / "image-to-video.webm")
    report = {"schema": "atom.test.video/v1", "result": "passed" if all(item["result"] == "passed" for item in results) else "failed", "tests": results, "elapsed_seconds": round(time.monotonic() - started, 1)}
    (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["report_file"] = str(run_dir / "report.json")
    return report


def summary(report: dict[str, Any]) -> str:
    lines = [f"Video test {report['result']} in {report['elapsed_seconds']} s ({SIZE}x{SIZE}, {FRAMES} frames, {STEPS} steps: the smallest video, to check the pipeline)."]
    for item in report["tests"]:
        lines.append(f"{item['capability']}: {item['result']} · {item['seconds']} s · GPU memory peak {item['gpu_memory_peak_mb']} of {item['gpu_memory_total_mb']} MB · GPU use peak {item['gpu_use_peak_percent']}%")
        if item.get("error"):
            lines.append(f"  error: {item['error']}")
        for check in item.get("checks", []):
            lines.append(f"  {'passed' if check['passed'] else 'FAILED'}  {check['check']}: {check['detail']}")
    lines.append(f"Report: {report['report_file']}")
    return "\n".join(lines)

