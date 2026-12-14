"""`atom test render`: render a short video on each render provider of the node and check the video, so that no production has to be run to know that rendering works.

A small project of two scenes is sent to `remote.cpu` and to `remote.gpu`. For each one the video that comes back is checked: it is an MP4 with an
H.264 stream, it has the size and the length of the project, and a frame of it is not flat (a blank or black render is a failure, not a pass).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from atom_capabilities.atom_server import AtomClientError, remote_hyperframes_render

PROVIDERS = ("remote.cpu", "remote.gpu")
# what is rendered where: WebGL needs a browser with a GPU, so only the GPU provider gets it
MATRIX = (("remote.cpu", "2d"), ("remote.gpu", "2d"), ("remote.gpu", "webgl"))
CANVAS = (1080, 1920)
FPS = 30
SECONDS = 4
DURATION_TOLERANCE_SECONDS = 0.6
MINIMUM_CONTRAST = 20  # luma levels between the darkest and the brightest pixel of a frame; a flat frame has none
Render = Callable[..., dict[str, Any]]


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Atom render check</title>
<style>
html, body {{ margin: 0; background: #000; }}
#root {{ position: relative; width: {width}px; height: {height}px; overflow: hidden; font-family: Helvetica, Arial, sans-serif; }}
.scene {{ position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #fff; text-align: center; opacity: 0; }}
.scene h1 {{ font-size: 120px; margin: 0 80px; }}
.scene p {{ font-size: 56px; margin: 40px 80px 0; }}
#one {{ background: linear-gradient(160deg, #0b1f4d, #2a6fdb); }}
#two {{ background: linear-gradient(160deg, #4d1f0b, #db6f2a); }}
</style><script src="assets/gsap.min.js"></script></head><body>
<div id="root" data-composition-id="render-check" data-start="0" data-duration="{seconds}" data-width="{width}" data-height="{height}">
  <div id="one" class="scene"><h1>Render check</h1><p>first scene</p></div>
  <div id="two" class="scene"><h1>Render check</h1><p>second scene</p></div>
</div>
<script>
window.__timelines = window.__timelines || {{}};
const tl = gsap.timeline({{ paused: true }});
tl.to({{}}, {{ duration: {seconds} }}, 0);
tl.fromTo("#one", {{ opacity: 0, y: 60 }}, {{ opacity: 1, y: 0, duration: 0.4 }}, 0);
tl.to("#one", {{ opacity: 0, duration: 0.3 }}, {half} - 0.3);
tl.fromTo("#two", {{ opacity: 0, y: 60 }}, {{ opacity: 1, y: 0, duration: 0.4 }}, {half});
window.__timelines["render-check"] = tl;
tl.seek(0);
</script></body></html>
"""


WEBGL_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Atom WebGL render check</title>
<style>
html, body {{ margin: 0; background: #000; }}
#root {{ position: relative; width: {width}px; height: {height}px; overflow: hidden; background: linear-gradient(160deg, #101820, #24445c); }}
canvas {{ position: absolute; inset: 0; width: 100%; height: 100%; display: block; }}
</style><script src="assets/gsap.min.js"></script></head><body>
<div id="root" data-composition-id="render-check" data-start="0" data-duration="{seconds}" data-width="{width}" data-height="{height}"><canvas id="gl"></canvas></div>
<script>
window.__timelines = window.__timelines || {{}};
const tl = gsap.timeline({{ paused: true }});
tl.to({{}}, {{ duration: {seconds} }}, 0);
window.__timelines["render-check"] = tl;
tl.seek(0);
window.__atomGraphicsReady = false;
</script>
<script type="module">
import * as THREE from "./assets/three.module.min.js";
const canvas = document.getElementById("gl");
const renderer = new THREE.WebGLRenderer({{ canvas, antialias: true, preserveDrawingBuffer: true }});
renderer.setSize({width}, {height}, false);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, {width} / {height}, 0.1, 50);
camera.position.set(0, 0, 7);
scene.add(new THREE.HemisphereLight(0xffffff, 0x203040, 1.2));
const key = new THREE.DirectionalLight(0xffd9a0, 2.2);
key.position.set(3, 4, 5);
scene.add(key);
const body = new THREE.Mesh(new THREE.TorusKnotGeometry(1.2, 0.4, 160, 24), new THREE.MeshStandardMaterial({{ color: 0xe88a3c, metalness: 0.45, roughness: 0.3 }}));
scene.add(body);
function draw() {{
  const progress = Math.min(1, tl.time() / {seconds});
  body.rotation.y = progress * Math.PI * 2;
  body.rotation.x = progress * Math.PI;
  renderer.render(scene, camera);
  window.__atomGraphicsReady = true;
}}
tl.eventCallback("onUpdate", draw);
draw();
</script></body></html>
"""
SCENES = {"2d": PAGE, "webgl": WEBGL_PAGE}


def build_project(directory: Path, scene: str = "2d") -> tuple[Path, float]:
    """Write the small native HyperFrames project that is rendered, and return it with its length in seconds.

    `2d` is two scenes of text with one GSAP timeline. `webgl` is one Three.js mesh drawn on the same timeline: the kind of scene that was slow.
    """
    from atom_media.hyperframes import HYPERFRAMES_DIR

    modules = HYPERFRAMES_DIR / "node_modules"
    needed = {"gsap.min.js": modules / "gsap" / "dist" / "gsap.min.js"}
    if scene == "webgl":
        needed.update({"three.module.min.js": modules / "three" / "build" / "three.module.min.js", "three.core.min.js": modules / "three" / "build" / "three.core.min.js"})
    if not all(path.is_file() for path in needed.values()):
        raise AtomClientError("The HyperFrames runtime of this Mac is not installed (gsap or three is missing): reinstall the client with Homebrew")
    shutil.rmtree(directory, ignore_errors=True)
    (directory / "assets").mkdir(parents=True)
    for name, source in needed.items():
        shutil.copy2(source, directory / "assets" / name)
    (directory / "index.html").write_text(SCENES[scene].format(width=CANVAS[0], height=CANVAS[1], seconds=SECONDS, half=SECONDS / 2), encoding="utf-8")
    return directory, float(SECONDS)


def probe_video(path: Path) -> dict[str, Any]:
    done = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise AtomClientError(f"ffprobe cannot read the video: {done.stderr.strip()[:300]}")
    return json.loads(done.stdout)


def frame_contrast(path: Path, at_seconds: float) -> float | None:
    """The distance between the darkest and the brightest luma of the frame at that time, or None when it cannot be read."""
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-ss", f"{at_seconds:.2f}", "-i", str(path), "-frames:v", "1", "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )
    low, high = (re.search(rf"lavfi.signalstats.{name}=(\d+)", done.stdout) for name in ("YLOW", "YHIGH"))
    return float(high.group(1)) - float(low.group(1)) if low and high else None


def check_video(path: Path, expected_seconds: float) -> list[dict[str, Any]]:
    """The checks of one rendered video, each with its verdict."""
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    add("file", path.is_file() and path.stat().st_size > 10_000, f"{path.stat().st_size if path.is_file() else 0} bytes")
    if not checks[0]["passed"]:
        return checks
    data = probe_video(path)
    video = next((stream for stream in data.get("streams", []) if stream.get("codec_type") == "video"), None)
    add("video stream", video is not None and video.get("codec_name") == "h264", f"codec {video.get('codec_name') if video else 'none'}")
    if video is None:
        return checks
    size = (int(video.get("width", 0)), int(video.get("height", 0)))
    add("size", size == CANVAS, f"{size[0]}x{size[1]}, expected {CANVAS[0]}x{CANVAS[1]}")
    length = float(data.get("format", {}).get("duration", 0) or 0)
    add("length", abs(length - expected_seconds) <= DURATION_TOLERANCE_SECONDS, f"{length:.2f} s, expected {expected_seconds:.1f} s")
    for label, at in (("first scene", expected_seconds * 0.25), ("second scene", expected_seconds * 0.75)):
        contrast = frame_contrast(path, at)
        add(f"{label} is not blank", contrast is not None and contrast >= MINIMUM_CONTRAST, "unreadable" if contrast is None else f"contrast {contrast:.0f}")
    return checks


def run_render_test(output_dir: Path, matrix: tuple[tuple[str, str], ...] = MATRIX, render: Render = remote_hyperframes_render, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Render the small projects on each provider and check each video. A render that fails does not stop the others."""
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise AtomClientError(f"{tool} is needed to check the rendered video. Install it with: brew install ffmpeg")
    say = progress or (lambda _message: None)
    run_dir = output_dir.expanduser().resolve() / "render-test"
    started = time.monotonic()
    results: list[dict[str, Any]] = []
    expected = float(SECONDS)
    for provider, scene in matrix:
        label = f"{provider} [{scene}]"
        say(f"Rendering {expected:.0f} s of video on {label}")
        output = run_dir / f"{provider.replace('.', '-')}-{scene}.mp4"
        begun = time.monotonic()
        entry: dict[str, Any] = {"provider": provider, "scene": scene, "video": str(output)}
        try:
            project, expected = build_project(run_dir / f"project-{scene}", scene)
            # `draft`, because the node refuses `low` and this is a check of the pipeline, not of the quality
            rendered = render(project, output, provider, fps=FPS, quality="draft", max_render_ms=15 * 60 * 1000)
            entry["render_seconds"] = round(time.monotonic() - begun, 1)
            entry["execution"] = {key: rendered.get("execution", {}).get(key) for key in ("backend", "browser_gpu", "browser_renderer", "video_encoder", "gpu_encoding", "elapsed_ms") if key in rendered.get("execution", {})}
            entry["checks"] = check_video(output, expected)
            if provider == "remote.gpu":  # a GPU render that fell back to the software browser is not a GPU render
                browser = entry["execution"].get("browser_gpu")
                entry["checks"].append({"check": "browser uses the GPU", "passed": browser == "hardware", "detail": f"browser_gpu: {browser}"})
            entry["result"] = "passed" if all(check["passed"] for check in entry["checks"]) else "failed"
        except AtomClientError as error:
            entry.update(result="failed", error=str(error), render_seconds=round(time.monotonic() - begun, 1))
        say(f"{label}: {entry['result']} in {entry['render_seconds']} s")
        results.append(entry)
    report = {
        "schema": "atom.test.render/v1", "result": "passed" if all(item["result"] == "passed" for item in results) else "failed",
        "project": {"canvas": f"{CANVAS[0]}x{CANVAS[1]}", "fps": FPS, "seconds": expected}, "renders": results, "elapsed_seconds": round(time.monotonic() - started, 1),
    }
    (run_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["report_file"] = str(run_dir / "report.json")
    return report


def summary(report: dict[str, Any]) -> str:
    lines = [f"Render test {report['result']} in {report['elapsed_seconds']} s ({report['project']['canvas']}, {report['project']['seconds']:.0f} s of video)."]
    for item in report["renders"]:
        lines.append(f"{item['provider']} [{item['scene']}]: {item['result']} · render {item['render_seconds']} s")
        if item.get("error"):
            lines.append(f"  error: {item['error']}")
        for check in item.get("checks", []):
            lines.append(f"  {'passed' if check['passed'] else 'FAILED'}  {check['check']}: {check['detail']}")
    lines.append(f"Report: {report['report_file']}")
    return "\n".join(lines)
