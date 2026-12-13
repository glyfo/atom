#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Create a reviewed MP4 package and explicitly requested image variants."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from atom_media.checks import LocalSkillError, validate_video

VARIANTS = {"square": (1080, 1080), "portrait": (1080, 1350), "landscape": (1920, 1080)}


class MediaPackageError(ValueError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _run(command: list[str], timeout: int = 1800) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MediaPackageError(f"Could not run {Path(command[0]).name}: {error}") from error
    if result.returncode:
        raise MediaPackageError(f"{Path(command[0]).name} failed: {result.stderr.strip()[-1800:]}")


def generate_thumbnail(video_path: Path, output: Path, *, timestamp_seconds: float = 1.0) -> dict[str, Any]:
    video = video_path.expanduser().resolve(); output = output.expanduser().resolve()
    validation = validate_video(video)
    duration = float(validation["duration_seconds"])
    if not 0 <= timestamp_seconds < duration:
        raise MediaPackageError(f"thumbnail timestamp must be from 0 through {duration:.2f} seconds")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise MediaPackageError("ffmpeg is required. Install it with: brew install ffmpeg")
    output.parent.mkdir(parents=True, exist_ok=True)
    _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{timestamp_seconds:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black", "-y", str(output)], timeout=180)
    if not output.is_file() or output.stat().st_size == 0:
        raise MediaPackageError("ffmpeg did not write a thumbnail")
    return {"status": "succeeded", "skill": "thumbnail-generate", "output": str(output), "timestamp_seconds": timestamp_seconds, "bytes": output.stat().st_size, "sha256": _sha256(output)}


def package_video(video_path: Path, review_dir: Path, output_dir: Path, *, human_reviewed: bool, timestamp_seconds: float = 1.0, variants: list[str] | None = None, subtitles_path: Path | None = None) -> dict[str, Any]:
    video = video_path.expanduser().resolve()
    review = review_dir.expanduser().resolve()
    output = output_dir.expanduser().resolve()
    if not human_reviewed:
        raise MediaPackageError("Packaging requires --human-reviewed after reviewing the report and full video")
    if not video.is_file() or video.stat().st_size == 0:
        raise MediaPackageError(f"Video is missing or empty: {video}")
    if subtitles_path is None:
        raise MediaPackageError("A subtitles SRT file is required; pass --subtitles")
    subtitles = subtitles_path.expanduser().resolve()
    if not subtitles.is_file() or subtitles.stat().st_size == 0:
        raise MediaPackageError(f"Subtitles are missing or empty: {subtitles}")
    if timestamp_seconds < 0:
        raise MediaPackageError("thumbnail timestamp cannot be negative")
    report_path = review / "report.json"
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaPackageError(f"Cannot read scene review report: {report_path}") from error
    if report.get("result") != "passed":
        raise MediaPackageError("Deterministic scene-review checks did not pass")
    # The review is bound to the content of the video and not to where it was when it was sampled: a video that a runtime
    # keeps by reference has another path, and the digest is the stronger proof of the same video.
    expected_hash = report.get("final_video_sha256")
    if not expected_hash:
        raise MediaPackageError("Scene review must sample this exact final video before packaging")
    if expected_hash != _sha256(video):
        raise MediaPackageError("Video changed after scene review; rerun scene-review before packaging")
    try:
        validation = validate_video(video)
    except LocalSkillError as error:
        raise MediaPackageError(str(error)) from error
    duration = float(validation["duration_seconds"])
    if timestamp_seconds >= duration:
        raise MediaPackageError(f"thumbnail timestamp must be less than video duration ({duration:.2f}s)")
    selected = variants or []
    if len(set(selected)) != len(selected) or any(name not in VARIANTS for name in selected):
        raise MediaPackageError("variants must be unique choices from: " + ", ".join(VARIANTS))
    if not shutil.which("ffmpeg"):
        raise MediaPackageError("ffmpeg is required. Install it with: brew install ffmpeg")
    output.mkdir(parents=True, exist_ok=True)
    # A retry may be replacing a partial package written by an earlier build.
    (output / "package.json").unlink(missing_ok=True)
    packaged_video = output / "video.mp4"
    shutil.copy2(video, packaged_video)
    poster = output / "poster.png"
    thumb = output / "thumbnail.png"
    _run([shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{timestamp_seconds:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease:flags=lanczos,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black", "-y", str(poster)], timeout=180)
    shutil.copy2(poster, thumb)
    packaged_subtitles = output / "subtitles.srt"
    shutil.copy2(subtitles, packaged_subtitles)
    files: list[dict[str, Any]] = [
        {"role": "video", "path": packaged_video.name, "width": validation["width"], "height": validation["height"], "duration_seconds": duration, "bytes": packaged_video.stat().st_size, "sha256": _sha256(packaged_video)},
        {"role": "poster", "path": poster.name, "width": 1080, "height": 1920, "timestamp_seconds": timestamp_seconds, "bytes": poster.stat().st_size, "sha256": _sha256(poster)},
        {"role": "subtitles", "path": packaged_subtitles.name, "bytes": packaged_subtitles.stat().st_size, "sha256": _sha256(packaged_subtitles)},
    ]
    for name in selected:
        width, height = VARIANTS[name]
        target = output / f"video-{name}.mp4"
        filters = f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height},setsar=1,fps=30"
        _run([shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf", filters, "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-y", str(target)])
        checked = validate_video(target)
        if (checked["width"], checked["height"]) != (width, height) or abs(float(checked["duration_seconds"]) - duration) > 0.1:
            raise MediaPackageError(f"Generated {name} variant failed dimension or duration validation")
        files.append({"role": f"video-{name}", "path": target.name, "width": width, "height": height, "duration_seconds": checked["duration_seconds"], "bytes": target.stat().st_size, "sha256": _sha256(target), "framing": "center-cropped; review visual safe areas"})
    manifest = {"schema": "atom.media-package/v1", "source_video": {"path": str(video), "sha256": _sha256(video)}, "review_report": str(report_path), "human_reviewed": True, "files": files, "created_unix_seconds": int(time.time())}
    manifest_path = output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "succeeded", "skill": "video-package", "output_dir": str(output), "manifest": str(manifest_path), "files": files}
