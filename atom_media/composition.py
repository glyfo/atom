"""Compose, plan, preview and render the scene project of a video, and the local checks of the media Skills."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Optional
from atom_media.image_motion import MotionImageError, render as render_motion_image
from atom_media.scene import SceneError, compose as compose_scene
from atom_media.renderer import RenderError, render as render_scene, requirements as media_render_requirements
from atom_media.hyperframes import HyperFramesRenderError, build_hyperframes_project, hyperframes_requirements
from atom_media.effects import COMPONENTS as MEDIA_EFFECT_COMPONENTS, RECIPES as MEDIA_EFFECT_RECIPES, apply_to_bundle as apply_media_effects
from atom_media.style import StyleError, available_profiles, load_style_profile
from atom_media.assets import SceneAssetError, build_scene_assets, mark_scene_assets_reviewed
from atom_media.voice import status as voice_models_status
from atom_media.review import scene_review
from atom_media.packaging import VARIANTS as MEDIA_VARIANTS
from atom_media.storyboard import StoryboardError, build_prompt as build_storyboard_prompt, build_repair_prompt as build_storyboard_repair_prompt, load_storyboard, parse_response as parse_storyboard_response, source_metadata, source_quote_catalog, validate_storyboard

from atom_capabilities.atom_server import AtomClient, AtomClientError, DEFAULT_MODEL, client_home, generate_image, generate_text, remote_hyperframes_render


def generate_image_to_motion(image: Path, output: Path, duration: float = 8, preset: str = "cinematic") -> dict[str, Any]:
    """Animate one supplied image locally on this Mac."""
    video = output if output.suffix.lower() == ".mp4" else output.with_suffix(".mp4")
    try:
        motion = render_motion_image(image, video, preset, duration)
    except MotionImageError as error:
        raise AtomClientError(str(error)) from error
    image_artifact = {"path": str(image), "bytes": image.stat().st_size, "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}
    video_artifact = {**motion, "bytes": video.stat().st_size, "sha256": hashlib.sha256(video.read_bytes()).hexdigest()}
    return {"status": "succeeded", "skill": "image-to-motion", "image": image_artifact, "video": video_artifact,
            "provenance": {"motion_version": "0.1.1"}}


def _write_cpu_test_png(path: Path, foreground: bool) -> None:
    width, height = 480, 320
    distant_peaks = ((0, 214), (82, 132), (164, 206), (276, 116), (365, 195), (479, 137))
    foreground_peaks = ((0, 278), (82, 206), (150, 246), (274, 173), (358, 235), (479, 186))

    def ridge_y(peaks: tuple[tuple[int, int], ...], x: int) -> int:
        for (left_x, left_y), (right_x, right_y) in zip(peaks, peaks[1:]):
            if x <= right_x:
                position = (x - left_x) / max(1, right_x - left_x)
                return round(left_y + position * (right_y - left_y))
        return peaks[-1][1]

    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            if foreground:
                ridge = ridge_y(foreground_peaks, x)
                if y < ridge:
                    row.extend((0, 0, 0, 0))
                elif y < ridge + 5:
                    row.extend((231, 184, 122, 245))
                else:
                    shade = 31 + int(34 * (y - ridge) / max(1, height - ridge))
                    row.extend((shade, shade + 12, shade + 20, 245))
            else:
                sky = (20 + int(34 * y / height), 47 + int(63 * y / height), 70 + int(63 * y / height))
                sun_distance = ((x - 372) ** 2 + (y - 76) ** 2) ** 0.5
                if sun_distance < 53:
                    glow = max(0.0, min(1.0, (53 - sun_distance) / 25))
                    sun = (248, 192, 120)
                    sky = tuple(round(channel * (1 - glow) + sun[index] * glow) for index, channel in enumerate(sky))
                ridge = ridge_y(distant_peaks, x)
                if y >= ridge:
                    shade = 76 + int(22 * y / height)
                    sky = (shade, shade + 22, shade + 30) if y < ridge + 5 else (shade - 18, shade - 4, shade + 8)
                row.extend((*sky, 255))
        rows.append(bytes(row))
    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")
    path.write_bytes(png)


def run_cpu_media_test(output_dir: Path, progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    """Render all local media components without an Atom node or model call."""
    started = time.monotonic()
    run_dir = output_dir.expanduser().resolve() / "run-1"
    bundle = run_dir / "project"
    assets = bundle / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    _write_cpu_test_png(assets / "background.png", False)
    _write_cpu_test_png(assets / "foreground.png", True)
    source_quote = "Local media skills turn a newsletter into a reviewed video."
    project = {
        "schema_version": "atom.media-scene/v1", "pattern": "hook-story-cta",
        "canvas": {"width": 1080, "height": 1920}, "fps": 30,
        "title": "Atom CPU media check", "target_duration_seconds": 30,
        "scenes": [
            {"id": "hook", "kind": "hook", "duration_seconds": 4, "headline": "Local video effects\nare rendering well", "body": "CPU-only skills", "image": None, "effects": [], "source_quotes": []},
            {"id": "quote", "kind": "content", "duration_seconds": 4, "headline": "Source-backed claims", "body": "", "image": None, "effects": [], "source_quotes": [source_quote]},
            {"id": "image", "kind": "content", "duration_seconds": 4, "headline": "Layered image treatment", "body": "", "image": None, "effects": [], "source_quotes": []},
            {"id": "metric", "kind": "content", "duration_seconds": 4, "headline": "Animated metric", "body": "", "image": None, "effects": [], "source_quotes": []},
            {"id": "bars", "kind": "content", "duration_seconds": 4, "headline": "Bar chart", "body": "", "image": None, "effects": [], "source_quotes": []},
            {"id": "line", "kind": "content", "duration_seconds": 5, "headline": "Line chart", "body": "", "image": None, "effects": [], "source_quotes": []},
            {"id": "flow", "kind": "cta", "duration_seconds": 5, "headline": "Review. Refine. Publish.", "body": "A local CPU render", "image": None, "effects": [], "source_quotes": []},
        ],
        "assets": [],
    }
    from atom_media.scene import _render_html
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "scene.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (bundle / "index.html").write_text(_render_html(project), encoding="utf-8")
    (bundle / "manifest.json").write_text(json.dumps({"schema": "atom.newsletter-video/v1", "status": "composed"}, indent=2) + "\n", encoding="utf-8")
    config = {
        "schema_version": "atom.media-effects/v1",
        "effects": [
            {"type": "brand-motion-kit", "theme": {"accent": "#ed7254"}},
            {"type": "kinetic-type", "entrance": "rise", "emphasis": "highlight"},
            {"type": "editorial-pacing", "tempo": "balanced"},
            {"type": "scene-transition", "mode": "wipe", "duration_seconds": 0.45},
        ],
        "scenes": {
            "hook": [{"type": "section-label", "text": "CPU CHECK"}],
            "quote": [
                {"type": "lower-third", "label": "Atom CPU check", "detail": "Source-backed quote"},
                {"type": "quote-card", "quote": source_quote, "attribution": "LOCAL SOURCE"},
                {"type": "kinetic-captions", "cues": [{"start_seconds": 0, "end_seconds": 1.8, "text": "Source-backed captions."}, {"start_seconds": 1.8, "end_seconds": 3.8, "text": "No model or GPU required."}]},
            ],
            "image": [
                {"type": "image-parallax", "background_path": "assets/background.png", "foreground_path": "assets/foreground.png", "direction": "right", "intensity": 0.035},
                {"type": "image-motion", "mode": "slow-push"},
                {"type": "image-treatment", "style": "cinematic"},
                {"type": "stat-callout", "value": "42%", "label": "CPU effects rendered", "source": "Local validation"},
            ],
            "metric": [{"type": "number-counter", "value": 42, "suffix": "%", "label": "Measured improvement", "duration_seconds": 1.2}],
            "bars": [{"type": "bar-chart", "title": "Review time by quarter", "items": [{"label": "Q1", "value": 48}, {"label": "Q2", "value": 35}, {"label": "Q3", "value": 27}]}],
            "line": [{"type": "line-chart", "title": "Turnaround trend", "points": [{"label": "Jan", "value": 8}, {"label": "Feb", "value": 6}, {"label": "Mar", "value": 5}, {"label": "Apr", "value": 3}]}],
            "flow": [{"type": "flow-diagram", "steps": ["Read", "Review", "Publish"]}],
        },
    }
    effects = apply_media_effects(bundle, config=config)
    expected = set(MEDIA_EFFECT_COMPONENTS)
    if set(effects.get("components", [])) != expected:
        raise AtomClientError("CPU media check did not apply every effect component")
    if progress:
        progress("Rendering the CPU-only 30-second sample.")
    result = render_scene(bundle, run_dir / "cpu-skills-check.mp4", "linkedin")
    report = {
        "schema": "atom.cpu-media-test/v1", "result": "passed", "runtime": "local-cpu",
        "components": sorted(expected), "render": {**{key: result[key] for key in ("path", "bytes", "sha256", "codec", "container", "width", "height", "fps", "frames", "duration_seconds", "render_elapsed_ms")}, "capture": result["capture"]},
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }
    report_path = output_dir.expanduser().resolve() / "report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**report, "output_dir": str(output_dir.expanduser().resolve()), "report_file": str(report_path)}


def local_motion_skill_status() -> dict[str, Any]:
    requirements = {name: bool(shutil.which(name)) for name in ("ffmpeg", "ffprobe")}
    return {"status": "ready" if all(requirements.values()) else "blocked", "location": "mac", "requirements": requirements}


def local_utility_skill_status() -> dict[str, Any]:
    ffprobe_ready = bool(shutil.which("ffprobe"))
    ffmpeg_ready = bool(shutil.which("ffmpeg"))
    return {
        "script-to-captions": {"status": "ready", "location": "mac"},
        "linkedin-render-plan": {"status": "ready", "location": "mac"},
        "audio-inspect": {"status": "ready" if ffprobe_ready else "blocked", "location": "mac", "requirements": {"ffprobe": ffprobe_ready}},
        "audio-mix": {"status": "ready" if ffprobe_ready and ffmpeg_ready else "blocked", "location": "mac-cpu", "requirements": {"ffmpeg": ffmpeg_ready, "ffprobe": ffprobe_ready}},
        "audio-evaluate": {"status": "ready" if ffprobe_ready and ffmpeg_ready else "blocked", "location": "mac-cpu", "requirements": {"ffmpeg": ffmpeg_ready, "ffprobe": ffprobe_ready}},
        "video-validate": {"status": "ready" if ffprobe_ready and ffmpeg_ready else "blocked", "location": "mac-cpu", "requirements": {"ffmpeg": ffmpeg_ready, "ffprobe": ffprobe_ready}},
        "captions-verify": {"status": "ready" if ffprobe_ready and ffmpeg_ready else "blocked", "location": "mac-cpu", "requirements": {"ffmpeg": ffmpeg_ready, "ffprobe": ffprobe_ready}},
        "thumbnail-generate": {"status": "ready" if ffprobe_ready and ffmpeg_ready else "blocked", "location": "mac-cpu", "requirements": {"ffmpeg": ffmpeg_ready, "ffprobe": ffprobe_ready}},
        "release-record": {"status": "ready", "location": "mac"},
    }


def local_media_skill_status() -> dict[str, Any]:
    requirements = media_render_requirements()
    premium_requirements = hyperframes_requirements()
    render_ready = all(requirements.values()) or all(premium_requirements.values())
    premium_review_ready = all(premium_requirements.values())
    legacy_review_ready = requirements.get("playwright") and requirements.get("chromium") and requirements.get("ffmpeg")
    review_ready = premium_review_ready or legacy_review_ready
    component_status = {name: {"status": "ready", "location": "mac-cpu"} for name in MEDIA_EFFECT_COMPONENTS}
    return {
        **{
            command: {"status": "ready", "location": "mac-cpu", "schema": "atom.motion-plan/v1", "webgl": False}
            for command in (
                "motion-typography", "motion-transition", "motion-camera", "motion-composition", "motion-graphics",
                "motion-effects", "motion-choreography", "motion-scene", "motion-synchronization",
            )
        },
        "motion-evaluate": {
            "status": "ready" if requirements.get("ffmpeg") and requirements.get("ffprobe") else "blocked",
            "location": "mac-cpu", "requirements": {"ffmpeg": requirements.get("ffmpeg"), "ffprobe": requirements.get("ffprobe")},
        },
        "style-preview": {"status": "ready" if requirements.get("playwright") and requirements.get("chromium") else "blocked", "location": "mac-cpu", "styles": available_profiles()},
        "scene-compose": {"status": "ready", "location": "mac", "newsletter_drafting": "requires_connected_atom_text"},
        **component_status,
        "scene-effects": {"status": "ready", "location": "mac-cpu", "recipes": list(MEDIA_EFFECT_RECIPES), "composes": list(MEDIA_EFFECT_COMPONENTS)},
        "scene-render": {"status": "ready" if render_ready else "blocked", "location": "mac-cpu", "renderer": "hyperframes", "requirements": {"legacy_canvas": requirements, "hyperframes": premium_requirements}},
        "scene-review": {"status": "ready" if review_ready else "blocked", "location": "mac-cpu", "renderer": "hyperframes", "requirements": {"legacy_canvas": requirements, "hyperframes": premium_requirements}},
        "video-package": {"status": "ready" if requirements.get("ffmpeg") and requirements.get("ffprobe") else "blocked", "location": "mac-cpu", "variants": list(MEDIA_VARIANTS)},
    }


def apply_media_component(args: argparse.Namespace) -> dict[str, Any]:
    name = args.skill_command
    effect: dict[str, Any]
    if name == "kinetic-type":
        effect = {"type": name, "entrance": args.entrance, "emphasis": args.emphasis}
        scene_config = {args.scene: [effect]} if args.scene else None
        config = {"schema_version": "atom.media-effects/v1", "effects": [effect] if scene_config is None else [], "scenes": scene_config or {}}
    elif name == "image-parallax":
        effect = {"type": name, "background_path": args.background, "foreground_path": args.foreground, "direction": args.direction, "intensity": args.intensity}
        config = {"schema_version": "atom.media-effects/v1", "scenes": {args.scene: [effect]}}
    elif name == "stat-callout":
        effect = {"type": name, "value": args.value, "label": args.label}
        if args.source:
            effect["source"] = args.source
        config = {"schema_version": "atom.media-effects/v1", "scenes": {args.scene: [effect]}}
    elif name == "brand-motion-kit":
        theme = {key: getattr(args, key) for key in ("background", "foreground", "accent", "muted") if getattr(args, key) is not None}
        config = {"schema_version": "atom.media-effects/v1", "effects": [{"type": name, "theme": theme}]}
    elif name == "editorial-pacing":
        effect = {"type": name, "tempo": args.tempo}
        scene_config = {args.scene: [effect]} if args.scene else None
        config = {"schema_version": "atom.media-effects/v1", "effects": [effect] if scene_config is None else [], "scenes": scene_config or {}}
    else:
        effect = {"type": name}
        for key in ("label", "detail", "source", "quote", "attribution", "value", "prefix", "suffix", "title", "text", "style", "mode", "direction", "duration_seconds", "decimals"):
            if hasattr(args, key) and getattr(args, key) is not None:
                effect[key] = getattr(args, key)
        if name == "kinetic-captions":
            try:
                payload = json.loads(args.cues.expanduser().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise AtomClientError("--cues must name a readable JSON file") from error
            effect["cues"] = payload.get("cues") if isinstance(payload, dict) else payload
        elif name in ("bar-chart", "line-chart"):
            try:
                payload = json.loads(args.data.expanduser().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise AtomClientError("--data must name a readable JSON file") from error
            key = "items" if name == "bar-chart" else "points"
            effect[key] = payload.get(key) if isinstance(payload, dict) else payload
        elif name == "flow-diagram":
            try:
                effect["steps"] = json.loads(args.steps)
            except json.JSONDecodeError as error:
                raise AtomClientError("--steps must be a JSON array of labels") from error
        config = {"schema_version": "atom.media-effects/v1", "scenes": {args.scene: [effect]}}
    return apply_media_effects(args.input_dir, config=config)


def local_skills_status() -> dict[str, Any]:
    motion = local_motion_skill_status()
    voice_status = voice_models_status(client_home())
    return {
        "image-to-motion": motion,
        "voice-generate": {"status": "ready" if voice_status["models"]["tts"]["ready"] else "blocked", "location": "mac-cpu", "model": voice_status["models"]["tts"]["id"]},
        "audio-transcribe": {"status": "ready" if voice_status["models"]["transcription"]["ready"] else "blocked", "location": "mac-cpu", "model": voice_status["models"]["transcription"]["id"]},
        **local_utility_skill_status(),
        **local_media_skill_status(),
    }


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)


def _write_factory_story_artifacts(
    output_dir: Path, storyboard: dict[str, Any], source_text: str, style_id: str | None, *, initial: bool,
) -> None:
    """Emit the declared Factory artifacts from the composed source of truth.

    These are produced by the composition Skill, not invented later by the
    Factory runner.  The runner merely records and validates them.
    """
    scenes = storyboard.get("scenes", [])
    if not isinstance(scenes, list):
        raise AtomClientError("Storyboard has no scene list for Factory artifacts")
    title = str(storyboard.get("title", "Newsletter video"))
    narration = [str(scene.get("narration", "")).strip() for scene in scenes if isinstance(scene, dict)]
    if initial:
        # Compatibility for standalone `scene-compose`; Factory Runs use the
        # separate content-extract stage and never overwrite its evidence.
        _write_json(output_dir / "content-brief.json", {
            "topic": title, "key_points": [item for item in narration if item],
            "claims": [], "metrics": [], "entities": [],
            "source_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            "sources": [{"excerpt": source_text}],
        })
        return
    narrative = {
        "opening": str(storyboard.get("hook", title)),
        "beats": [item for item in narration if item],
        "closing": str(storyboard.get("closing_cta", "")),
    }
    scene_ids = ["hook", *(str(scene.get("id")) for scene in scenes if isinstance(scene, dict)), "cta"]
    progression = []
    for index, scene_id in enumerate(scene_ids):
        if index == 0:
            role = "opening"
        elif index == len(scene_ids) - 1:
            role = "conclusion"
        elif index == 1:
            role = "evidence"
        elif index == len(scene_ids) - 2:
            role = "implication"
        else:
            role = "explanation"
        progression.append({"beat_id": scene_id, "role": role})
    motifs = sorted({
        str(block.get("id")) for scene in scenes if isinstance(scene, dict)
        for block in scene.get("design_blocks", []) if isinstance(block, dict) and block.get("id")
    })
    treatment = {
        "schema": "atom.directorial-treatment/v1",
        "thesis": str(storyboard.get("title", title)),
        "opening_promise": str(storyboard.get("hook", title)),
        "narrative_progression": progression,
        "conclusion": str(storyboard.get("closing_cta", "")),
        "visual_motifs": motifs,
        "pacing_curve": [float(scene.get("duration_seconds", 0)) for scene in scenes if isinstance(scene, dict)],
        "audio_intent": {"narration": "open with the central result; close with the takeaway", "music": "support narration without competing"},
        "constraints": ["Use only source-backed claims", "Keep editorial copy separate from image directions"],
        "source_claim_ids": [str(item.get("id")) for item in _read_json_if_present(output_dir / "content-brief.json").get("claims", []) if isinstance(item, dict) and item.get("id")],
    }
    _write_json(output_dir / "directorial-treatment.json", treatment)
    _write_json(output_dir / "narrative.json", narrative)
    # What only the director knows is not derived from the storyboard: the story thread stays through every assembly.
    thread = _read_json_if_present(output_dir / "video-blueprint.json").get("thread")
    _write_json(output_dir / "video-blueprint.json", {
        **({"thread": thread} if thread else {}),
        "source_content_brief": "content-brief.json",
        "resolved_media_profile": "resolved-media-profile.json",
        "narrative": narrative,
        "directorial_treatment": treatment,
        "scenes": scenes,
        "quality_requirements": ["source-coverage", "brand-consistency", "scene-completeness"],
    })


def _read_json_if_present(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def extract_newsletter_content(newsletter: Path, output: Path, client: AtomClient) -> dict[str, Any]:
    source_path = newsletter.expanduser().resolve()
    try:
        source = source_path.read_text(encoding="utf-8")
    except OSError as error:
        raise AtomClientError(f"Cannot read newsletter source: {source_path}") from error
    if not source.strip() or len(source.encode("utf-8")) > 2 * 1024 * 1024:
        raise AtomClientError("Newsletter must contain text and be 2 MB or smaller")
    prompt = (
        "Extract a source-grounded content brief from this newsletter. Return only JSON with keys "
        "topic, key_points, claims, metrics, entities. claims must be objects with id, text, evidence_excerpt. "
        "metrics must contain only explicit numeric measurements stated in the source; each metric must have a "
        "non-empty id, value, label, and evidence_excerpt. Never emit a metric with a blank or null value. "
        "Every evidence_excerpt must be an exact verbatim substring of the source. Do not add facts or infer "
        "numbers. Use [] when a category is absent.\n\n"
        "NEWSLETTER:\n" + source
    )
    trace_path = output.parent / "content-extract-trace.json"
    trace: dict[str, Any] = {
        "schema": "atom.content-extraction-trace/v1",
        "source": {"file": source_path.name, "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()},
        "attempts": [],
    }

    def parse_and_validate(raw_text: str) -> tuple[dict[str, Any], list[Any], list[Any], list[Any], list[Any], list[dict[str, str]]]:
        normalized = raw_text.strip()
        if normalized.startswith("```"):
            normalized = re.sub(r"^```(?:json)?\s*|\s*```$", "", normalized, flags=re.I)
        try:
            extracted_value = json.loads(normalized)
        except json.JSONDecodeError:
            # Local models sometimes wrap the JSON in a reasoning delimiter or
            # append comments. Recover one JSON object without accepting text
            # outside it as part of the content brief.
            start = normalized.find("{")
            candidate = normalized[start:] if start >= 0 else normalized
            uncommented: list[str] = []
            in_string = False
            escaped = False
            index = 0
            while index < len(candidate):
                char = candidate[index]
                if in_string:
                    uncommented.append(char)
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        in_string = False
                    index += 1
                    continue
                if char == '"':
                    in_string = True
                    uncommented.append(char)
                    index += 1
                    continue
                if candidate.startswith("//", index):
                    newline = candidate.find("\n", index)
                    index = len(candidate) if newline < 0 else newline
                    continue
                uncommented.append(char)
                index += 1
            candidate = "".join(uncommented)
            candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
            decoder = json.JSONDecoder()
            extracted_value = None
            for match in re.finditer(r"\{", candidate):
                try:
                    extracted_value, _ = decoder.raw_decode(candidate, match.start())
                    break
                except json.JSONDecodeError:
                    continue
            if extracted_value is None:
                raise AtomClientError("Content extraction returned invalid JSON")
        if not isinstance(extracted_value, dict):
            raise AtomClientError("Content extraction must return a JSON object")
        claim_values = extracted_value.get("claims")
        metric_values = extracted_value.get("metrics")
        point_values = extracted_value.get("key_points")
        entity_values = extracted_value.get("entities")
        if not all(isinstance(value, list) for value in (claim_values, metric_values, point_values, entity_values)):
            raise AtomClientError("Content brief must contain claims, metrics, key_points, and entities arrays")
        for item in claim_values:
            collection_name = "claims"
            if not isinstance(item, dict) or not isinstance(item.get("evidence_excerpt"), str) or not item["evidence_excerpt"].strip() or item["evidence_excerpt"] not in source:
                raise AtomClientError(f"{collection_name} contains an excerpt that does not exactly match the newsletter")
            if not isinstance(item.get("text"), (str, int, float)) or not str(item["text"]).strip():
                raise AtomClientError("claims contains an empty text")
        # A no-change result such as “no reduction in yield” is a claim, not a
        # numeric metric. Keep only complete measurements whose numeric value
        # is explicitly present in their exact source excerpt; retain every
        # rejected candidate in the trace for audit.
        clean_metrics: list[dict[str, Any]] = []
        dropped_metrics: list[dict[str, str]] = []
        for metric_index, item in enumerate(metric_values, 1):
            reason = ""
            if not isinstance(item, dict):
                reason = "metric is not an object"
            elif not isinstance(item.get("evidence_excerpt"), str) or not item["evidence_excerpt"].strip() or item["evidence_excerpt"] not in source:
                reason = "evidence excerpt does not exactly match the newsletter"
            elif not isinstance(item.get("value"), (str, int, float)) or not str(item["value"]).strip():
                reason = "metric value is empty or non-numeric"
            elif not isinstance(item.get("label"), str) or not item["label"].strip():
                reason = "metric label is empty"
            else:
                value_numbers = re.findall(r"(?<![\w.])\d+(?:[.,]\d+)?", str(item["value"]))
                source_numbers = re.findall(r"(?<![\w.])\d+(?:[.,]\d+)?", item["evidence_excerpt"])
                if not value_numbers or not any(number.replace(",", ".") in {n.replace(",", ".") for n in source_numbers} for number in value_numbers):
                    reason = "metric value is not stated in its source excerpt"
                elif not isinstance(item.get("id"), str) or not item["id"].strip():
                    reason = "metric id is empty"
            if reason:
                dropped_metrics.append({"index": str(metric_index), "reason": reason})
            else:
                clean_metrics.append(item)
        metric_values = clean_metrics
        for collection_name, collection in (("claims", claim_values), ("metrics", metric_values)):
            for item in collection:
                if not isinstance(item, dict) or not isinstance(item.get("evidence_excerpt"), str) or not item["evidence_excerpt"].strip() or item["evidence_excerpt"] not in source:
                    raise AtomClientError(f"{collection_name} contains an excerpt that does not exactly match the newsletter")
                required_text = "text" if collection_name == "claims" else "value"
                if not isinstance(item.get(required_text), (str, int, float)) or not str(item[required_text]).strip():
                    raise AtomClientError(f"{collection_name} contains an empty {required_text}")
        identifiers = [str(item.get("id")) for collection in (claim_values, metric_values) for item in collection if isinstance(item, dict)]
        if any(identifier in {"", "None"} for identifier in identifiers) or len(identifiers) != len(set(identifiers)):
            raise AtomClientError("Content brief claim and metric IDs must be present and unique")
        return extracted_value, claim_values, metric_values, point_values, entity_values, dropped_metrics

    extracted: dict[str, Any] | None = None
    claims: list[Any] = []
    metrics: list[Any] = []
    key_points: list[Any] = []
    entities: list[Any] = []
    dropped_metrics: list[dict[str, str]] = []
    current_prompt = prompt
    for attempt_number in range(1, 3):
        response = generate_text(client, current_prompt, DEFAULT_MODEL, max_tokens=1800, chat_template_kwargs={"enable_thinking": False})
        raw = str(response.get("output", {}).get("text", "")).strip()
        record: dict[str, Any] = {
            "attempt": attempt_number,
            "model": response.get("model"),
            "usage": response.get("usage"),
            "prompt": current_prompt,
            "response": raw,
        }
        try:
            extracted, claims, metrics, key_points, entities, dropped_metrics = parse_and_validate(raw)
        except AtomClientError as error:
            record["validation_error"] = str(error)
            trace["attempts"].append(record)
            _write_json(trace_path, trace)
            if attempt_number == 2:
                raise AtomClientError(f"{error}; prompt/response trace: {trace_path}") from error
            current_prompt = (
                prompt + "\n\nCORRECTION: Your previous response failed validation: " + str(error) +
                ". Return corrected JSON. Do not include incomplete metric objects; use an empty metrics array "
                "unless every numeric metric has a non-empty value and exact source evidence.\n\nPREVIOUS RESPONSE:\n" + raw
            )
            continue
        trace["attempts"].append(record)
        if dropped_metrics:
            trace["normalizations"] = {"discarded_incomplete_metrics": dropped_metrics}
        trace["status"] = "passed"
        _write_json(trace_path, trace)
        break
    if extracted is None:
        raise AtomClientError(f"Content extraction failed; prompt/response trace: {trace_path}")
    brief = {
        "schema": "atom.content-brief/v1", "topic": str(extracted.get("topic", "")).strip(),
        # Keep narrative points grounded in claims with exact source evidence;
        # model-authored freeform summaries can otherwise introduce drift.
        "key_points": [str(item["text"]).strip() for item in claims if isinstance(item, dict) and str(item.get("text", "")).strip()],
        "claims": claims, "metrics": metrics, "entities": entities,
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "sources": [{"path": source_path.name, "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}],
        "extraction": {"model": response.get("model"), "usage": response.get("usage"), "trace": trace_path.name,
                       "discarded_incomplete_metrics": dropped_metrics},
    }
    if not brief["topic"] or not brief["key_points"]:
        raise AtomClientError("Content brief requires a topic and at least one source-backed claim")
    _write_json(output, brief)
    return {"status": "succeeded", "skill": "content-extract", "output": str(output), "trace": str(trace_path), "claims": len(claims), "metrics": len(metrics), "source_sha256": brief["source_sha256"]}


def _write_factory_timeline_artifacts(project: Path) -> None:
    """Derive declared timeline metadata and timed caption cues after composition."""
    storyboard = load_storyboard(project / "storyboard.json", (project / "source.md").read_text(encoding="utf-8"))
    story_scenes = storyboard.get("scenes", [])
    if not isinstance(story_scenes, list) or not story_scenes:
        raise AtomClientError("Cannot create Factory timeline artifacts without storyboard scenes")
    scene_path = project / "scene.json"
    scene = json.loads(scene_path.read_text(encoding="utf-8"))
    if not isinstance(scene, dict):
        raise AtomClientError("Composed timeline is invalid")
    timeline_scenes = scene.get("scenes", [])
    if not isinstance(timeline_scenes, list) or not timeline_scenes:
        raise AtomClientError("Composed timeline has no scenes for caption cue timing")

    story_by_id = {
        str(item.get("id")): item for item in story_scenes
        if isinstance(item, dict) and item.get("id")
    }
    cues = []
    cursor = 0.0
    for timeline_scene in timeline_scenes:
        if not isinstance(timeline_scene, dict):
            raise AtomClientError("Composed timeline contains an invalid scene")
        scene_id = str(timeline_scene.get("id", ""))
        duration_seconds = timeline_scene.get("duration_seconds")
        if not isinstance(duration_seconds, (int, float)) or duration_seconds <= 0:
            raise AtomClientError(f"Timeline scene '{scene_id}' has no valid duration")
        source_scene = story_by_id.get(scene_id, {})
        if scene_id == "hook":
            text = str(storyboard.get("hook", "")).strip()
        elif scene_id == "cta":
            text = str(storyboard.get("closing_cta", "")).strip()
        else:
            text = str(source_scene.get("narration") or source_scene.get("on_screen_text") or "").strip()
        if text:
            cues.append({
                "scene_id": scene_id,
                "start_seconds": round(cursor, 3),
                "end_seconds": round(cursor + float(duration_seconds), 3),
                "text": text,
            })
        cursor += float(duration_seconds)
    if not cues:
        raise AtomClientError("Cannot create caption cues without scene narration")
    target_duration = scene.get("target_duration_seconds", storyboard.get("target_duration_seconds"))
    if isinstance(target_duration, (int, float)) and abs(cursor - float(target_duration)) > 1 / 30:
        raise AtomClientError(
            f"Timeline scene durations total {cursor:.3f}s, but the target is {float(target_duration):.3f}s"
        )
    _write_json(project / "caption-cues.json", {"cues": cues})
    scene.setdefault("tracks", [])
    scene["duration_seconds"] = round(cursor, 3)
    scene["source_assets"] = "asset-plan.json"
    _write_json(scene_path, scene)


def compose_newsletter_project(args: argparse.Namespace, client: Optional[AtomClient] = None) -> dict[str, Any]:
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    source_path: Optional[Path]
    generation: Optional[dict[str, Any]] = None
    selected_pattern = args.pattern
    selected_style = args.style
    storyboard_style = selected_style
    resolved_style: dict[str, Any] = {}
    if selected_style is not None:
        try:
            resolved_style = load_style_profile(selected_style)
            quality = resolved_style.get("quality_profile", {})
            composition = resolved_style.get("composition_profile", {})
            if isinstance(quality, dict) and quality.get("id") == "premium":
                storyboard_style = "cinematic-premium-v2"
            elif isinstance(composition, dict) and composition.get("id") == "data-story":
                storyboard_style = "data-newsroom"
            else:
                storyboard_style = "cinematic-editorial"
        except StyleError as error:
            raise AtomClientError(str(error)) from error
    if args.newsletter is not None:
        if selected_style is None:
            raise AtomClientError("Review both style boards first: run `atom skill style-preview`, then choose --style cinematic-editorial or --style data-newsroom")
        source_path = args.newsletter.expanduser().resolve()
        try:
            source_text = source_path.read_text(encoding="utf-8")
        except OSError as error:
            raise AtomClientError(f"Cannot read newsletter: {source_path}") from error
        if len(source_text.encode("utf-8")) > 2 * 1024 * 1024:
            raise AtomClientError("Newsletter must be 2 MB or smaller")
        if client is None:
            raise AtomClientError("Newsletter drafting requires a connected Atom server. Run: atom connect")
        try:
            screen_text_policy = resolved_style.get("screen_text", {})
            prompt = build_storyboard_prompt(source_text, args.duration, args.audience, args.tone, args.source_url, storyboard_style, screen_text_policy, resolved_style.get("editorial_system"))
        except StoryboardError as error:
            raise AtomClientError(str(error)) from error
        if getattr(args, "factory_stage", None) == "video.blueprint.design":
            verified_brief = _read_json_if_present(output_dir / "content-brief.json")
            if not verified_brief:
                raise AtomClientError("The director stage requires the preceding source extraction Artifact")
            context = "\n\nVERIFIED CONTENT BRIEF (use only these claims and metrics):\n" + json.dumps(verified_brief, ensure_ascii=False)
            prompt += context
        source_aliases: dict[str, str] = {}
        if getattr(args, "factory_stage", None) == "video.blueprint.design" and isinstance(verified_brief, dict):
            excerpt_catalog = source_quote_catalog(source_text)
            for collection_name, prefix, evidence_key in (("claims", "C", "evidence_excerpt"), ("metrics", "M", "evidence_excerpt")):
                items = verified_brief.get(collection_name, [])
                if not isinstance(items, list):
                    continue
                for alias_index, item in enumerate(items, 1):
                    if not isinstance(item, dict):
                        continue
                    evidence = str(item.get(evidence_key, "")).strip()
                    matches = [entry for entry in excerpt_catalog if evidence and (evidence in entry["text"] or entry["text"] in evidence)]
                    if matches:
                        source_aliases[f"{prefix}{alias_index}"] = min(matches, key=lambda entry: len(entry["text"]))["id"]
        attempts = []
        total_elapsed_ms = 0
        current_prompt = prompt
        storyboard = None
        response = None
        validation_error = None
        for attempt_index in range(2):
            started = time.monotonic()
            response = generate_text(client, current_prompt, args.model, max_tokens=2048, chat_template_kwargs={"enable_thinking": False})
            elapsed_ms = round((time.monotonic() - started) * 1000)
            total_elapsed_ms += elapsed_ms
            raw_response = response["output"]["text"]
            try:
                storyboard = validate_storyboard(parse_storyboard_response(raw_response), source_text, args.duration, args.source_url, storyboard_style, screen_text_policy, source_aliases)
                validation_error = None
            except StoryboardError as error:
                validation_error = error
            attempts.append({"attempt": attempt_index + 1, "raw_response": raw_response, "elapsed_ms": elapsed_ms, "usage": response.get("usage"), "validation_error": str(validation_error) if validation_error else None, "normalizations": storyboard.get("quality_notes", {}).get("normalizations", []) if storyboard and validation_error is None else []})
            if validation_error is None:
                break
            if attempt_index == 0:
                current_prompt = build_storyboard_repair_prompt(source_text, args.duration, args.audience, args.tone, args.source_url, raw_response, str(validation_error), storyboard_style, screen_text_policy, resolved_style.get("editorial_system"))
                if getattr(args, "factory_stage", None) == "video.blueprint.design":
                    current_prompt += context
        if validation_error is not None or storyboard is None or response is None:
            draft_path = output_dir / "draft.json"
            _write_json(draft_path, {"schema": "atom.newsletter-draft/v1", "status": "needs_review", "prompt": prompt, "generation_attempts": attempts, "raw_response": attempts[-1]["raw_response"], "error": str(validation_error), "source": source_metadata(source_text, source_path, args.source_url)})
            rejected = "; ".join(
                f"attempt {item['attempt']} rejected: {item['validation_error']}"
                for item in attempts if item.get("validation_error")
            )
            raise AtomClientError(f"Storyboard validation did not pass. {rejected}. Full prompts and responses: {draft_path}") from validation_error
        _write_json(output_dir / "storyboard.json", storyboard)
        source_copy = output_dir / "source.md"
        source_copy.write_text(source_text, encoding="utf-8")
        draft = {
            "schema": "atom.newsletter-draft/v1", "status": "drafted", "model": response["model"],
            "elapsed_ms": total_elapsed_ms, "usage": response.get("usage"), "prompt": prompt,
            "raw_response": attempts[-1]["raw_response"], "generation_attempts": attempts, "storyboard": storyboard,
            "source": source_metadata(source_text, source_path, args.source_url),
        }
        draft_path = output_dir / "draft.json"
        _write_json(draft_path, draft)
        validation_attempts = [{
            "attempt": item["attempt"],
            "status": "rejected" if item.get("validation_error") else "passed",
            "validation_error": item.get("validation_error"),
            "elapsed_ms": item.get("elapsed_ms"),
            "usage": item.get("usage"),
            "normalizations": item.get("normalizations", []),
        } for item in attempts]
        generation = {"model": response["model"], "elapsed_ms": total_elapsed_ms, "usage": response.get("usage"), "draft_path": "draft.json", "draft_sha256": hashlib.sha256(draft_path.read_bytes()).hexdigest(), "validation_attempts": validation_attempts}
    else:
        storyboard_path = args.storyboard.expanduser().resolve()
        source_path = args.source.expanduser().resolve() if args.source else output_dir / "source.md"
        try:
            source_text = source_path.read_text(encoding="utf-8")
        except OSError as error:
            raise AtomClientError(f"Cannot read newsletter source: {source_path}. Pass --source or use the original project directory.") from error
        manifest_path = output_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                generation = old_manifest.get("generation")
                selected_pattern = selected_pattern or old_manifest.get("pattern")
                selected_style = selected_style or old_manifest.get("style", {}).get("profile_path") or old_manifest.get("style", {}).get("id")
                resolved_style = load_style_profile(selected_style) if selected_style else {}
                quality = resolved_style.get("quality_profile", {}) if isinstance(resolved_style, dict) else {}
                composition = resolved_style.get("composition_profile", {}) if isinstance(resolved_style, dict) else {}
                storyboard_style = (
                    "cinematic-premium-v2" if isinstance(quality, dict) and quality.get("id") == "premium"
                    else "data-newsroom" if isinstance(composition, dict) and composition.get("id") == "data-story"
                    else "cinematic-editorial"
                )
            except (OSError, json.JSONDecodeError):
                generation = None
        try:
            storyboard = load_storyboard(storyboard_path, source_text, args.source_url, storyboard_style)
        except StoryboardError as error:
            raise AtomClientError(str(error)) from error
        scene_plan_path = getattr(args, "scene_plan", None)
        if scene_plan_path is not None:
            try:
                scene_plan = _read_json_if_present(scene_plan_path)
            except (OSError, json.JSONDecodeError) as error:
                raise AtomClientError(f"Cannot read the approved Scene Plan: {scene_plan_path}") from error
            planned_scenes = scene_plan.get("scenes", []) if isinstance(scene_plan, dict) else []
            if not isinstance(planned_scenes, list) or not planned_scenes:
                raise AtomClientError("Scene Plan has no scene layout decisions")
            planned_by_id = {
                str(item.get("scene_id")): item
                for item in planned_scenes
                if isinstance(item, dict) and item.get("scene_id")
            }
            timeline_by_id = {"hook": "hook", "cta": "cta"}
            for scene in storyboard.get("scenes", []):
                if isinstance(scene, dict):
                    timeline_by_id[str(scene.get("id"))] = str(scene.get("id"))
            for scene_id, item in planned_by_id.items():
                if scene_id not in timeline_by_id:
                    continue
                layout = item.get("layout")
                if isinstance(layout, str) and layout and scene_id not in {"hook", "cta"}:
                    next(scene for scene in storyboard["scenes"] if str(scene.get("id")) == scene_id)["layout"] = layout
        asset_plan_path = output_dir / "asset-plan.json"
        if asset_plan_path.is_file():
            try:
                asset_plan = json.loads(asset_plan_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                asset_plan = {}
            if asset_plan.get("assets") and asset_plan.get("review_status") != "approved_by_operator":
                raise AtomClientError(f"Review generated images first: open {output_dir / 'asset-review.html'}, then run `atom skill scene-assets --input-dir {output_dir} --mark-reviewed`")
        selected_pattern = selected_pattern or "hook-story-cta"
        _write_json(output_dir / "storyboard.json", storyboard)
    try:
        selected_pattern = selected_pattern or "hook-story-cta"
        if selected_style is None:
            raise SceneError("Choose a visual direction first: run `atom skill style-preview`, review both boards, then pass --style cinematic-editorial or --style data-newsroom")
        result = compose_scene(storyboard, selected_pattern, output_dir, source_text=source_text, source_path=source_path, source_url=args.source_url or storyboard.get("source_url"), generation=generation, style_id=selected_style)
    except (SceneError, OSError) as error:
        raise AtomClientError(str(error)) from error
    factory_stage = getattr(args, "factory_stage", None)
    initial_factory_stage = factory_stage == "content.extract" or (factory_stage is None and args.newsletter is not None)
    _write_factory_story_artifacts(output_dir, storyboard, source_text, selected_style, initial=initial_factory_stage)
    result["draft"] = str(output_dir / "draft.json") if (output_dir / "draft.json").is_file() else None
    result["validation_attempts"] = generation.get("validation_attempts", []) if isinstance(generation, dict) else []
    return result


def render_scene_project(args: argparse.Namespace) -> dict[str, Any]:
    def progress(message: str) -> None:
        print(message, file=sys.stderr)
    try:
        provider = getattr(args, "provider", "local.cpu")
        if provider.startswith("remote."):
            project = build_hyperframes_project(args.input_dir, quality_scope=getattr(args, "quality_scope", None))
            return remote_hyperframes_render(project, args.output, provider, name=getattr(args, "name", None), fps=getattr(args, "fps", 30), quality=getattr(args, "quality", "high"))
        return render_scene(args.input_dir, args.output, args.preset, progress=progress)
    except (RenderError, HyperFramesRenderError) as error:
        raise AtomClientError(str(error)) from error


def render_factory_preview(args: argparse.Namespace, *, kind: str) -> dict[str, Any]:
    project = args.project_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    provider = getattr(args, "provider", "remote.gpu")
    if provider != "remote.gpu":
        raise AtomClientError(f"Factory {kind} previews require remote.gpu; local fallback is disabled")
    work = project / "intermediates"
    work.mkdir(parents=True, exist_ok=True)
    preview_video = work / f"{kind}-preview.mp4"
    result = render_scene_project(argparse.Namespace(
        input_dir=project, output=preview_video, provider=provider, preset="linkedin",
        quality="draft", name=getattr(args, "name", None), fps=2,
        quality_scope=f"{kind}-preview",
    ))
    review_dir = output_dir / "frames"
    try:
        review = scene_review(project, output_dir=review_dir, video_path=preview_video, quality_scope=f"{kind}-preview")
        if review.get("result") != "passed":
            raise AtomClientError(f"{kind.title()} preview failed deterministic scene checks")
        shutil.copy2(review_dir / "contact-sheet.png", output_dir / "contact-sheet.png")
        plan = _read_json_if_present(project / "scene-plan.json")
        components = _read_json_if_present(project / "scene-components" / "manifest.json")
        scenes = plan.get("scenes", []) if isinstance(plan.get("scenes"), list) else []
        component_hashes = {str(item.get("scene_id")): item.get("sha256") for item in components.get("components", []) if isinstance(item, dict)}
        frame_records = []
        for scene in scenes:
            if not isinstance(scene, dict):
                continue
            scene_id = str(scene.get("scene_id", ""))
            frame = next((review_dir / path.name for path in sorted(review_dir.glob("scene-*.png")) if scene_id in path.name), None)
            if frame is None or not frame.is_file() or frame.stat().st_size == 0:
                raise AtomClientError(f"Remote preview is missing a rendered frame for scene '{scene_id}'")
            target = output_dir / frame.name
            shutil.copy2(frame, target)
            frame_records.append({"scene_id": scene_id, "file": target.name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "component_sha256": component_hashes.get(scene_id)})
        execution_manifest_path = preview_video.with_suffix(".mp4.manifest.json")
        render_manifest = _read_json_if_present(execution_manifest_path)
        execution = render_manifest.get("execution", {}) if isinstance(render_manifest.get("execution"), dict) else {}
        requires_webgl = any(
            isinstance(scene, dict) and isinstance(scene.get("render_requirements"), dict)
            and scene["render_requirements"].get("webgl") is True
            for scene in plan.get("scenes", [])
        )
        renderer = str(execution.get("browser_renderer", ""))
        if requires_webgl and (execution.get("browser_gpu") != "hardware" or "NVIDIA" not in renderer.upper()):
            raise AtomClientError("A planned WebGL scene did not report hardware rendering on an NVIDIA GPU")
        video_sha = hashlib.sha256(preview_video.read_bytes()).hexdigest()
        if kind == "sequence":
            shutil.copy2(preview_video, output_dir / "sequence-preview.mp4")
        else:
            (output_dir / "review.html").write_bytes((review_dir / "contact-sheet.html").read_bytes())
        review_template = {
            "schema": f"atom.{kind}-review-submission/v1", "reviewer": "", "reviewer_model": "", "decision": "",
            "preview_sha256": video_sha,
            "scenes": [{"scene_id": item["scene_id"], "decision": "", "findings": [], "requested_changes": [], "patch": {}} for item in frame_records] if kind == "scene" else [],
            "findings": [], "scene_ids": [],
        }
        template_path = output_dir / "review-template.json"
        _write_json(template_path, review_template)
        manifest = {
            "schema": f"atom.{kind}-preview/v1", "status": "passed", "provider": provider,
            "render": {"path": "sequence-preview.mp4" if kind == "sequence" else "discarded-after-frame-extraction", "sha256": video_sha, "elapsed_ms": result.get("render_elapsed_ms"), "execution": execution, "returned_to_run": True, "server_retained_artifact": False},
            "frames": frame_records, "contact_sheet": "contact-sheet.png", "review_template": template_path.name,
            "duration_seconds": result.get("video", {}).get("duration_seconds"),
            "dimensions": {"width": result.get("width"), "height": result.get("height")},
        }
        _write_json(output_dir / "manifest.json", manifest)
        return {"status": "succeeded", "skill": f"{kind}-preview", "output_dir": str(output_dir), "manifest": str(output_dir / "manifest.json"), "scenes": len(frame_records), "provider": provider, "execution": execution}
    finally:
        preview_video.unlink(missing_ok=True)
        preview_video.with_suffix(".mp4.manifest.json").unlink(missing_ok=True)


def generate_scene_assets(args: argparse.Namespace, client: Optional[AtomClient] = None) -> dict[str, Any]:
    project = args.input_dir.expanduser().resolve()
    profile_rules: list[str] = []
    profile_imagery: dict = {}
    style_id = None
    try:
        manifest = json.loads((project / "manifest.json").read_text(encoding="utf-8"))
        style_id = manifest.get("style", {}).get("id")
        style_path = manifest.get("style", {}).get("profile_path")
    except (OSError, json.JSONDecodeError, AttributeError):
        style_path = None
    if style_id:
        try:
            profile_source: str | Path = (project / style_path) if isinstance(style_path, str) else style_id
            loaded_style = load_style_profile(profile_source)
            profile_rules = loaded_style["imagery"].get("prompt_rules", [])
            profile_imagery = dict(loaded_style["imagery"])
            quality = loaded_style.get("quality_profile", {})
            if isinstance(quality, dict) and quality.get("id") == "premium":
                style_id = "cinematic-premium-v2"
        except StyleError as error:
            raise AtomClientError(str(error)) from error
    generator = None
    if args.mark_reviewed:
        if args.force:
            raise AtomClientError("Do not combine --mark-reviewed and --force")
        try:
            return mark_scene_assets_reviewed(project)
        except (SceneAssetError, OSError) as error:
            raise AtomClientError(str(error)) from error
    if args.generate_missing or args.scene:
        if client is None:
            raise AtomClientError("Still-image generation needs a connected Atom server. Run: atom connect")
        generator = lambda prompt, path, width, height, steps: generate_image(client, prompt, path, width, height, steps)
    try:
        return build_scene_assets(project, generate_missing=args.generate_missing, scene_ids=[args.scene] if args.scene else None, force=args.force, generate=generator, style_prompt_rules=profile_rules, policy=profile_imagery, style_id=style_id, width=args.width, height=args.height, steps=args.steps)
    except (SceneAssetError, OSError) as error:
        raise AtomClientError(str(error)) from error
