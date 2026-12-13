#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Deterministic source/layout checks and review images for scene projects."""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from atom_media.quality import premium_quality_report
from atom_media.style import StyleError, load_style_profile


class MediaReviewError(ValueError):
    pass


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaReviewError(f"Cannot read project JSON: {path}") from error
    if not isinstance(value, dict):
        raise MediaReviewError(f"Project JSON must be an object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _numeric_tokens(text: str) -> list[str]:
    return re.findall(r"(?<![\w])\d+(?:[,.]\d+)?(?:%|x|×)?", text)


def deterministic_review(project_dir: Path, *, quality_scope: str | None = None) -> dict[str, Any]:
    project_dir = project_dir.expanduser().resolve()
    scene_file, manifest_file, storyboard_file, source_file = (project_dir / name for name in ("scene.json", "manifest.json", "storyboard.json", "source.md"))
    project, manifest, storyboard = _read_json(scene_file), _read_json(manifest_file), _read_json(storyboard_file)
    try:
        source = source_file.read_text(encoding="utf-8")
    except OSError as error:
        raise MediaReviewError(f"Cannot read newsletter source: {source_file}") from error
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise MediaReviewError("Scene project has no scenes")
    checks: list[dict[str, Any]] = []
    quote_findings = []
    number_findings = []
    storyboard_scenes = {str(scene.get("id")): scene for scene in storyboard.get("scenes", []) if isinstance(scene, dict)}
    for scene in storyboard_scenes.values():
        scene_id = str(scene.get("id"))
        quotes = scene.get("source_quotes", [])
        missing = [quote for quote in quotes if not isinstance(quote, str) or quote not in source]
        if missing:
            quote_findings.append({"scene_id": scene_id, "missing_quotes": missing})
        text_values = [scene.get("narration", ""), scene.get("on_screen_text", "")]
        metric = scene.get("metric")
        if isinstance(metric, dict):
            text_values += [str(metric.get("value", ""))]
        unsupported = sorted({number for value in text_values for number in _numeric_tokens(str(value)) if number not in source})
        if unsupported:
            number_findings.append({"scene_id": scene_id, "numbers_not_found_verbatim": unsupported})
    checks.append({"id": "source_quotes_exact", "passed": not quote_findings, "findings": quote_findings, "meaning": "Exact string presence only; does not prove semantic support."})
    checks.append({"id": "numeric_tokens_source_presence", "passed": not number_findings, "findings": number_findings, "meaning": "Deterministic number presence only; review meaning and units manually."})
    duration_sum = sum(float(scene.get("duration_seconds", 0)) for scene in scenes if isinstance(scene, dict))
    target_duration = project.get("target_duration_seconds")
    checks.append({"id": "scene_timing", "passed": isinstance(target_duration, (int, float)) and abs(duration_sum - float(target_duration)) <= 0.01, "scene_seconds": round(duration_sum, 3), "target_seconds": target_duration})
    style = project.get("style_profile", {})
    style_result: dict[str, Any] = {"present": bool(style)}
    style_ok = False
    if isinstance(style, dict) and style.get("profile_path"):
        try:
            profile_path = (project_dir / style["profile_path"]).resolve()
            profile_path.relative_to(project_dir)
            profile = load_style_profile(profile_path)
            manifest_style = manifest.get("style", {})
            style_ok = (profile["sha256"] == style.get("sha256") and profile["font_hashes"] == style.get("font_hashes")
                        and manifest_style.get("id") == profile["style_id"] and manifest_style.get("sha256") == profile["sha256"])
            style_result = {"present": True, "id": profile["style_id"], "version": profile["version"], "hash_matches": style_ok, "manifest_matches": manifest_style.get("id") == profile["style_id"] and manifest_style.get("sha256") == profile["sha256"], "sha256": profile["sha256"], "font_hashes": profile["font_hashes"], "contrast_ratio": profile["contrast_ratio"], "minimum_type_px": min(profile["type_scale"].values())}
        except (StyleError, ValueError, OSError) as error:
            style_result = {"present": True, "error": str(error)}
    checks.append({"id": "style_profile_and_fonts", "passed": style_ok, "style": style_result})
    assets = manifest.get("assets", [])
    missing_assets = [item.get("path") for item in assets if isinstance(item, dict) and (not item.get("path") or not (project_dir / item["path"]).is_file())]
    checks.append({"id": "scene_assets_present", "passed": not missing_assets, "missing": missing_assets, "registered": len(assets)})
    missing_visuals = [{"scene_id": scene.get("id"), "visual_mode": scene.get("visual_mode")} for scene in scenes if scene.get("visual_mode") in ("generated_image", "supplied_image") and not scene.get("image")]
    checks.append({"id": "required_scene_images_present", "passed": not missing_visuals, "missing": missing_visuals})
    all_source_quotes = sum(len(scene.get("source_quotes", [])) for scene in storyboard_scenes.values())
    report = {
        "schema": "atom.media-review/v1", "project_dir": str(project_dir),
        "style": style_result, "scenes": len(scenes), "duration_seconds": target_duration,
        "source": {"bytes": len(source.encode("utf-8")), "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(), "quoted_excerpts": all_source_quotes},
        "checks": checks, "result": "passed" if all(item["passed"] for item in checks) else "needs_review",
        "human_review_required": ["whether each selected image is relevant and correctly framed", "whether the story is faithful beyond exact source-string checks", "whether narration, pacing, and transitions feel coherent", "whether captions are readable and synchronized"],
    }
    premium = premium_quality_report(project_dir, scope=quality_scope)
    if premium["applicable"]:
        report["premium_quality"] = premium
        report["checks"].extend(premium["checks"])
        if premium["result"] != "passed":
            report["result"] = "needs_review"
    return report


def _extract_video_frame(video: Path, seconds: float, target: Path) -> None:
    command = [shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{seconds:.3f}", "-i", str(video), "-frames:v", "1", "-y", str(target)]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        raise MediaReviewError(f"Could not extract review frame at {seconds:.2f}s: {result.stderr[-1000:]}")


def _capture_project_frames(project_dir: Path, scenes: list[dict[str, Any]], target_dir: Path) -> list[dict[str, Any]]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise MediaReviewError("Scene review requires Playwright and Chromium") from error
    html_path = project_dir / "index.html"
    frames = []
    elapsed = 0.0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--disable-gpu", "--no-sandbox"])
        try:
            page = browser.new_page(viewport={"width": 1080, "height": 1920}, device_scale_factor=1)
            page.set_content(html_path.read_text(encoding="utf-8"), wait_until="load")
            page.evaluate("window.atomPrepare()")
            for index, scene in enumerate(scenes):
                duration = float(scene["duration_seconds"])
                seconds = elapsed + duration / 2
                page.evaluate("t => window.atomDrawFrame(t)", seconds)
                target = target_dir / f"scene-{index+1:02d}-{scene['id']}.png"
                page.locator("canvas").screenshot(path=str(target))
                frames.append({"scene_id": scene["id"], "seconds": round(seconds, 3), "path": str(target)})
                elapsed += duration
                if index and any(effect.get("type") == "scene-transition" and effect.get("mode") not in ("cut", "none") for effect in scene.get("effects", []) if isinstance(effect, dict)):
                    for side, at in (("before", max(0, elapsed - 0.05)), ("after", elapsed + 0.05)):
                        page.evaluate("t => window.atomDrawFrame(t)", at)
                        transition_path = target_dir / f"transition-{index:02d}-{side}.png"
                        page.locator("canvas").screenshot(path=str(transition_path))
                        frames.append({"scene_id": f"transition-{index:02d}-{side}", "seconds": round(at, 3), "path": str(transition_path)})
            page.close()
        finally:
            browser.close()
    return frames


def _capture_premium_frames(project_dir: Path, scenes: list[dict[str, Any]], target_dir: Path) -> list[dict[str, Any]]:
    """Capture premium review stills from the HyperFrames composition timeline."""
    try:
        from atom_media.hyperframes import HyperFramesRenderError, render_hyperframes_stills
    except ImportError as error:
        raise MediaReviewError("Premium scene review requires the HyperFrames renderer") from error
    project = _read_json(project_dir / "scene.json")
    fps = project.get("fps", 30)
    if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
        raise MediaReviewError("Premium scene project has an invalid frame rate")
    frames = []
    elapsed_frames = 0
    for index, scene in enumerate(scenes):
        duration_frames = max(1, round(float(scene["duration_seconds"]) * fps))
        frame_number = elapsed_frames + duration_frames // 2
        target = target_dir / f"scene-{index+1:02d}-{scene['id']}.png"
        frames.append({"scene_id": scene["id"], "seconds": round(frame_number / fps, 3), "path": str(target)})
        elapsed_frames += duration_frames
    try:
        render_hyperframes_stills(project_dir, [(round(float(item["seconds"]) * fps), Path(item["path"])) for item in frames])
    except HyperFramesRenderError as error:
        raise MediaReviewError(str(error)) from error
    missing = [item["scene_id"] for item in frames if not Path(item["path"]).is_file() or Path(item["path"]).stat().st_size == 0]
    if missing:
        raise MediaReviewError("HyperFrames did not create review frames for: " + ", ".join(missing))
    return frames


def _write_premium_contact_sheet(frames: list[dict[str, Any]], target: Path) -> None:
    if not frames:
        raise MediaReviewError("Premium scene review produced no frames")
    inputs = [str(item["path"]) for item in frames]
    command = [shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error"]
    for image in inputs:
        command += ["-i", image]
    scaled = ";".join(f"[{index}:v]scale=360:640[s{index}]" for index in range(len(inputs)))
    labels = "".join(f"[s{index}]" for index in range(len(inputs)))
    layout = "|".join(f"{(index % 3) * 360}_{(index // 3) * 640}" for index in range(len(inputs)))
    filter_graph = f"{scaled};{labels}xstack=inputs={len(inputs)}:layout={layout}:fill=black[out]"
    command += ["-filter_complex", filter_graph, "-map", "[out]", "-frames:v", "1", "-y", str(target)]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        raise MediaReviewError(f"Could not create premium contact sheet: {result.stderr[-1000:]}")


def scene_review(project_dir: Path, *, output_dir: Path | None = None, video_path: Path | None = None, quality_scope: str | None = None) -> dict[str, Any]:
    project_dir = project_dir.expanduser().resolve()
    review_dir = output_dir.expanduser().resolve() if output_dir else project_dir / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    report = deterministic_review(project_dir, quality_scope=quality_scope)
    project = _read_json(project_dir / "scene.json")
    scenes = project["scenes"]
    frames: list[dict[str, Any]] = []
    premium = report.get("premium_quality", {}).get("applicable") is True
    if video_path:
        video_path = video_path.expanduser().resolve()
        elapsed = 0.0
        video_duration = sum(float(scene["duration_seconds"]) for scene in scenes)
        for index, scene in enumerate(scenes):
            duration = float(scene["duration_seconds"])
            seconds = elapsed + duration / 2
            target = review_dir / f"scene-{index+1:02d}-{scene['id']}.png"
            _extract_video_frame(video_path, seconds, target)
            frames.append({"scene_id": scene["id"], "seconds": round(seconds, 3), "path": str(target)})
            elapsed += duration
            if index and any(effect.get("type") == "scene-transition" and effect.get("mode") not in ("cut", "none") for effect in scene.get("effects", []) if isinstance(effect, dict)):
                for side, at in (("before", max(0, elapsed - 0.05)), ("after", elapsed + 0.05)):
                    if at >= video_duration:
                        continue
                    transition_path = review_dir / f"transition-{index:02d}-{side}.png"
                    _extract_video_frame(video_path, at, transition_path)
                    frames.append({"scene_id": f"transition-{index:02d}-{side}", "seconds": round(at, 3), "path": str(transition_path)})
    elif premium:
        frames = _capture_premium_frames(project_dir, scenes, review_dir)
    else:
        frames = _capture_project_frames(project_dir, scenes, review_dir)
    cards = "".join(f"<figure><img src=\"{html.escape(Path(item['path']).name, quote=True)}\"><figcaption>{html.escape(item['scene_id'])} · {item['seconds']:.1f}s</figcaption></figure>" for item in frames)
    board = f"<!doctype html><meta charset='utf-8'><title>Atom scene review</title><style>body{{font:16px system-ui;margin:24px;background:#eef1f4;color:#17212b}}section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}}figure{{margin:0;background:white;padding:10px;border-radius:12px}}img{{width:100%;height:auto}}figcaption{{padding-top:8px}}</style><h1>Scene review</h1><p>{html.escape(str(report['style'].get('id','style not verified')))} · {len(frames)} scenes · {report['result']} deterministic checks</p><section>{cards}</section>"
    (review_dir / "contact-sheet.html").write_text(board, encoding="utf-8")
    if premium:
        _write_premium_contact_sheet(frames, review_dir / "contact-sheet.png")
    else:
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, args=["--disable-gpu", "--no-sandbox"])
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    page.set_content(board, wait_until="load")
                    page.screenshot(path=str(review_dir / "contact-sheet.png"), full_page=True)
                finally:
                    browser.close()
        except ImportError:
            pass
    report["review_dir"] = str(review_dir)
    report["frames"] = frames
    report["contact_sheet"] = str(review_dir / "contact-sheet.png")
    report["final_video_sampled"] = str(video_path) if video_path else None
    report["final_video_sha256"] = _sha256(video_path) if video_path else None
    report["render_engine"] = "hyperframes" if premium else "canvas-playwright"
    if report.get("premium_quality", {}).get("applicable"):
        (review_dir / "premium-quality.json").write_text(
            json.dumps(report["premium_quality"], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    (review_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = ["# Media review", "", f"- Deterministic checks: **{report['result']}**", f"- Style: **{report['style'].get('id', 'unverified')}**", f"- Scenes: {report['scenes']}", f"- Duration: {report['duration_seconds']} s", f"- Source excerpts: {report['source']['quoted_excerpts']}", "", "## Checks", ""]
    summary.extend(f"- [{'x' if check['passed'] else ' '}] `{check['id']}`" for check in report["checks"])
    summary += ["", "## Human review", ""] + [f"- {item}" for item in report["human_review_required"]]
    (review_dir / "report.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
    return report
