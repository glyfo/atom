#!/usr/bin/env python3
"""Bridge quality-approved Atom bundles to the local Remotion renderer."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from media_quality import require_premium_quality

REMOTION_DIR = Path(__file__).resolve().parent / "remotion"
COMPOSITION_ID = "AtomPremiumV2"


class RemotionRenderError(RuntimeError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RemotionRenderError(f"Cannot read project JSON: {path}") from error
    if not isinstance(value, dict):
        raise RemotionRenderError(f"Project JSON must be an object: {path}")
    return value


def _chromium_path() -> Path | None:
    configured = os.environ.get("ATOM_CHROMIUM_PATH") or os.environ.get("CHROME_PATH")
    if configured and Path(configured).is_file():
        return Path(configured)
    candidates = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    candidates.extend(Path.home().glob("Library/Caches/ms-playwright/chromium-*/chrome-*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"))
    return next((path for path in candidates if path.is_file()), None)


def remotion_requirements() -> dict[str, bool]:
    return {
        "node": bool(shutil.which("node")),
        "remotion": (REMOTION_DIR / "node_modules/.bin/remotion").is_file(),
        "chromium": _chromium_path() is not None,
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
    }


def _safe_bundle_file(bundle: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute():
        raise RemotionRenderError("Bundle asset paths must be relative")
    resolved = (bundle / candidate).resolve()
    try:
        resolved.relative_to(bundle)
    except ValueError as error:
        raise RemotionRenderError("Bundle asset path escapes the project") from error
    if not resolved.is_file():
        raise RemotionRenderError(f"Bundle asset does not exist: {relative}")
    return resolved


def _data_uri(path: Path) -> str:
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower())
    if not mime:
        raise RemotionRenderError(f"Unsupported bundle asset type: {path.name}")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _scene_transition(scene: dict[str, Any]) -> str:
    for effect in scene.get("effects", []):
        if isinstance(effect, dict) and effect.get("type") == "scene-transition":
            return str(effect.get("mode", "cut"))
    return "cut"


def build_remotion_props(bundle_dir: Path, workspace: Path) -> Path:
    """Write trusted props and copy only approved project-local image assets."""
    bundle, workspace = bundle_dir.expanduser().resolve(), workspace.expanduser().resolve()
    require_premium_quality(bundle)
    project = _read_json(bundle / "scene.json")
    storyboard = _read_json(bundle / "storyboard.json")
    plan = _read_json(bundle / "asset-plan.json")
    approved = {str(row.get("scene_id")) for row in plan.get("approved_assets", []) if isinstance(row, dict) and row.get("scene_id")}
    story_by_id = {str(row.get("id")): row for row in storyboard.get("scenes", []) if isinstance(row, dict) and row.get("id")}
    compiled = {str(row.get("source_path")): str(row.get("path")) for row in project.get("assets", []) if isinstance(row, dict) and isinstance(row.get("source_path"), str) and isinstance(row.get("path"), str)}
    sources = {str(story_by_id[scene_id].get("image_path")) for scene_id in approved if story_by_id.get(scene_id, {}).get("image_path")}
    destination = workspace / "public/assets"
    destination.mkdir(parents=True, exist_ok=True)
    uri_to_path: dict[str, str] = {}
    for source in sorted(sources):
        if source not in compiled:
            raise RemotionRenderError(f"Approved asset is absent from the scene bundle: {source}")
        original = _safe_bundle_file(bundle, compiled[source])
        name = hashlib.sha256(original.read_bytes()).hexdigest()[:12] + original.suffix.lower()
        copied = destination / name
        if not copied.exists():
            shutil.copy2(original, copied)
        uri_to_path[_data_uri(original)] = f"assets/{name}"
    scenes = []
    for scene in project.get("scenes", []):
        if not isinstance(scene, dict):
            continue
        image = scene.get("image")
        image_path = None
        if image:
            if not isinstance(image, str) or image not in uri_to_path:
                raise RemotionRenderError(f"Scene {scene.get('id')} references an unapproved image")
            image_path = uri_to_path[image]
        scenes.append({
            "id": str(scene.get("id")), "layout": scene.get("layout"), "headline": scene.get("headline", ""),
            "body": scene.get("body", ""), "imagePath": image_path, "sourceQuotes": scene.get("source_quotes", []),
            "diagramSteps": scene.get("diagram_steps", []), "durationInFrames": round(float(scene.get("duration_seconds", 0)) * 30),
            "transition": _scene_transition(scene),
        })
    if not scenes:
        raise RemotionRenderError("Premium bundle has no scenes")
    props = {"title": project.get("title", ""), "theme": project.get("theme", {}), "fps": int(project.get("fps", 30)), "targetDurationSeconds": project.get("target_duration_seconds"), "scenes": scenes}
    props_dir = workspace / ".atom-renders"
    props_dir.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix="premium-", suffix=".json", dir=props_dir)
    with os.fdopen(descriptor, "w", encoding="utf-8") as target:
        json.dump(props, target, ensure_ascii=False)
    return Path(temporary)


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RemotionRenderError(f"Could not run {Path(command[0]).name}: {error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-3000:]
        raise RemotionRenderError(f"{Path(command[0]).name} failed: {detail or 'no diagnostic output'}")
    return result


def _probe(path: Path) -> dict[str, Any]:
    result = _run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path)], 120)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RemotionRenderError("ffprobe returned invalid JSON for the rendered MP4") from error


def _command(kind: str, props_path: Path, output_path: Path, frame: int | None = None) -> tuple[list[str], dict[str, str]]:
    executable = REMOTION_DIR / "node_modules/.bin/remotion"
    command = [str(executable), kind, "src/index.ts", COMPOSITION_ID]
    if kind == "render":
        command.extend([str(output_path), f"--props={props_path}", "--codec=h264", "--overwrite"])
    else:
        if frame is None:
            raise RemotionRenderError("A frame number is required for a Remotion still")
        command.extend([str(output_path), f"--props={props_path}", f"--frame={frame}", "--overwrite"])
    environment = dict(os.environ)
    chromium = _chromium_path()
    if chromium:
        environment["ATOM_CHROMIUM_PATH"] = str(chromium)
    return command, environment


def _assert_requirements() -> None:
    missing = [name for name, ready in remotion_requirements().items() if not ready]
    if missing:
        raise RemotionRenderError("Missing premium render requirements: " + ", ".join(missing) + ". Run `cd remotion && npm ci` and configure Chromium.")


def render_premium_still(bundle_dir: Path, frame: int, output_path: Path) -> None:
    """Render one premium review frame without importing Python Playwright."""
    _assert_requirements()
    output = output_path.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    props_path = build_remotion_props(bundle_dir, REMOTION_DIR)
    command, environment = _command("still", props_path, output, frame)
    try:
        result = subprocess.run(command, cwd=REMOTION_DIR, capture_output=True, text=True, check=False, timeout=180, env=environment)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RemotionRenderError(f"Remotion still could not start: {error}") from error
    if result.returncode or not output.is_file() or output.stat().st_size == 0:
        detail = (result.stderr or result.stdout).strip()[-3000:]
        raise RemotionRenderError(f"Remotion still failed: {detail or 'no diagnostic output'}")


def render_premium(bundle_dir: Path, output_path: Path, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Render a quality-approved premium bundle with project-local Remotion."""
    _assert_requirements()
    bundle = bundle_dir.expanduser().resolve()
    output = output_path.expanduser().resolve()
    if output.suffix.lower() != ".mp4":
        raise RemotionRenderError("LinkedIn render output must use the .mp4 extension")
    output.parent.mkdir(parents=True, exist_ok=True)
    props_path = build_remotion_props(bundle, REMOTION_DIR)
    project = _read_json(bundle / "scene.json")
    duration = float(project["target_duration_seconds"])
    expected_frames = round(duration * 30)
    command, environment = _command("render", props_path, output)
    started = time.monotonic()
    if progress:
        progress("Rendering premium scenes with Remotion")
    try:
        result = subprocess.run(command, cwd=REMOTION_DIR, capture_output=True, text=True, check=False, timeout=max(300, int(duration * 12)), env=environment)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RemotionRenderError(f"Remotion render could not start: {error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-3000:]
        raise RemotionRenderError(f"Remotion render failed: {detail or 'no diagnostic output'}")
    metadata = _probe(output)
    video = next((stream for stream in metadata.get("streams", []) if stream.get("codec_type") == "video"), None)
    actual_duration = float(metadata.get("format", {}).get("duration", 0))
    try:
        actual_frames = int(video.get("nb_read_frames", 0)) if video else 0
    except (TypeError, ValueError):
        actual_frames = 0
    if (not video or video.get("codec_name") != "h264" or video.get("width") != 1080 or video.get("height") != 1920
            or actual_frames != expected_frames or abs(actual_duration - duration) > 2 / 30):
        raise RemotionRenderError("ffprobe could not validate the Remotion H.264 video, frame count, dimensions, and duration")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    return {
        "path": str(output), "bytes": output.stat().st_size, "sha256": digest,
        "codec": "h264", "container": "mp4", "width": 1080, "height": 1920, "fps": 30,
        "frames": actual_frames, "duration_seconds": round(actual_duration, 3),
        "render_elapsed_ms": round((time.monotonic() - started) * 1000), "engine": "remotion",
        "remotion_output": result.stdout.strip()[-1000:],
    }
