#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Render Atom scene projects to MP4 with local Chromium and FFmpeg."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional

from atom_media.quality import PremiumQualityError, require_premium_quality
from atom_media.hyperframes import HyperFramesRenderError, render_hyperframes

LINKEDIN_PRESET = {"width": 1080, "height": 1920, "fps": 30}
MAX_DURATION_SECONDS = 60
MAX_FRAMES = MAX_DURATION_SECONDS * LINKEDIN_PRESET["fps"]


class RenderError(RuntimeError):
    pass


def requirements() -> dict[str, bool]:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        playwright = True
        with sync_playwright() as driver:
            chromium = Path(driver.chromium.executable_path).is_file()
    except Exception:
        playwright, chromium = False, False
    return {"playwright": playwright, "chromium": chromium, "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe"))}


def _run(command: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RenderError(f"Could not run {Path(command[0]).name}: {error}") from error
    if result.returncode:
        detail = result.stderr.strip()[-3000:]
        raise RenderError(f"{Path(command[0]).name} failed: {detail or 'no diagnostic output'}")
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _probe(path: Path) -> dict[str, Any]:
    result = _run([
        shutil.which("ffprobe") or "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path),
    ])
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RenderError("ffprobe returned invalid JSON for the rendered MP4") from error


def _timeline_filter(scenes: list[dict[str, Any]], scene_marks: list[dict[str, Any]], recorded_duration: float) -> str:
    """Normalize each captured scene independently to its storyboard duration."""
    if not math.isfinite(recorded_duration) or recorded_duration <= 0 or not scenes:
        raise RenderError("Chromium recording has an invalid timeline")
    if len(scene_marks) != len(scenes):
        raise RenderError("Chromium recording is missing scene timing marks")
    starts: list[float] = []
    for index, (scene, mark) in enumerate(zip(scenes, scene_marks)):
        if mark.get("scene_id") != scene.get("id") or mark.get("index") != index:
            raise RenderError("Chromium scene timing marks do not match the storyboard order")
        try:
            start = float(mark["elapsed_seconds"])
        except (KeyError, TypeError, ValueError) as error:
            raise RenderError("Chromium recording has an invalid scene timing mark") from error
        if not math.isfinite(start) or start < 0 or (starts and start <= starts[-1]):
            raise RenderError("Chromium recording has an invalid scene timing order")
        starts.append(start)
    starts[0] = 0.0
    ends = starts[1:] + [recorded_duration]
    filters: list[str] = []
    labels: list[str] = []
    for index, (scene, start, end) in enumerate(zip(scenes, starts, ends)):
        raw_duration = end - start
        target = float(scene["duration_seconds"])
        if not math.isfinite(raw_duration) or raw_duration <= 0 or not math.isfinite(target) or target <= 0:
            raise RenderError("Chromium recording has an invalid scene duration")
        label = f"scene{index}"
        labels.append(f"[{label}]")
        filters.append(
            f"[0:v]trim=start={start:.6f}:end={end:.6f},setpts=(PTS-STARTPTS)*{target/raw_duration:.9f},"
            "scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,format=yuv420p,settb=AVTB"
            f"[{label}]"
        )
    current = labels[0]
    current_duration = float(scenes[0]["duration_seconds"])
    for index in range(1, len(scenes)):
        scene = scenes[index]
        transition = next((item for item in scene.get("effects", []) if isinstance(item, dict) and item.get("type") == "scene-transition"), None)
        mode = transition.get("mode", "cut") if transition else "cut"
        if mode in ("none", "cut"):
            joined = f"join{index}"
            filters.append(f"{current}{labels[index]}concat=n=2:v=1:a=0[{joined}]")
            current = f"[{joined}]"
            current_duration += float(scene["duration_seconds"])
            continue
        mapping = {"fade": "fade", "dissolve": "fade", "wipe": "wipeleft", "push": "slideright"}
        if mode not in mapping:
            raise RenderError(f"Unsupported transition at scene boundary {scenes[index-1].get('id')} → {scene.get('id')}: {mode}")
        transition_duration = float(transition.get("duration_seconds", 0.4))
        if not math.isfinite(transition_duration) or transition_duration <= 0 or transition_duration > min(float(scenes[index-1]["duration_seconds"]), float(scene["duration_seconds"])) / 3:
            raise RenderError(f"Invalid transition duration at scene boundary {scenes[index-1].get('id')} → {scene.get('id')}")
        padded = f"pad{index}"
        joined = f"join{index}"
        # Hold the outgoing last frame through the overlap. This keeps the
        # authored timeline duration unchanged while xfade blends the scenes.
        filters.append(f"{current}tpad=stop_mode=clone:stop_duration={transition_duration:.6f}[{padded}]")
        filters.append(f"[{padded}]{labels[index]}xfade=transition={mapping[mode]}:duration={transition_duration:.6f}:offset={current_duration:.6f}[{joined}]")
        current = f"[{joined}]"
        current_duration += float(scene["duration_seconds"])
    filters.append(f"{current}fps=30,tpad=stop_mode=clone:stop_duration=1[outv]")
    return ";".join(filters)


def _record_webm(bundle: Path, webm: Path, duration: float, progress: Optional[Callable[[str], None]]) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise RenderError("Playwright is missing. Install it with `python3 -m pip install playwright`, then run `python3 -m playwright install chromium`.") from error

    html_path = bundle / "index.html"
    with sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(headless=True, args=["--disable-gpu", "--disable-dev-shm-usage", "--no-sandbox"])
        except Exception as error:
            raise RenderError("Chromium is not installed. Run `python3 -m playwright install chromium`.") from error
        try:
            context = browser.new_context(viewport={"width": 1080, "height": 1920}, device_scale_factor=1, accept_downloads=True)
            page = context.new_page()
            page.set_content(html_path.read_text(encoding="utf-8"), wait_until="load")
            page.evaluate("window.atomPrepare()")
            downloads = []
            page.on("download", lambda download: downloads.append(download))
            page.evaluate("window.atomStartRender()")
            last_scene = None
            deadline = time.monotonic() + max(180, int(duration * 4) + 120)
            while True:
                state = page.evaluate("window.atomRenderProgress")
                if state.get("error"):
                    raise RenderError(f"Chromium could not record the scene: {state['error']}")
                if state.get("scene_id") != last_scene:
                    last_scene = state.get("scene_id")
                    if progress and last_scene:
                        progress(f"Rendering scene: {last_scene}")
                if state.get("done"):
                    break
                if time.monotonic() >= deadline:
                    raise RenderError("Chromium render exceeded its time limit")
                page.wait_for_timeout(350)
            if not downloads:
                raise RenderError("Chromium completed without producing a video file")
            downloads[-1].save_as(str(webm))
            if webm.stat().st_size < 256:
                raise RenderError("Chromium produced an empty video file")
            metadata = _probe(webm)
            video = next((item for item in metadata.get("streams", []) if item.get("codec_type") == "video"), None)
            recorded_duration = float(metadata.get("format", {}).get("duration", 0))
            try:
                recorded_frames = int(video.get("nb_read_frames", 0)) if video else 0
            except (TypeError, ValueError):
                recorded_frames = 0
            if recorded_duration <= 0 or recorded_frames <= 0:
                raise RenderError("Chromium produced a recording without a valid video timeline")
            scene_marks = state.get("scene_marks", [])
            if not isinstance(scene_marks, list):
                raise RenderError("Chromium returned invalid scene timing marks")
            return {
                "frames": state.get("frames"), "bytes": webm.stat().st_size,
                "mime_type": state.get("mime"), "frame_count": recorded_frames,
                "recorded_duration_seconds": round(recorded_duration, 6),
                "scene_marks": scene_marks,
                "chromium_version": browser.version,
                "playwright_version": importlib.metadata.version("playwright"),
            }
        finally:
            browser.close()


def render(bundle_dir: Path, output_path: Path, preset: str = "linkedin", progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    if preset != "linkedin":
        raise RenderError("The only supported render preset is linkedin")
    bundle = bundle_dir.resolve()
    scene_path, html_path, manifest_path = bundle / "scene.json", bundle / "index.html", bundle / "manifest.json"
    if not bundle.is_dir() or not all(path.is_file() for path in (scene_path, html_path, manifest_path)):
        raise RenderError("Scene project is incomplete. Run `atom skill scene-compose` first.")
    try:
        project = json.loads(scene_path.read_text(encoding="utf-8"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RenderError("Scene project JSON is invalid") from error
    if not isinstance(project, dict) or not isinstance(manifest, dict):
        raise RenderError("Scene project and manifest must be JSON objects")
    if project.get("schema_version") != "atom.media-scene/v1":
        raise RenderError("Unsupported scene project schema")
    if project.get("canvas") != {"width": 1080, "height": 1920} or project.get("fps") != 30:
        raise RenderError("Scene project must use the LinkedIn 1080x1920, 30 fps format")
    duration = project.get("target_duration_seconds")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not 30 <= duration <= MAX_DURATION_SECONDS:
        raise RenderError("LinkedIn scene duration must be between 30 and 60 seconds")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes or not all(isinstance(scene, dict) and isinstance(scene.get("duration_seconds"), (int, float)) and scene["duration_seconds"] > 0 for scene in scenes):
        raise RenderError("Scene timeline is missing or has invalid durations")
    if abs(sum(scene["duration_seconds"] for scene in scenes) - duration) > 0.01:
        raise RenderError("Scene durations do not match the project duration")
    frames = round(duration * project["fps"])
    if frames > MAX_FRAMES:
        raise RenderError("Scene project exceeds the frame limit")
    try:
        require_premium_quality(bundle)
    except PremiumQualityError as error:
        raise RenderError(str(error)) from error
    style = project.get("style_profile", {})
    if isinstance(style, dict) and (style.get("style_id") == "cinematic-premium-v2" or isinstance(style.get("quality_profile"), dict)):
        try:
            premium_result = render_hyperframes(bundle, output_path, progress)
        except HyperFramesRenderError as error:
            raise RenderError(str(error)) from error
        manifest["status"] = "rendered"
        manifest["render"] = {**premium_result, "preset": preset, "engine": "hyperframes"}
        descriptor, staged_manifest = tempfile.mkstemp(prefix=f"{manifest_path.name}.", dir=bundle)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                json.dump(manifest, target, ensure_ascii=False, indent=2)
                target.write("\n")
            os.replace(staged_manifest, manifest_path)
        finally:
            Path(staged_manifest).unlink(missing_ok=True)
        return {"status": "succeeded", "skill": "scene-render", **premium_result, "manifest": str(manifest_path)}
    missing = [name for name, available in requirements().items() if not available]
    if missing:
        advice = " Install Playwright with `python3 -m pip install playwright==1.57.0` and Chromium with `python3 -m playwright install chromium`." if "playwright" in missing or "chromium" in missing else " Install FFmpeg with `brew install ffmpeg`."
        raise RenderError("Missing render requirements: " + ", ".join(missing) + "." + advice)
    output_path = output_path.resolve()
    if output_path.suffix.lower() != ".mp4":
        raise RenderError("LinkedIn render output must use the .mp4 extension")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    webm_fd, webm_name = tempfile.mkstemp(prefix=".atom-capture-", suffix=".webm", dir=output_path.parent)
    os.close(webm_fd)
    Path(webm_name).unlink(missing_ok=True)
    output_fd, output_name = tempfile.mkstemp(prefix=f".{output_path.stem}-", suffix=".mp4", dir=output_path.parent)
    os.close(output_fd)
    webm, temporary = Path(webm_name), Path(output_name)
    temporary.unlink(missing_ok=True)
    try:
        try:
            capture = _record_webm(bundle, webm, float(duration), progress)
        except RenderError:
            raise
        except Exception as error:
            raise RenderError(f"Chromium rendering failed: {error}") from error
        ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
        _run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(webm), "-an",
            "-filter_complex", _timeline_filter(scenes, capture["scene_marks"], capture["recorded_duration_seconds"]),
            "-map", "[outv]",
            "-frames:v", str(frames),
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-threads", "4", str(temporary),
        ], timeout=max(300, int(duration * 12)))
        metadata = _probe(temporary)
        streams = metadata.get("streams", [])
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        actual_duration = float(metadata.get("format", {}).get("duration", 0))
        try:
            actual_frames = int(video.get("nb_read_frames", 0)) if video else 0
        except (TypeError, ValueError):
            actual_frames = 0
        if (not video or video.get("codec_name") != "h264" or video.get("width") != 1080 or video.get("height") != 1920
                or actual_frames != frames or abs(actual_duration - duration) > 2 / 30):
            raise RenderError("ffprobe could not validate the H.264 video, frame count, dimensions, and duration")
        os.replace(temporary, output_path)
        result = {
            "path": str(output_path), "bytes": output_path.stat().st_size, "sha256": _sha256(output_path),
            "codec": "h264", "container": "mp4", "width": 1080, "height": 1920,
            "fps": 30, "frames": actual_frames, "duration_seconds": round(actual_duration, 3),
            "render_elapsed_ms": round((time.monotonic() - started) * 1000), "capture": capture,
        }
        manifest["status"] = "rendered"
        manifest["render"] = {**result, "preset": preset, "ffmpeg": _run([ffmpeg, "-version"]).stdout.splitlines()[0], "ffprobe": _run([shutil.which("ffprobe") or "ffprobe", "-version"]).stdout.splitlines()[0], "chromium": capture["chromium_version"], "playwright": capture["playwright_version"]}
        descriptor, staged_manifest = tempfile.mkstemp(prefix=f".{manifest_path.name}.", dir=bundle)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                json.dump(manifest, target, ensure_ascii=False, indent=2)
                target.write("\n")
            os.replace(staged_manifest, manifest_path)
        finally:
            Path(staged_manifest).unlink(missing_ok=True)
        return {"status": "succeeded", "skill": "scene-render", **result, "manifest": str(manifest_path)}
    finally:
        webm.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
