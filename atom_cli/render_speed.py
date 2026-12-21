"""`atom test render-speed`: how long the node takes to render a real project with each number of workers and each way of capturing, and whether the video that it makes is the same.

The render of a 35 s video takes about 100 s with one browser page capturing at about 10 frames a second while the GPU is almost idle: the work is not the GPU's. This runs the same
project (a copy of the timeline of a production, which is never written) with 1, 2, 4... workers and with the two ways of capturing, one after another, and says for each one the seconds, the
speed in frames a second, what the GPU did, and whether the video has the duration of the first one, no blank frame and the same picture where it is looked at."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from atom_capabilities.atom_server import AtomClientError, client_for, remote_hyperframes_render
from atom_media.frames import blank_runs
from atom_media.hyperframes import build_hyperframes_project
from atom_media.tools import duration_of

Render = Callable[..., dict[str, Any]]
FRACTIONS = (0.17, 0.5, 0.83)  # where two videos are compared: a share of their length


def newest_timeline(productions: Path) -> Path | None:
    """The `project` of the approved timeline of the newest production that has one."""
    found = sorted(productions.glob("*/store/instances/approved-timeline-*/data/project"), key=lambda path: path.stat().st_mtime)
    return found[-1] if found else None


def _gray(video: Path, second: float) -> bytes:
    process = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(video), "-frames:v", "1", "-vf", "scale=108:192,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=False)
    return process.stdout


def difference(first: Path, second: Path) -> float:
    """The mean difference (0 to 255) between the frames of two videos at the places that are compared."""
    total, count = 0.0, 0
    length = duration_of(first)
    for second_at in (round(length * fraction, 2) for fraction in FRACTIONS):
        left, right = _gray(first, second_at), _gray(second, second_at)
        if left and len(left) == len(right):
            total += sum(abs(a - b) for a, b in zip(left, right)) / len(left)
            count += 1
    return round(total / count, 2) if count else 255.0


def run_render_speed(project: Path, output_dir: Path, workers: list[int], captures: list[str], quality: str = "high", render: Render = remote_hyperframes_render,
                     progress: Callable[[str], None] | None = None, max_seconds: int = 900) -> dict[str, Any]:
    say = progress or (lambda message: None)
    started = time.monotonic()
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        cpu_count = (client_for(None).require("GET", "/system") or {}).get("cpu_count")
    except AtomClientError:
        cpu_count = None
    work = Path(tempfile.mkdtemp(prefix="atom-render-speed-"))
    try:
        bundle = work / "project"
        shutil.copytree(project, bundle, symlinks=True)  # a copy: the render builds its own folder inside the project, and a production is never written
        results: list[dict[str, Any]] = []
        baseline: Path | None = None
        for capture in captures:
            for count in workers:
                if capture == "fast" and results and any(item["capture"] == "fast" and item["result"] == "failed" for item in results):
                    continue  # the fast route failed once: the other counts would fail the same way
                label = f"{count} worker{'s' if count != 1 else ''}, {capture} capture"
                say(f"Rendering with {label}...")
                shutil.rmtree(bundle / "hyperframes-project", ignore_errors=True)
                target = output_dir / f"render-{capture}-{count}.mp4"
                entry: dict[str, Any] = {"workers": count, "capture": capture, "label": label}
                moment = time.monotonic()
                try:
                    info = render(build_hyperframes_project(bundle), target, "remote.gpu", fps=30, quality=quality, max_render_ms=max_seconds * 1000, workers=count, capture=capture)
                except (AtomClientError, OSError, RuntimeError) as error:
                    entry.update({"result": "failed", "error": str(error)[:400], "wall_seconds": round(time.monotonic() - moment, 1)})
                    say(f"  failed: {entry['error'][:160]}")
                    results.append(entry)
                    continue
                entry["wall_seconds"] = round(time.monotonic() - moment, 1)
                node_ms = info.get("render_elapsed_ms")
                entry["node_seconds"] = round(float(node_ms) / 1000, 1) if node_ms else None
                execution = info.get("execution") or {}
                entry["used"] = {key: execution.get(key) for key in ("workers", "capture_mode_requested", "cpu_count") if execution.get(key) is not None}
                gpu = execution.get("gpu_metrics") or {}
                entry["gpu"] = {key: gpu[key] for key in ("peak_temperature_c", "mean_sm_clock_mhz", "max_power_w", "peak_utilization_gpu_percent", "throttle_reasons_seen") if gpu.get(key) is not None}
                seconds = duration_of(target)
                entry["video_seconds"] = round(seconds, 2)
                entry["frames_per_second"] = round(seconds * 30 / entry["node_seconds"], 1) if entry["node_seconds"] else None
                entry["blank_frames"] = len(blank_runs(target))
                if baseline is None:
                    baseline = target
                    entry["difference_from_first"] = 0.0
                else:
                    entry["difference_from_first"] = difference(baseline, target)
                same = abs(seconds - results[0].get("video_seconds", seconds)) < 0.15 if results and results[0].get("video_seconds") else True
                entry["result"] = "passed" if entry["blank_frames"] == 0 and same and entry["difference_from_first"] < 6.0 else "suspect"
                results.append(entry)
                say(f"  {entry['node_seconds']} s on the node ({entry['frames_per_second']} frames a second), {entry['result']}")
        first = next((item for item in results if item.get("node_seconds")), None)
        for item in results:
            if first and item.get("node_seconds"):
                item["speedup"] = round(first["node_seconds"] / item["node_seconds"], 2)
        report = {"schema": "atom.test.render-speed/v1", "project": str(project), "quality": quality, "cpu_count": cpu_count, "results": results, "elapsed_seconds": round(time.monotonic() - started, 1)}
        (output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["report_file"] = str(output_dir / "report.json")
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def summary(report: dict[str, Any]) -> str:
    lines = [f"Render speed on {report['cpu_count'] or '?'} processors, quality {report['quality']}, {report['elapsed_seconds']} s in all.", "",
             f"{'workers':>7}  {'capture':<10} {'node s':>7} {'frames/s':>9} {'speed-up':>9}  {'GPU':<28} result"]
    for item in report["results"]:
        if item["result"] == "failed":
            lines.append(f"{item['workers']:>7}  {item['capture']:<10} {'-':>7} {'-':>9} {'-':>9}  {'':<28} FAILED: {item['error'][:90]}")
            continue
        gpu = item.get("gpu") or {}
        health = f"{gpu.get('peak_temperature_c', '?')} C, {gpu.get('max_power_w', '?')} W" if gpu else "no telemetry"
        lines.append(f"{item['workers']:>7}  {item['capture']:<10} {item['node_seconds']:>7} {item['frames_per_second']:>9} {item.get('speedup', '-'):>9}  {health:<28} {item['result']} (blank {item['blank_frames']}, difference {item['difference_from_first']})")
    lines.append(f"Report: {report['report_file']}")
    return "\n".join(lines)
