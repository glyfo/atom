"""The Skills of the Line video-delivery, each one a handler for `serve` that runs the real Atom command.

A Skill reads its inputs from the request and writes into its workspace. It reports one verdict per acceptance criterion
of its Stage. Nothing here keeps a project directory: the composition of a video arrives as an Artifact and is only read.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.speech import transcribe
from factory_adapters.media.atom_skill import AtomSkillError, input_path, produced_path
from local_skills import LocalSkillError, validate_video, verify_captions
from media_package import MediaPackageError, generate_thumbnail, package_video
from media_review import scene_review


def _verdict(passed: bool, reason: str) -> dict[str, object]:
    return {"passed": bool(passed), "reason": reason}


def _profile(request: Mapping[str, object]) -> dict[str, object]:
    return json.loads(input_path(request, "resolved-media-profile").read_text(encoding="utf-8"))


def speech_transcription(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Transcribe the speech of the video locally into timed SRT subtitles."""
    video = input_path(request, "video")
    audio = workspace / "speech.wav"
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError(f"the audio of the video could not be extracted: {completed.stderr.strip()[:500]}")
    try:
        spoken = transcribe(audio, workspace / "subtitles.srt")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    segments = len(spoken["segments"])  # type: ignore[arg-type]
    return {"outputs": {"subtitles": "subtitles.srt"}, "verdicts": {"captions-match-audio": _verdict(segments > 0, f"{segments} segments in {spoken.get('language')}")}}


def captions_verification(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Check that every subtitle is timed inside the video."""
    try:
        result = verify_captions(produced_path(request, "subtitles"), input_path(request, "video"))
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    return {"outputs": {}, "verdicts": {"captions-timed": _verdict(result.get("result") == "passed", f"{result.get('cues')} cues in {result.get('video_duration_seconds')} s")}}


def thumbnail_capture(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        result = generate_thumbnail(input_path(request, "video"), workspace / "thumbnail.png", timestamp_seconds=1.0)
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    png = (workspace / "thumbnail.png").read_bytes()
    return {"outputs": {"thumbnail": "thumbnail.png"}, "verdicts": {"still-exists": _verdict(png[:8] == b"\x89PNG\r\n\x1a\n" and int(result.get("bytes", 0)) > 0, f"{result.get('bytes')} bytes")}}


def video_validation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        report = validate_video(input_path(request, "video"))
    except LocalSkillError as error:
        raise AtomSkillError(str(error)) from error
    (workspace / "validation-report.json").write_text(json.dumps(report), encoding="utf-8")
    audio = report.get("audio") or {}
    canvas = (_profile(request).get("format_rules") or {}).get("canvas") or {}  # type: ignore[union-attr]
    expected = (canvas.get("width"), canvas.get("height"))
    found = (report.get("width"), report.get("height"))
    return {"outputs": {"validation-report": "validation-report.json"}, "verdicts": {
        "decodes-completely": _verdict(report.get("full_decode") is True, f"{report.get('frames')} frames"),
        "has-audio": _verdict(bool(report.get("has_audio")) and audio.get("decoded") is True, f"codec {audio.get('codec')}"),
        "format-matches-profile": _verdict(None not in expected and found == expected, f"{found[0]}x{found[1]} against {expected[0]}x{expected[1]}"),
    }}


def quality_evaluation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Judge the video against the composition that was approved for it. The composition is only read."""
    timeline = input_path(request, "approved-timeline")
    review = workspace / "review"
    report = scene_review(timeline, output_dir=review, video_path=input_path(request, "video"))
    stored = json.loads((review / "report.json").read_text(encoding="utf-8")) if (review / "report.json").is_file() else {}
    passed = stored.get("result") == "passed"
    return {"outputs": {"review-report": "review"}, "verdicts": {
        "quality-policy-evaluated": _verdict("final_video_sha256" in stored, f"report of {len(stored)} fields"),
        "source-backed-visuals": _verdict(passed, f"result {stored.get('result')}"),
    }}


def delivery_packaging(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    out = workspace / "package"
    try:
        package_video(input_path(request, "approved-video"), input_path(request, "review-report"), out, human_reviewed=True, subtitles_path=input_path(request, "subtitles"))
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    evidence = out / "evidence"
    evidence.mkdir(exist_ok=True)
    for name in ("validation-report", "audio-report", "motion-report"):
        shutil.copyfile(input_path(request, name), evidence / f"{name}.json")
    names = {path.name for path in out.iterdir()}
    return {"outputs": {"video-package": "package"}, "verdicts": {"package-complete": _verdict({"video.mp4", "subtitles.srt", "manifest.json"} <= names, ", ".join(sorted(names)))}}
