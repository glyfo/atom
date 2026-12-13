#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Mac client for an Atom server."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import base64
import os
import re
import shutil
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

from motion_image import MotionImageError, render as render_motion_image
from local_skills import LocalSkillError, evaluate_audio, inspect_audio, linkedin_render_plan, script_to_captions, validate_video, verify_captions
from media_scene import PATTERNS, SceneError, compose as compose_scene
from media_render import RenderError, render as render_scene, requirements as media_render_requirements
from media_hyperframes import HyperFramesRenderError, build_hyperframes_project, hyperframes_executable, hyperframes_requirements
from media_effects import COMPONENTS as MEDIA_EFFECT_COMPONENTS, MediaEffectsError, RECIPES as MEDIA_EFFECT_RECIPES, apply_to_bundle as apply_media_effects
from media_style import StyleError, available_profiles, load_style_profile
from media_profiles import (
    MediaProfileError, available_compositions, available_formats, available_quality_profiles,
    COMPOSITION_DIR, FORMAT_DIR, QUALITY_DIR,
)
from media_motion import MotionDesignError, apply_skill as apply_motion_skill, evaluate_render as evaluate_motion_render
from brand_factory import BrandFactoryError, create_candidate as create_brand_candidate, approve_candidate as approve_brand_candidate
from media_style_preview import render_style_preview
from scene_assets import SceneAssetError, build_scene_assets, mark_scene_assets_reviewed
from media_audio import MediaAudioError, mix_audio
from media_tts import MediaTtsError, synthesize_narration
from voice_runtime import VoiceRuntimeError, install as install_voice_models, status as voice_models_status, synthesize as synthesize_voice, transcribe as transcribe_voice
from media_review import MediaReviewError, scene_review
from newsletter_factory_stages import build_scene_components, build_scene_plan
from newsletter_factory_reviews import consume_review_submission
from media_package import MediaPackageError, generate_thumbnail, package_video, VARIANTS as MEDIA_VARIANTS
from media_content import ContentAdaptError, create_deliverables, load_request
from newsletter_storyboard import (
    DEFAULT_DURATION_SECONDS,
    StoryboardError,
    build_prompt as build_storyboard_prompt,
    build_repair_prompt as build_storyboard_repair_prompt,
    load_storyboard,
    parse_response as parse_storyboard_response,
    source_metadata,
    source_quote_catalog,
    validate_storyboard,
)
from factory_runtime.runner import LocalRunner, RunError
from factory_runtime.definitions import DefinitionRepository
from atom_skill_registry import AtomSkillRegistry, AtomSkillRegistryError, SkillRequest, SkillResult

DEFAULT_PORT = 9077
DEFAULT_RUNTIME = "llama.cpp"
DEFAULT_MODEL = "lfm3-1.7b"
CLIENT_PACKAGE = "atom-cli"
CLIENT_VERSION = "0.5.43"
MIN_SERVER_VERSION = "0.4.26"
HYPERFRAMES_GPU_MIN_SERVER_VERSION = "0.4.35"
READY_TIMEOUT_SECONDS = 7200
MEDIA_RESPONSE_LIMIT = 384 * 1024 * 1024
HYPERFRAMES_OUTPUT_LIMIT = 256 * 1024 * 1024
TEST_PROFILES = {
    "quick": {
        "description": "small text and image checks; no GPU video generation",
        "image": {"width": 256, "height": 256, "steps": 4},
    },
    "benchmark": {
        "description": "image-focused benchmark; no GPU video generation",
        "image": {"width": 1024, "height": 576, "steps": 12},
    },
}
TEST_IMAGE_PROMPT = (
    "Create a cinematic 16:9 photorealistic travel-film still. A lone mountaineer in a vivid vermilion jacket stands on the right third of a knife-edge Himalayan ridge, seen from behind, looking toward a vast snow-covered summit. "
    "Jagged ice and wind-carved snow frame the foreground; a short line of prayer flags crosses the middle distance; layered peaks and a sea of clouds recede into atmospheric haze. "
    "Amber sunrise light strikes the summit while the valley stays deep blue. Show crisp ice texture, a clear subject silhouette, strong foreground-to-background depth, natural cinematic color, and open sky in the upper left. "
    "Photorealistic editorial photography. Keep the frame free of writing, letter shapes, numbers, signage, graphics, logos, and watermarks. No extra people."
)


class AtomClientError(Exception):
    pass


def _skill_result(payload: dict[str, object]) -> SkillResult:
    """Normalize existing Skill payloads for registry callers without changing CLI output."""
    paths: list[Path] = []
    for key in ("path", "output", "output_dir", "project_dir", "storyboard", "review", "plan", "manifest", "report_file"):
        value = payload.get(key)
        if isinstance(value, str):
            paths.append(Path(value))
    return SkillResult("succeeded", tuple(paths), {}, payload)


def atom_skill_registry() -> AtomSkillRegistry:
    """Return Atom's executable Skill registry using the existing implementations."""
    registry = AtomSkillRegistry()

    def request_args(request: SkillRequest) -> argparse.Namespace:
        return argparse.Namespace(**request.values)

    def register(name: str, handler: Callable[[argparse.Namespace], dict[str, object]]) -> None:
        registry.register(name, lambda request: _skill_result(handler(request_args(request))))

    register("image-to-motion", lambda args: generate_image_to_motion(args.input, args.output, args.duration, args.preset))
    register("motion-image", generate_remote_gpu_motion)
    register("scene-render", lambda args: render_scene_project(args))
    register("scene-review", lambda args: scene_review(args.input_dir, output_dir=args.output_dir, video_path=args.video))
    register("video-package", lambda args: package_video(args.input, args.review_dir, args.output_dir, human_reviewed=args.human_reviewed, timestamp_seconds=args.thumbnail_at, variants=args.alternate, subtitles_path=getattr(args, "subtitles", None)))
    register("thumbnail-generate", lambda args: generate_thumbnail(args.input, args.output, timestamp_seconds=args.timestamp))
    register("style-preview", lambda args: render_style_preview(args.style, args.output_dir))

    motion_commands = {
        "motion-typography": "motion.typography",
        "motion-transition": "motion.transition",
        "motion-camera": "motion.camera",
        "motion-composition": "motion.composition",
        "motion-graphics": "motion.graphics",
        "motion-effects": "motion.effects",
        "motion-choreography": "motion.choreography",
        "motion-scene": "motion.scene",
        "motion-synchronization": "motion.synchronization",
    }
    for command_name, skill_name in motion_commands.items():
        register(command_name, lambda args, selected=skill_name: apply_remote_motion_skill(args, selected))
    register("motion-evaluate", lambda args: evaluate_motion_render(args.input_dir, args.video, args.output_dir))

    def scene_assets(args: argparse.Namespace) -> dict[str, object]:
        client = client_for(args.name) if args.generate_missing or args.scene else None
        return generate_scene_assets(args, client)

    def scene_compose(args: argparse.Namespace) -> dict[str, object]:
        client = client_for(args.name) if args.newsletter is not None else None
        return compose_newsletter_project(args, client)

    register("scene-assets", scene_assets)
    register("scene-compose", scene_compose)
    register("content-extract", lambda args: extract_newsletter_content(args.newsletter, args.output, client_for(args.name)))
    def content_adapt(args: argparse.Namespace) -> dict[str, object]:
        generation_records: list[dict[str, object]] = []
        generation_error: str | None = None
        generation_succeeded = False
        def generate(prompt: str) -> str:
            try:
                response = generate_text(client_for(None), prompt, max_tokens=5000, chat_template_kwargs={"enable_thinking": False})
                text = str(response.get("output", {}).get("text", ""))
                generation_records.append({"model": response.get("model"), "usage": response.get("usage"), "prompt": prompt, "response": text})
                return text
            except Exception as error:
                generation_records.append({"prompt": prompt, "error": str(error)})
                raise
        trace_path = args.output_dir / "generation-trace.json"
        try:
            result = create_deliverables(
                request_path=args.request, source_path=args.source, brief_path=args.content_brief,
                treatment_path=args.treatment, output_dir=args.output_dir, generate=generate,
            )
            generation_succeeded = True
            result["trace"] = str(trace_path) if generation_records else None
            return result
        except ContentAdaptError as error:
            generation_error = str(error)
            raise AtomClientError(str(error)) from error
        except Exception as error:
            generation_error = str(error)
            raise
        finally:
            if generation_records:
                _write_json(trace_path, {
                    "schema": "atom.content-adaptation-trace/v1",
                    "status": "passed" if generation_succeeded else "failed",
                    "attempts": generation_records,
                    "error": generation_error,
                })
    register("content-adapt", content_adapt)
    register("scene-plan", lambda args: build_scene_plan(args.project_dir, target_duration_seconds=args.duration))
    register("scene-components", lambda args: build_scene_components(args.project_dir))
    register("scene-preview", lambda args: render_factory_preview(args, kind="scene"))
    register("sequence-preview", lambda args: render_factory_preview(args, kind="sequence"))
    register("scene-review-submit", lambda args: consume_review_submission(args.project_dir, args.evidence_path, args.output, kind="scene"))
    register("sequence-review-submit", lambda args: consume_review_submission(args.project_dir, args.evidence_path, args.output, kind="sequence"))
    def scene_effects(args: argparse.Namespace) -> dict[str, object]:
        payload = apply_media_effects(args.input_dir, recipe=args.recipe, effects_path=args.effects.expanduser() if args.effects else None)
        _write_factory_timeline_artifacts(args.input_dir.expanduser().resolve())
        return payload

    register("scene-effects", scene_effects)
    for component_name in MEDIA_EFFECT_COMPONENTS:
        register(component_name, apply_media_component)

    def local_utility(args: argparse.Namespace) -> dict[str, object]:
        try:
            if args.skill_command == "script-to-captions":
                return script_to_captions(args.input, args.output)
            if args.skill_command == "linkedin-render-plan":
                return linkedin_render_plan(args.input, args.output)
            if args.skill_command == "audio-inspect":
                return inspect_audio(args.input)
            if args.skill_command == "audio-mix":
                return mix_audio(args.input, args.voice, args.output, music=args.music, duration_policy=args.duration_policy, music_gain=args.music_gain)
            return validate_video(args.input)
        except LocalSkillError as error:
            raise AtomClientError(str(error)) from error

    for utility_name in ("script-to-captions", "linkedin-render-plan", "audio-inspect", "audio-mix", "video-validate"):
        register(utility_name, local_utility)

    def release_record(args: argparse.Namespace) -> dict[str, object]:
        package = args.package
        if not package.is_dir():
            raise AtomClientError(f"Delivery package is missing: {package}")
        _write_json(args.output, {"approved": True, "package": str(package)})
        return {"status": "succeeded", "skill": "release-record", "output": str(args.output)}

    register("release-record", release_record)

    def voice_generate(args: argparse.Namespace) -> dict[str, object]:
        if args.provided_voice is not None:
            source = args.provided_voice.expanduser().resolve()
            if not source.is_file() or source.stat().st_size == 0:
                raise AtomClientError(f"Supplied narration is missing or empty: {source}")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, args.output)
            return {"status": "succeeded", "skill": "voice-generate", "output": str(args.output), "source": "supplied"}
        narrative = json.loads(args.narrative.read_text(encoding="utf-8"))
        beats = narrative.get("beats", []) if isinstance(narrative, dict) else []
        if not isinstance(beats, list):
            raise AtomClientError("Narrative beats must be a list")
        opening = str(narrative.get("opening", "")).strip() if isinstance(narrative, dict) else ""
        closing = str(narrative.get("closing", "")).strip() if isinstance(narrative, dict) else ""
        text = " ".join(item for item in (opening, *(str(item).strip() for item in beats if str(item).strip()), closing) if item)
        try:
            readiness = voice_models_status(client_home())
            if readiness["ready"]:
                return synthesize_voice(client_home(), text, args.output, voice=args.voice, language=getattr(args, "language", "en"), rate=args.rate)
            if args.voice in {"af_heart", "ef_dora", "em_alex"}:
                raise VoiceRuntimeError("Kokoro voice models are not installed. Run `atom voice install` first.")
            return synthesize_narration(text, args.output, voice=args.voice, rate=args.rate)
        except VoiceRuntimeError as error:
            raise AtomClientError(str(error)) from error

    register("voice-generate", voice_generate)
    def audio_transcribe(args: argparse.Namespace) -> dict[str, object]:
        try:
            return transcribe_voice(client_home(), args.input, args.output, language=args.language)
        except VoiceRuntimeError as error:
            raise AtomClientError(str(error)) from error

    register("audio-transcribe", audio_transcribe)
    register("audio-evaluate", lambda args: evaluate_audio(args.input))
    register("captions-verify", lambda args: verify_captions(args.input, args.video))
    return registry


def client_home() -> Path:
    return Path(os.environ.get("ATOM_CLIENT_HOME", Path.home() / "Library" / "Application Support" / "Atom"))


def factory_runs_root() -> Path:
    """Return the human-browsable root for isolated Factory Runs."""
    return Path(os.environ.get("ATOM_RUNS_DIR", Path.home() / "agents" / "atom-run")).expanduser().resolve()


def config_path() -> Path:
    return client_home() / "connections.json"


def load_connections() -> dict[str, Any]:
    path = config_path()
    if not path.exists():
        return {"default": None, "nodes": {}}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise AtomClientError("Connection configuration is invalid")
    if isinstance(value.get("nodes"), dict):
        return {"default": value.get("default"), "nodes": value["nodes"]}
    # Migrate the first client format, where node names were top-level keys.
    nodes = {name: item for name, item in value.items() if isinstance(item, dict) and isinstance(item.get("url"), str)}
    return {"default": next(iter(nodes), None), "nodes": nodes}


def save_connections(value: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def factory_root() -> Path:
    """Return the Factory, Artifact, and Skill definitions shipped with Atom."""
    return Path(__file__).resolve().parent


def factory_runner(
    factory_id: str = "media", line_id: str = "newsletter-to-video", *, runs_root: Optional[Path] = None,
) -> LocalRunner:
    root = Path(__file__).resolve().parent
    selected_runs_root = (runs_root or factory_runs_root()).expanduser().resolve()
    definitions_root = factory_root().resolve()
    try:
        selected_runs_root.relative_to(definitions_root)
    except ValueError:
        pass
    else:
        raise AtomClientError("Factory Run output must be outside the Factory definitions directory")
    return LocalRunner.create(
        factory_root=factory_root(),
        runs_root=selected_runs_root,
        atom_root=root,
        binding_path=root / "factory_bindings" / "atom-local" / f"{line_id}.json",
        factory_id=factory_id,
        line_id=line_id,
        skill_registry=atom_skill_registry(),
    )


def _profile_input(value: Optional[str], directory: Path, default_id: str, label: str) -> tuple[str, Path]:
    """Resolve a shared catalog ID or a user-supplied profile JSON path."""
    selected = value or default_id
    candidate = Path(selected).expanduser()
    if candidate.is_file():
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise AtomClientError(f"Cannot read {label} profile: {candidate}") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), str) or not isinstance(payload.get("version"), str):
            raise AtomClientError(f"{label} profile file needs string id and version fields: {candidate}")
        return payload["id"], candidate.resolve()
    catalog_path = directory / f"{selected}.json"
    if catalog_path.is_file():
        return selected, catalog_path
    raise AtomClientError(f"Unknown {label} profile '{selected}'. Use a catalog ID or a profile JSON file.")


def factory_preflight(
    profile_id: Optional[str] = None, *, composition_id: Optional[str] = None,
    format_id: Optional[str] = None, quality_id: Optional[str] = None,
    factory_id: str = "media", line_id: str = "newsletter-to-video",
    brand_profile_path: Optional[Path] = None,
) -> dict[str, Any]:
    runner = factory_runner(factory_id, line_id)
    local = local_skills_status()
    commands = sorted({command for stage in runner.binding.stages.values() for command in stage.commands})
    remote_capabilities: dict[str, Any] = {}
    remote_services: dict[str, Any] = {}
    try:
        client = client_for(None)
        status = client.require("GET", "/status")
        raw = status.get("capabilities", {})
        remote_capabilities = raw if isinstance(raw, dict) else {}
        services = status.get("services", {})
        remote_services = services if isinstance(services, dict) else {}
        text_connected, text_error = True, None
    except (AtomClientError, AtomSkillRegistryError) as error:
        text_connected, text_error = False, str(error)
    remote_text_ready = text_connected and remote_capabilities.get("text") == "ready"
    brand_status = "not_selected"
    brand_error = None
    if brand_profile_path is not None:
        try:
            brand_payload = json.loads(brand_profile_path.expanduser().read_text(encoding="utf-8"))
            if not isinstance(brand_payload, dict) or brand_payload.get("schema") not in {None, "atom.brand-profile/v1"}:
                raise ValueError("unsupported Brand Profile schema")
            approval = brand_payload.get("approval", {})
            brand_status = approval.get("status", "approved") if isinstance(approval, dict) else "invalid"
            validation = brand_payload.get("validation", {})
            if isinstance(validation, dict) and validation.get("result") not in {None, "passed"}:
                brand_status = "needs_review"
            if brand_status != "approved":
                brand_error = f"Brand Profile status is {brand_status}"
        except (OSError, json.JSONDecodeError, ValueError) as error:
            brand_status, brand_error = "invalid", str(error)
    needs_renderer = any(
        command in {"scene-render", "scene-preview", "sequence-preview"}
        for stage in runner.binding.stages.values() for command in stage.commands
    )
    needs_images = any("scene-assets" in stage.commands for stage in runner.binding.stages.values())
    needs_text = any(command in {"content-extract", "scene-compose", "content-adapt"} for stage in runner.binding.stages.values() for command in stage.commands)
    render_binding = runner.binding.stages.get("video.render")
    render_provider = next((item.split("=", 1)[1] for item in (render_binding.arguments if render_binding else ()) if item.startswith("--provider=")), "local.cpu")
    required_render_providers = {
        argument.split("=", 1)[1]
        for stage in runner.binding.stages.values()
        for command in stage.commands
        if command in {"scene-render", "scene-preview", "sequence-preview"}
        for argument in stage.arguments
        if argument.startswith("--provider=")
    }
    if needs_renderer and not required_render_providers:
        required_render_providers.add(render_provider)
    renderer_requirements = local.get("scene-render", {}).get("requirements", {})
    requirements = renderer_requirements.get("hyperframes", {}) if isinstance(renderer_requirements, dict) else {}
    provider_readiness: dict[str, bool] = {}
    if any(provider.startswith("remote.") for provider in required_render_providers):
        rendering = remote_services.get("hyperframes", {})
        providers = rendering.get("providers", {}) if isinstance(rendering, dict) else {}
        provider_readiness = {provider: providers.get(provider, {}).get("status") == "ready" for provider in required_render_providers}
        render_ready = not needs_renderer or all(provider_readiness.values())
    else:
        provider_readiness = {render_provider: True} if not needs_renderer else {render_provider: False}
        render_ready = not needs_renderer or (bool(requirements) and all(value is True for value in requirements.values()))
    profiles = {name: render_ready for name in (*available_compositions(), *available_formats(), *available_quality_profiles())}
    legacy_aliases = {"cinematic-editorial": "editorial", "data-newsroom": "data-story", "cinematic-premium-v2": "editorial"}
    profiles.update({alias: profiles.get(target, False) for alias, target in legacy_aliases.items()})
    if profile_id:
        composition_id = composition_id or legacy_aliases.get(profile_id, composition_id)
        quality_id = quality_id or "premium"
    skills: dict[str, bool] = {}
    for name in commands:
        if name == "profile-resolve":
            skills[name] = True
        elif name in {"scene-compose", "content-extract", "content-adapt"}:
            skills[name] = remote_text_ready
        elif name == "scene-assets":
            skills[name] = "scene-assets" in (runner.skill_registry.names if runner.skill_registry else ()) and remote_capabilities.get("image") == "ready"
        elif name == "scene-render":
            skills[name] = render_ready
        elif name in {"scene-preview", "sequence-preview"}:
            skills[name] = render_ready
        elif name in {"scene-plan", "scene-components", "scene-review-submit", "sequence-review-submit"}:
            skills[name] = name in (runner.skill_registry.names if runner.skill_registry else ())
        elif name == "scene-review":
            skills[name] = name in (runner.skill_registry.names if runner.skill_registry else ()) and local.get(name, {}).get("status") == "ready"
        else:
            skills[name] = name in (runner.skill_registry.names if runner.skill_registry else ()) and local.get(name, {}).get("status") == "ready"
    profile_ids_valid = (composition_id is None or composition_id in available_compositions()) and (format_id is None or format_id in available_formats()) and (quality_id is None or quality_id in available_quality_profiles())
    selected_profiles_ready = render_ready and profile_ids_valid
    image_ready = not needs_images or remote_capabilities.get("image") == "ready"
    brand_ready = brand_profile_path is None or brand_status == "approved"
    result = "passed" if all(skills.values()) and (remote_text_ready or not needs_text) and selected_profiles_ready and image_ready and brand_ready else "blocked"
    return {
        "result": result,
        "factory_root": str(factory_root()),
        "runs_root": str(runner.store.root),
        "factory": runner.line.factory,
        "line": {"id": runner.line.id, "version": runner.line.version},
        "skills": skills,
        "profiles": profiles,
        "selected_profile": profile_id,
        "selected_inputs": {"composition": composition_id, "format": format_id, "quality": quality_id},
        "brand_profile": {"status": brand_status, "path": str(brand_profile_path) if brand_profile_path else None, "error": brand_error},
        "image_service": {"ready": remote_capabilities.get("image") == "ready" if needs_images else None},
        "render_service": {"provider": render_provider if needs_renderer else None, "required_providers": sorted(required_render_providers), "providers": provider_readiness, "ready": render_ready if needs_renderer else None},
        "text_service": {"connected": text_connected, "ready": remote_text_ready if needs_text else None, "execution": "atom-server", "error": text_error or ("Atom Server text inference is not ready" if needs_text and not remote_text_ready else None)},
        "execution": {"text_and_image_generation": "atom-server", "deterministic_scene_and_motion_planning": "local.cpu", "previews_and_master": "remote.gpu", "voice_synthesis": "local.cpu", "transcription_and_audio_assembly": "local.cpu"},
    }


def factory_doctor() -> dict[str, Any]:
    """Inspect Atom Server infrastructure without reading Factory definitions."""
    infrastructure: dict[str, Any] = {}
    failures: list[str] = []
    try:
        client = client_for(None)
        status = client.require("GET", "/status")
        infrastructure["status"] = status
    except (AtomClientError, AtomSkillRegistryError) as exception:
        return {
            "result": "blocked",
            "scope": "Atom Server infrastructure and runtime",
            "connected": False,
            "infrastructure": {},
            "error": str(exception),
        }
    for name, endpoint in (("system", "/system"), ("models", "/models")):
        try:
            infrastructure[name] = client.require("GET", endpoint)
        except AtomClientError as exception:
            failures.append(f"{endpoint}: {exception}")
    for name, endpoint in (("graphics", "/graphics/status"), ("skills", "/skills")):
        try:
            infrastructure[name] = client.require("GET", endpoint)
        except AtomClientError as exception:
            infrastructure[name] = {"status": "unavailable", "error": str(exception)}
    return {
        "result": "blocked" if failures else "passed",
        "scope": "Atom Server infrastructure and runtime",
        "connected": True,
        "infrastructure": infrastructure,
        "error": "; ".join(failures) or None,
    }


def keychain_store(name: str, token: str) -> None:
    try:
        subprocess.run(["security", "add-generic-password", "-U", "-s", "atom-cli", "-a", name, "-w", token], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise AtomClientError("Cannot save the Atom token in the macOS Keychain") from error


def keychain_read(name: str) -> str:
    try:
        result = subprocess.run(["security", "find-generic-password", "-s", "atom-cli", "-a", name, "-w"], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise AtomClientError(f"No token is saved for node: {name}") from error
    return result.stdout.strip()


class AtomClient:
    def __init__(self, base_url: str, token: str):
        self.base_url, self.token = base_url.rstrip("/"), token

    def request(self, method: str, path: str, payload: Optional[dict[str, Any]] = None) -> Tuple[int, dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            hyperframes_render = path == "/skills/run" and isinstance(payload, dict) and payload.get("skill") == "hyperframes.render"
            timeout = 14400 if path == "/video" or hyperframes_render else 300 if path in ("/image", "/skills/run", "/decide", "/run", "/v1/chat/completions") else 30
            with urllib.request.urlopen(request, timeout=timeout) as response:
                limit = MEDIA_RESPONSE_LIMIT if path in ("/image", "/video", "/skills/run") else 32 * 1024 * 1024
                raw = response.read(limit + 1)
                if len(raw) > limit:
                    raise AtomClientError("Atom response exceeds the media limit")
                return response.status, json.loads(raw or b"{}")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read() or b"{}")
            except json.JSONDecodeError as decode_error:
                raise AtomClientError(f"Atom returned HTTP {error.code} without JSON") from decode_error
        except (urllib.error.URLError, OSError) as error:
            raise AtomClientError(f"Cannot connect to Atom: {error}") from error

    def require(self, method: str, path: str, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        status, body = self.request(method, path, payload)
        if not 200 <= status < 300:
            message = body.get("error", {}).get("message", f"HTTP {status}")
            raise AtomClientError(str(message))
        return body


def apply_remote_motion_skill(args: argparse.Namespace, skill: str) -> dict[str, Any]:
    """Run a declarative motion Skill on Atom Server, then persist its returned artifacts locally."""
    root = Path(args.input_dir).expanduser().resolve()
    if getattr(args, "factory_execution", False):
        # Factory motion skills only construct deterministic frame-based plans.
        # Keep this CPU work beside the Line workspace; the actual HyperFrames
        # render remains explicitly remote.gpu. This also avoids relying on an
        # older server-side planner for timeline frame quantization.
        if skill == "motion.scene":
            (root / "motion-plan.json").unlink(missing_ok=True)
        try:
            result = apply_motion_skill(
                root, skill,
                config_path=Path(args.config).expanduser().resolve() if getattr(args, "config", None) else None,
                scene_id=getattr(args, "scene", None),
            )
        except MotionDesignError as error:
            raise AtomClientError(f"Local Factory motion planning failed: {error}") from error
        return {
            **result,
            "location": "local.cpu",
            "execution": {"provider": "local.cpu", "purpose": "deterministic motion planning"},
            "project_dir": str(root),
        }
    scene_file = root / "scene.json"
    if not scene_file.is_file():
        raise AtomClientError(f"Motion project not found: {scene_file}")
    plan_file = root / "motion-plan.json"
    previous_components: dict[str, Any] = {}
    if skill == "motion.scene":
        # Start a fresh design pass. A prior Run attempt may have left a partial
        # motion-plan in the project directory.
        plan_file.unlink(missing_ok=True)
    elif plan_file.is_file():
        try:
            prior_plan = json.loads(plan_file.read_text(encoding="utf-8"))
            if isinstance(prior_plan, dict) and isinstance(prior_plan.get("components"), dict):
                previous_components = prior_plan["components"]
        except (OSError, json.JSONDecodeError):
            previous_components = {}
    try:
        project = json.loads(scene_file.read_text(encoding="utf-8"))
        supplied_config = json.loads(Path(args.config).expanduser().read_text(encoding="utf-8")) if args.config else {}
        cues_file = root / "caption-cues.json"
        cues = json.loads(cues_file.read_text(encoding="utf-8")) if cues_file.is_file() else None
    except (OSError, json.JSONDecodeError) as error:
        raise AtomClientError(f"Could not read motion Skill inputs: {error}") from error
    if not isinstance(project, dict) or not isinstance(supplied_config, dict):
        raise AtomClientError("scene.json and motion config must contain JSON objects")
    if supplied_config:
        if supplied_config.get("schema") != "atom.motion-skill-config/v1":
            raise AtomClientError("Motion config must use schema atom.motion-skill-config/v1")
        if supplied_config.get("skill") not in (None, skill):
            raise AtomClientError(f"Motion config is for {supplied_config.get('skill')}, not {skill}")
        config = supplied_config.get("config", {})
    else:
        config = {}
    try:
        response = client_for(getattr(args, "name", None)).require("POST", "/skills/run", {
            "skill": skill,
            "input": {"project": project, "config": config, "scene_id": getattr(args, "scene", None), "caption_cues": cues},
        })
    except AtomClientError as error:
        if "HTTP 404" in str(error):
            raise AtomClientError("This Atom Server does not support remote motion Skills yet. Install server 0.4.26 on Windows, then run atom start.") from error
        raise
    output = response.get("output", {})
    updated_project, plan = output.get("project"), output.get("motion_plan")
    if not isinstance(updated_project, dict) or not isinstance(plan, dict):
        raise AtomClientError("Atom Server returned an invalid motion Skill artifact")
    if previous_components:
        current_components = plan.get("components", {})
        if not isinstance(current_components, dict):
            raise AtomClientError("Atom Server returned invalid motion component metadata")
        plan["components"] = {**previous_components, **current_components}
    temporary_scene, temporary_plan = scene_file.with_suffix(".json.atom-tmp"), plan_file.with_suffix(".json.atom-tmp")
    try:
        temporary_scene.write_text(json.dumps(updated_project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_plan.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_scene.replace(scene_file)
        temporary_plan.replace(plan_file)
    except OSError as error:
        temporary_scene.unlink(missing_ok=True)
        temporary_plan.unlink(missing_ok=True)
        raise AtomClientError(f"Could not save remote motion Skill artifacts: {error}") from error
    return {"status": "succeeded", "skill": skill, "location": response.get("execution", {}).get("location"), "execution": response.get("execution"), "project_dir": str(root), "motion_plan": str(plan_file), "schema": response.get("metadata", {}).get("schema")}


def pair_node(url: str, name: str, code: str) -> str:
    payload = json.dumps({"name": name, "code": code}).encode("utf-8")
    request = urllib.request.Request(url.rstrip("/") + "/pair", data=payload, method="POST", headers={"Content-Type": "application/json", "Cache-Control": "no-store"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read() or b"{}")
            message = body.get("error", {}).get("message", f"HTTP {error.code}")
        except json.JSONDecodeError:
            message = f"HTTP {error.code}"
        raise AtomClientError(str(message)) from error
    except (urllib.error.URLError, OSError) as error:
        raise AtomClientError(f"Cannot connect to Atom: {error}") from error
    token = body.get("token")
    if not isinstance(token, str) or len(token) < 24:
        raise AtomClientError("Atom returned no valid pairing token")
    return token


def connection_url(url: Optional[str], host: Optional[str], port: int) -> str:
    if url:
        return url.rstrip("/")
    if not 1 <= port <= 65535:
        raise AtomClientError("Atom server port must be between 1 and 65535")
    selected_host = host or input("Windows server IP: ").strip()
    if not selected_host:
        raise AtomClientError("Windows server IP is required")
    return f"http://{selected_host}:{port}"


def default_client_name() -> str:
    name = socket.gethostname().strip()
    return name[:64] if name else "mac"


def client_for(name: Optional[str]) -> AtomClient:
    connections = load_connections()
    selected = name or connections.get("default")
    connection = connections["nodes"].get(selected)
    if not connection or not isinstance(connection.get("url"), str):
        raise AtomClientError("No Atom node is configured. Run: atom connect")
    return AtomClient(connection["url"], keychain_read(str(selected)))


def check_image(client: AtomClient) -> dict[str, Any]:
    started = time.monotonic()
    response = client.require("POST", "/image", {"prompt": "A simple blue square on a clean white background", "width": 256, "height": 256, "steps": 4})
    data = response.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0].get("b64_json"), str):
        raise AtomClientError("Atom returned no generated image")
    try:
        image = base64.b64decode(data[0]["b64_json"], validate=True)
    except (ValueError, TypeError) as error:
        raise AtomClientError("Atom returned invalid image data") from error
    if len(image) < 16 or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AtomClientError("Atom did not return a valid PNG image")
    return {"result": "passed", "profile": response.get("profile"), "image_bytes": len(image), "latency_ms": round((time.monotonic() - started) * 1000)}


def generate_image(client: AtomClient, prompt: str, output: Path, width: int = 1024, height: int = 1024, steps: int = 8, seed: Optional[int] = None) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("An image prompt is required")
    image_input = {"prompt": prompt, "width": width, "height": height, "steps": steps}
    if seed is not None:
        image_input["seed"] = seed
    status, response = client.request("POST", "/skills/run", {"skill": "image.generate", "input": image_input})
    if status == 404:
        response = client.require("POST", "/image", image_input)
    elif not 200 <= status < 300:
        message = response.get("error", {}).get("message", f"HTTP {status}")
        raise AtomClientError(str(message))
    try:
        image_data = base64.b64decode(response["data"][0]["b64_json"], validate=True)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise AtomClientError("Atom returned invalid image data") from error
    if not image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AtomClientError("Atom returned an invalid PNG")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(image_data)
    result = {"result": "saved", "profile": response.get("profile"), "file": str(output), "bytes": len(image_data), "execution": response.get("execution", {})}
    if isinstance(response.get("seed"), int): result["seed"] = response["seed"]
    if isinstance(response.get("resolved_seed"), int): result["resolved_seed"] = response["resolved_seed"]
    return result


def generate_remote_gpu_motion(args: argparse.Namespace) -> dict[str, Any]:
    """Render deterministic image-motion frames on the Windows GPU and retrieve the frame artifact."""
    source = Path(args.input).expanduser().resolve()
    if not source.is_file():
        raise AtomClientError(f"Input image does not exist: {source}")
    image_bytes = source.read_bytes()
    if not image_bytes or len(image_bytes) > 12 * 1024 * 1024:
        raise AtomClientError("Input image must be nonempty and at most 12 MB")
    import mimetypes
    mime = mimetypes.guess_type(source.name)[0]
    if mime not in {"image/png", "image/jpeg", "image/webp"}:
        raise AtomClientError("Input must be a PNG, JPEG, or WebP image")
    output_dir = Path(args.output_dir).expanduser().resolve()
    try:
        response = client_for(getattr(args, "name", None)).require("POST", "/skills/run", {
            "skill": "motion.image",
            "input": {"image": f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}", "width": args.width, "height": args.height, "frames": args.frames, "fps": args.fps, "motion": args.motion},
        })
    except AtomClientError as error:
        if "HTTP 404" in str(error):
            raise AtomClientError("The Windows Atom Server needs server 0.4.26 before GPU motion is available. Install it, then run atom start.") from error
        raise
    artifact = response.get("artifact", {})
    encoded = artifact.get("data_b64")
    if not isinstance(encoded, str):
        raise AtomClientError("Atom Server returned no GPU frame archive")
    try:
        archive_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise AtomClientError("Atom Server returned an invalid frame archive") from error
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "frames.zip"
    archive_path.write_bytes(archive_bytes)
    frames_dir = output_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if not names or any(Path(name).is_absolute() or ".." in Path(name).parts or not name.startswith("frames/frame-") or not name.endswith(".png") for name in names):
                raise AtomClientError("Atom Server returned an unsafe frame archive")
            archive.extractall(output_dir)
    except (OSError, zipfile.BadZipFile) as error:
        raise AtomClientError(f"Could not extract GPU frames: {error}") from error
    manifest = {key: value for key, value in response.items() if key != "artifact"}
    manifest["artifact"] = {key: value for key, value in artifact.items() if key != "data_b64"}
    manifest["artifact"]["archive"] = str(archive_path)
    manifest["artifact"]["frames_dir"] = str(frames_dir)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "succeeded", "skill": "motion.image", "execution": response.get("execution"), "frames": artifact.get("frames"), "archive": str(archive_path), "frames_dir": str(frames_dir), "manifest": str(manifest_path)}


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


def run_prompt_to_motion_test(client: AtomClient, output_dir: Path) -> dict[str, Any]:
    """Prove the two-Skill prompt-to-image then image-to-motion pipeline."""
    started = time.monotonic()
    run_dir = output_dir / "run-1"
    generated = generate_image(client, TEST_IMAGE_PROMPT, run_dir / "image.png", 1024, 576, 12)
    result = generate_image_to_motion(Path(generated["file"]), run_dir / "video.mp4")
    manifest = {
        "schema": "atom.skill.test/v1",
        "result": "passed",
        "pipeline": ["prompt-to-image", "image-to-motion"],
        "artifacts": {"image": result["image"], "video": result["video"]},
        "provenance": {"image_skill": "prompt-to-image", "image_profile": generated.get("profile"), **result["provenance"]},
        "elapsed_ms": round((time.monotonic() - started) * 1000),
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {**manifest, "manifest_file": str(manifest_path)}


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
    from media_scene import _render_html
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


def skills_status(client: AtomClient) -> dict[str, Any]:
    remote = client.require("GET", "/status").get("capabilities", {})
    image_ready = remote.get("image") == "ready"
    try:
        catalog = client.require("GET", "/skills").get("skills", [])
    except AtomClientError:
        catalog = []
    by_id = {item.get("id"): item for item in catalog if isinstance(item, dict)}
    remote_skills = {"prompt-to-image": {"status": "ready" if image_ready else "blocked", "location": "windows-gpu", "backend": "stable-diffusion.cpp/cuda"}}
    for skill_id, command in {
        "motion.typography": "motion-typography", "motion.transition": "motion-transition",
        "motion.camera": "motion-camera", "motion.composition": "motion-composition",
        "motion.graphics": "motion-graphics", "motion.effects": "motion-effects",
        "motion.choreography": "motion-choreography", "motion.scene": "motion-scene",
        "motion.synchronization": "motion-synchronization", "motion.image": "motion-image",
    }.items():
        item = by_id.get(skill_id)
        if item:
            remote_skills[command] = {key: item.get(key) for key in ("status", "location", "backend")}
        else:
            remote_skills[command] = {"status": "blocked", "location": "server-update-required", "backend": "Atom Server 0.4.26"}
    local_skills = local_skills_status()
    local_skills.update(remote_skills)
    return {"skills": {
        **local_skills,
    }}


def status_details(client: AtomClient) -> dict[str, Any]:
    report = {"status": client.require("GET", "/status"), "system": client.require("GET", "/system"), "models": client.require("GET", "/models")}
    try:
        report["graphics"] = client.require("GET", "/graphics/status")
    except AtomClientError:
        report["graphics"] = {"status": "not-installed", "gpu_accelerated": False, "reason": "Update Atom Server to enable remote GPU motion."}
    # Probe first so the following catalog request can report motion.image accurately
    # on the first status-details call instead of requiring a second refresh.
    report.update(skills_status(client))
    return report


def generate_video(client: AtomClient, prompt: str, output: Path, width: int = 832, height: int = 480, frames: int = 33, fps: int = 16, steps: int = 20, announce: bool = True, input_image: Optional[Path] = None) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("A video prompt is required")
    if announce:
        print("Generating video. This can take several minutes.", file=sys.stderr)
    request = {"prompt": prompt, "width": width, "height": height, "video_frames": frames, "fps": fps, "steps": steps}
    input_metadata = None
    if input_image is not None:
        if not input_image.is_file():
            raise AtomClientError(f"Input image does not exist: {input_image}")
        status, video_status = client.request("GET", "/video/status")
        if status == 404:
            raise AtomClientError("Image-to-video requires an updated Atom server. Update the Windows server, then run atom start.")
        if not 200 <= status < 300:
            message = video_status.get("error", {}).get("message", f"HTTP {status}")
            raise AtomClientError(f"Could not check image-to-video readiness: {message}")
        if video_status.get("tasks", {}).get("image_to_video") != "ready":
            raise AtomClientError("Image-to-video is not ready. Run atom start on the Windows server.")
        image_data = input_image.read_bytes()
        if len(image_data) > 12 * 1024 * 1024:
            raise AtomClientError("Input image must be no larger than 12 MB")
        if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
            mime_type = "image/png"
        elif image_data.startswith(b"\xff\xd8\xff"):
            mime_type = "image/jpeg"
        else:
            raise AtomClientError("Input image must be a PNG or JPEG")
        request["init_image"] = base64.b64encode(image_data).decode("ascii")
        input_metadata = {
            "path": str(input_image), "bytes": len(image_data),
            "sha256": hashlib.sha256(image_data).hexdigest(), "mime_type": mime_type,
        }
    response = client.require("POST", "/video", request)
    try:
        video_data = base64.b64decode(response["b64_json"], validate=True)
    except (KeyError, TypeError, ValueError) as error:
        raise AtomClientError("Atom returned invalid video data") from error
    if len(video_data) < 16 or not video_data.startswith(b"\x1a\x45\xdf\xa3"):
        raise AtomClientError("Atom returned an invalid WebM video")
    output = output if output.suffix.lower() == ".webm" else output.with_suffix(".webm")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(video_data)
    result = {"result": "saved", "profile": response.get("profile"), "file": str(output), "bytes": len(video_data), "fps": response.get("fps", fps), "frames": response.get("frame_count", frames)}
    if input_metadata:
        result["input_image"] = input_metadata
    return result


def generate_text(
    client: AtomClient,
    prompt: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 1024,
    chat_template_kwargs: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    if not prompt.strip():
        raise AtomClientError("A text prompt is required")
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False, "max_tokens": max_tokens}
    if chat_template_kwargs:
        payload["chat_template_kwargs"] = chat_template_kwargs
    response = client.require("POST", "/v1/chat/completions", payload)
    try:
        text = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise AtomClientError("Atom returned an invalid text-generation response") from error
    return {"model": model, "output": {"text": text}, "status": "completed", "usage": response.get("usage")}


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
    _write_json(output_dir / "video-blueprint.json", {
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


def _zip_hyperframes_project(project_dir: Path) -> bytes:
    root = project_dir.expanduser().resolve()
    if not root.is_dir() or not (root / "index.html").is_file():
        raise AtomClientError("HyperFrames project must be a directory with index.html at its root")
    archive_buffer = io.BytesIO()
    ignored = {".git", ".cache", ".hyperframes", "__pycache__"}
    try:
        with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            count = 0
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or any(part in ignored for part in path.relative_to(root).parts):
                    continue
                relative = path.relative_to(root).as_posix()
                archive.write(path, relative)
                count += 1
                if count > 512:
                    raise AtomClientError("HyperFrames project contains more than 512 files")
                if archive_buffer.tell() > 64 * 1024 * 1024:
                    raise AtomClientError("Compressed HyperFrames project exceeds the 64 MB transfer limit")
    except OSError as error:
        raise AtomClientError(f"Could not package HyperFrames project: {error}") from error
    payload = archive_buffer.getvalue()
    if len(payload) > 64 * 1024 * 1024:
        raise AtomClientError("Compressed HyperFrames project exceeds the 64 MB transfer limit")
    return payload


def require_hyperframes_gpu_server(status: dict[str, Any]) -> None:
    server_version = str((status.get("server") or {}).get("version", ""))
    try:
        installed = tuple(int(part) for part in server_version.split("."))
        required = tuple(int(part) for part in HYPERFRAMES_GPU_MIN_SERVER_VERSION.split("."))
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {server_version!r}") from error
    if installed < required:
        raise AtomClientError(
            f"Remote GPU rendering needs Atom Server {HYPERFRAMES_GPU_MIN_SERVER_VERSION} or later for large HyperFrames artifacts and the validated screenshot capture path; this node reports {server_version or 'unknown'}. Reinstall the server on Windows and run `atom start`."
        )


def require_hyperframes_render_server(status: dict[str, Any], provider: str) -> None:
    """Require the server release that supports production-sized render transfers."""
    server_version = str((status.get("server") or {}).get("version", ""))
    try:
        installed = tuple(int(part) for part in server_version.split("."))
        required = tuple(int(part) for part in HYPERFRAMES_GPU_MIN_SERVER_VERSION.split("."))
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {server_version!r}") from error
    if installed < required:
        raise AtomClientError(
            f"{provider} HyperFrames rendering needs Atom Server {HYPERFRAMES_GPU_MIN_SERVER_VERSION} or later for production-sized video transfers; this node reports {server_version or 'unknown'}. Reinstall the server on Windows and run `atom start`."
        )


def remote_hyperframes_render(
    project_dir: Path, output: Path, provider: str, *, name: Optional[str] = None,
    fps: int = 30, quality: str = "high", max_render_ms: int = 4 * 60 * 60 * 1000,
) -> dict[str, Any]:
    """Send a portable native HyperFrames project, receive its MP4, and persist only locally."""
    project_zip = _zip_hyperframes_project(project_dir)
    client = client_for(name)
    try:
        require_hyperframes_render_server(client.require("GET", "/status"), provider)
        response = client.require("POST", "/skills/run", {"skill": "hyperframes.render", "input": {
            "provider": provider, "project_zip_b64": base64.b64encode(project_zip).decode("ascii"),
            "entry_file": "index.html", "fps": fps, "quality": quality, "max_render_ms": max_render_ms,
        }})
    except AtomClientError as error:
        raise AtomClientError(f"Remote HyperFrames render failed on {provider}: {error}") from error
    artifact = response.get("artifact", {})
    encoded = artifact.get("data_b64") if isinstance(artifact, dict) else None
    if not isinstance(encoded, str):
        raise AtomClientError("Atom Server returned no rendered video artifact")
    try:
        video_bytes = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as error:
        raise AtomClientError("Atom Server returned an invalid video artifact") from error
    if not video_bytes:
        raise AtomClientError("Atom Server returned an empty rendered video")
    if len(video_bytes) > HYPERFRAMES_OUTPUT_LIMIT:
        actual_mib = len(video_bytes) / (1024 * 1024)
        limit_mib = HYPERFRAMES_OUTPUT_LIMIT / (1024 * 1024)
        raise AtomClientError(f"Rendered video is {actual_mib:.1f} MiB; the Atom HyperFrames transfer limit is {limit_mib:.0f} MiB")
    server_hash = response.get("manifest", {}).get("output_sha256") if isinstance(response.get("manifest"), dict) else None
    if isinstance(server_hash, str) and hashlib.sha256(video_bytes).hexdigest() != server_hash:
        raise AtomClientError("Rendered video failed its transfer checksum")
    destination = output.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".atom-transfer-" + uuid.uuid4().hex)
    try:
        temporary.write_bytes(video_bytes)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    manifest = {key: value for key, value in response.items() if key != "artifact"}
    manifest["artifact"] = {key: value for key, value in artifact.items() if key != "data_b64"}
    manifest["transfer"] = {"project_bytes": len(project_zip), "video_bytes": len(video_bytes), "server_retains_artifacts": False}
    manifest_path = destination.with_suffix(destination.suffix + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    video = response.get("video", {})
    return {"path": str(destination), "width": video.get("width"), "height": video.get("height"), "render_elapsed_ms": response.get("execution", {}).get("elapsed_ms"), "execution": response.get("execution", {}), "manifest": str(manifest_path), "video": video, "provider": provider}


def generate_scene_assets(args: argparse.Namespace, client: Optional[AtomClient] = None) -> dict[str, Any]:
    project = args.input_dir.expanduser().resolve()
    profile_rules: list[str] = []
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
        return build_scene_assets(project, generate_missing=args.generate_missing, scene_ids=[args.scene] if args.scene else None, force=args.force, generate=generator, style_prompt_rules=profile_rules, style_id=style_id, width=args.width, height=args.height, steps=args.steps)
    except (SceneAssetError, OSError) as error:
        raise AtomClientError(str(error)) from error


def generate_code(client: AtomClient, prompt: str, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    return generate_text(client, prompt, model)


def decide(client: AtomClient, state: str, questions: dict[str, Any], model: str = "d1-3b") -> dict[str, Any]:
    if not questions:
        raise AtomClientError("Decision questions must be a nonempty JSON object")
    return client.require("POST", "/decide", {"model": model, "state": state, "questions": questions})


def extract(client: AtomClient, document: str, template: dict[str, Any]) -> dict[str, Any]:
    if not document.strip():
        raise AtomClientError("An extraction document is required")
    if not template:
        raise AtomClientError("An extraction template is required")
    return client.require("POST", "/extract", {"document": document, "template": template})


def otlp_attribute(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool): encoded = {"boolValue": value}
    elif isinstance(value, int): encoded = {"intValue": str(value)}
    elif isinstance(value, float): encoded = {"doubleValue": value}
    else: encoded = {"stringValue": str(value)}
    return {"key": key, "value": encoded}


def trace_span(trace_id: str, span_id: str, parent_span_id: str, name: str, start_ns: int, end_ns: int, attributes: dict[str, Any], error: Optional[Exception] = None) -> dict[str, Any]:
    if error:
        attributes = {**attributes, "error.type": type(error).__name__, "error.message": str(error)}
    return {
        "traceId": trace_id, "spanId": span_id, "parentSpanId": parent_span_id, "name": name, "kind": 3,
        "startTimeUnixNano": str(start_ns), "endTimeUnixNano": str(end_ns),
        "attributes": [otlp_attribute(key, value) for key, value in attributes.items()],
        "status": {"code": 2 if error else 1, "message": str(error) if error else ""},
    }


def write_test_trace(output_dir: Path, trace_id: str, root_span_id: str, started_ns: int, ended_ns: int, profile_name: str, client: AtomClient, spans: list[dict[str, Any]], error: Optional[Exception] = None) -> Path:
    base_url = getattr(client, "base_url", "")
    endpoint = urllib.parse.urlparse(base_url if isinstance(base_url, str) else "")
    root_attributes = {
        "gen_ai.provider.name": "atom", "gen_ai.operation.name": "skill-test", "atom.test.profile": profile_name,
        "atom.result": "failed" if error else "passed", "server.address": endpoint.hostname or "", "server.port": endpoint.port or 80,
    }
    root = trace_span(trace_id, root_span_id, "", "atom.test", started_ns, ended_ns, root_attributes, error)
    document = {
        "resourceSpans": [{
            "resource": {"attributes": [otlp_attribute("service.name", "atom-cli"), otlp_attribute("service.version", CLIENT_VERSION)]},
            "scopeSpans": [{"scope": {"name": "atom.test", "version": "1.0"}, "spans": [root, *spans]}],
        }],
        "atom": {"trace_format": "otlp-json", "trace_id": trace_id, "profile": profile_name},
    }
    path = output_dir / "trace.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def artifact_metadata(path: Path, output_dir: Path) -> dict[str, Any]:
    resolved_path = path.resolve()
    resolved_output_dir = output_dir.resolve()
    return {
        "path": resolved_path.relative_to(resolved_output_dir).as_posix(),
        "bytes": resolved_path.stat().st_size,
        "sha256": hashlib.sha256(resolved_path.read_bytes()).hexdigest(),
    }


def write_test_manifest(output_dir: Path, report: dict[str, Any]) -> Path:
    runs = []
    for iteration in report["iterations"]:
        run_number = iteration["run"]
        run_dir = output_dir / f"run-{run_number}"
        runs.append({
            "id": f"run-{run_number}",
            "status": "passed" if all(check.get("passed") for check in iteration["checks"].values()) else "failed",
            "checks": iteration["checks"],
            "artifacts": {
                "image": artifact_metadata(run_dir / "image.png", output_dir),
            },
        })
    document = {
        "schema": "atom.test.manifest/v1",
        "result": report["result"],
        "profile": report["profile"],
        "runs": runs,
        "summary": report["summary"],
        "quality_scope": "deterministic_contract_checks_only",
        "total_elapsed_ms": report["total_elapsed_ms"],
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": report["trace_id"]},
    }
    path = output_dir / "manifest.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def write_test_failure_manifest(output_dir: Path, profile_name: str, trace_id: str, error: Exception) -> Path:
    document = {
        "schema": "atom.test.manifest/v1",
        "result": "failed",
        "profile": profile_name,
        "runs": [],
        "error": {"type": type(error).__name__, "message": str(error)},
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": trace_id},
    }
    path = output_dir / "manifest.json"
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return path


def preflight_skill_test(client: AtomClient) -> None:
    status = client.require("GET", "/status")
    server = status.get("server", {}) if isinstance(status, dict) else {}
    server_version = server.get("version") if isinstance(server, dict) else None
    try:
        installed_version = tuple(int(part) for part in str(server_version).split("."))
        minimum_version = tuple(int(part) for part in MIN_SERVER_VERSION.split("."))
    except ValueError:
        installed_version = ()
        minimum_version = tuple(int(part) for part in MIN_SERVER_VERSION.split("."))
    if installed_version < minimum_version:
        raise AtomClientError(f"Atom server {server_version or 'unknown'} is too old for remote Skills. Install server {MIN_SERVER_VERSION} on Windows, then run atom start.")

    capabilities = status.get("capabilities", {}) if isinstance(status, dict) else {}
    required_capabilities = ("text", "code", "decision", "extraction", "image")
    blocked = [name.replace("_", "-") for name in required_capabilities if capabilities.get(name) != "ready"]
    if blocked:
        raise AtomClientError("Skills are not ready: " + ", ".join(blocked) + ". Run atom start on the Windows server, then check atom status.")


def artifact_trace_attributes(result: dict[str, Any]) -> dict[str, Any]:
    attributes: dict[str, Any] = {}
    output = result.get("output") if isinstance(result.get("output"), dict) else {}
    if isinstance(output.get("text"), str):
        attributes["gen_ai.output.messages"] = output["text"]
    if isinstance(result.get("decisions"), dict):
        attributes["atom.response.decisions"] = json.dumps(result["decisions"], ensure_ascii=False, sort_keys=True)
        usage = result["decisions"].get("usage")
        if isinstance(usage, dict):
            attributes["atom.usage.raw"] = json.dumps(usage, ensure_ascii=False, sort_keys=True)
            positive = 0
            supplied = 0
            for source, target in (("input_tokens", "gen_ai.usage.input_tokens"), ("output_tokens", "gen_ai.usage.output_tokens")):
                value = usage.get(source)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    supplied += 1
                    if value > 0:
                        attributes[target] = value
                        positive += 1
            attributes["atom.usage.status"] = "reported" if supplied == 2 and positive == 2 else "partial" if positive else "zero_reported"
            if isinstance(usage.get("source"), str):
                attributes["atom.usage.source"] = usage["source"]
        else:
            attributes["atom.usage.status"] = "unavailable"
    if isinstance(output.get("data"), (dict, list)):
        attributes["atom.response.extraction"] = json.dumps(output["data"], ensure_ascii=False, sort_keys=True)
    usage = result.get("usage")
    if isinstance(usage, dict):
        attributes["atom.usage.raw"] = json.dumps(usage, ensure_ascii=False, sort_keys=True)
        positive = 0
        supplied = 0
        for source, target in (("prompt_tokens", "gen_ai.usage.input_tokens"), ("completion_tokens", "gen_ai.usage.output_tokens"), ("total_tokens", "gen_ai.usage.total_tokens")):
            value = usage.get(source)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                supplied += 1
                if value > 0:
                    attributes[target] = value
                    positive += 1
        attributes["atom.usage.status"] = "reported" if supplied == 3 and positive == 3 else "partial" if positive else "zero_reported"
        if isinstance(usage.get("source"), str):
            attributes["atom.usage.source"] = usage["source"]
        performance = usage.get("performance") if isinstance(usage.get("performance"), dict) else {}
        if isinstance(performance.get("server_elapsed_ms"), int):
            attributes["atom.server.elapsed_ms"] = performance["server_elapsed_ms"]
        if isinstance(performance.get("gpu"), dict):
            attributes["atom.gpu.metrics"] = json.dumps(performance["gpu"], ensure_ascii=False, sort_keys=True)
        timings = usage.get("runtime_timings") if isinstance(usage.get("runtime_timings"), dict) else {}
        for source, target in (("prompt_per_second", "atom.performance.prompt_tokens_per_second"), ("predicted_per_second", "atom.performance.output_tokens_per_second")):
            if isinstance(timings.get(source), (int, float)):
                attributes[target] = timings[source]
        if timings:
            attributes["atom.performance.runtime_timings"] = json.dumps(timings, sort_keys=True)
    elif not isinstance(result.get("decisions"), dict):
        attributes["atom.usage.status"] = "unavailable"
    if isinstance(result.get("model"), str): attributes["gen_ai.response.model"] = result["model"]
    if isinstance(result.get("profile"), str): attributes["gen_ai.response.model"] = result["profile"]
    if isinstance(result.get("seed"), int): attributes["atom.image.seed"] = result["seed"]
    if isinstance(result.get("resolved_seed"), int): attributes["atom.image.resolved_seed"] = result["resolved_seed"]
    execution = result.get("execution") if isinstance(result.get("execution"), dict) else {}
    if isinstance(execution.get("elapsed_ms"), int): attributes["atom.server.elapsed_ms"] = execution["elapsed_ms"]
    if isinstance(execution.get("backend"), str): attributes["atom.execution.backend"] = execution["backend"]
    if isinstance(execution.get("gpu"), dict):
        attributes["atom.gpu.metrics"] = json.dumps(execution["gpu"], ensure_ascii=False, sort_keys=True)
    if isinstance(execution.get("resource_policy"), dict):
        attributes["atom.gpu.resource_policy"] = json.dumps(execution["resource_policy"], ensure_ascii=False, sort_keys=True)
    input_image = result.get("input_image") if isinstance(result.get("input_image"), dict) else None
    if input_image:
        attributes["atom.video.input_image.path"] = input_image.get("path", "")
        attributes["atom.video.input_image.bytes"] = input_image.get("bytes", 0)
        attributes["atom.video.input_image.sha256"] = input_image.get("sha256", "")
        attributes["atom.video.input_image.mime_type"] = input_image.get("mime_type", "")
    file_name = result.get("file")
    if isinstance(file_name, str):
        artifact = Path(file_name)
        if artifact.is_file():
            attributes["atom.output.path"] = str(artifact)
            attributes["atom.output.bytes"] = artifact.stat().st_size
            attributes["atom.output.sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
    return attributes


def gpu_response_record(
    output_dir: Path,
    run_number: int,
    capability: str,
    prompt: str,
    result: Optional[dict[str, Any]],
    status: str,
    elapsed_ms: int,
    *,
    model: Optional[str] = None,
    parameters: Optional[dict[str, Any]] = None,
    error: Optional[str] = None,
) -> dict[str, Any]:
    """Build a portable benchmark record without embedding image bytes."""
    response = dict(result) if isinstance(result, dict) else None
    artifact = None
    if response and isinstance(response.get("file"), str):
        path = Path(response["file"]).expanduser().resolve()
        if path.is_file():
            try:
                relative_path = path.relative_to(output_dir.resolve())
            except ValueError as exception:
                raise AtomClientError("GPU test response artifacts must remain inside the output directory") from exception
            artifact = artifact_metadata(path, output_dir)
            response["file"] = relative_path.as_posix()
            response["artifact"] = artifact
    usage = response.get("usage") if response and isinstance(response.get("usage"), dict) else None
    if response and isinstance(response.get("decisions"), dict):
        usage = response["decisions"].get("usage") if isinstance(response["decisions"].get("usage"), dict) else None
    usage_status = artifact_trace_attributes(result or {}).get("atom.usage.status", "unavailable")
    return {
        "run": run_number,
        "capability": capability,
        "status": status,
        "elapsed_ms": elapsed_ms,
        "model": {"requested": model, "returned": (result or {}).get("model") or (result or {}).get("profile")},
        "input": {"messages": prompt},
        "parameters": parameters or {},
        "output": response,
        "usage": {"status": usage_status, "reported": usage},
        "artifact": artifact,
        **({"error": error} if error else {}),
    }


def evaluate_test_output(capability: str, result: dict[str, Any]) -> dict[str, Any]:
    """Apply deterministic contract checks; this does not score subjective quality."""
    checks: dict[str, Any] = {}
    if capability in ("text", "code"):
        value = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else None
        checks["nonempty_text"] = isinstance(value, str) and bool(value.strip())
        if capability == "text":
            normalized = value.lower() if isinstance(value, str) else ""
            bullets = [line for line in normalized.splitlines() if line.strip().startswith(("- ", "* ", "• "))]
            checks["three_bullet_summary"] = len(bullets) >= 3
            checks["duration_preserved"] = "12" in normalized and ("minute" in normalized or "min" in normalized)
            checks["payment_impact_preserved"] = bool(re.search(r"\b8\s*%", normalized) or "8 percent" in normalized or "eight percent" in normalized) and "payment" in normalized
            # Accept common inflections and faithful paraphrases (for example,
            # "retries restored most orders"). This is a factual-preservation
            # check, not a required phrase match.
            checks["recovery_preserved"] = (
                ("retr" in normalized or "recover" in normalized or "restor" in normalized)
                and ("most" in normalized or "majority" in normalized)
            )
            checks["no_data_loss_preserved"] = "data" in normalized and ("no" in normalized or "not" in normalized) and ("lost" in normalized or "loss" in normalized)
        if capability == "code":
            import ast
            source = value.strip() if isinstance(value, str) else ""
            if source.startswith("```"):
                source = source.split("\n", 1)[-1].rsplit("```", 1)[0]
            source = source.strip()
            try:
                tree = ast.parse(source)
                functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "square"]
                checks["valid_python"] = True
                function = functions[0] if functions else None
                checks["defines_square_function"] = function is not None and len(function.args.args) == 1 and function.args.args[0].arg == "number"
                checks["has_type_hint"] = bool(function and function.returns and function.args.args[0].annotation)
                checks["has_docstring"] = bool(function and function.body and isinstance(function.body[0], ast.Expr) and isinstance(function.body[0].value, ast.Constant) and isinstance(function.body[0].value.value, str))
                expression = function.body[-1].value if function and function.body and isinstance(function.body[-1], ast.Return) else None
                multiplies_argument = isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Mult) and isinstance(expression.left, ast.Name) and expression.left.id == "number" and isinstance(expression.right, ast.Name) and expression.right.id == "number"
                squares_argument = isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Pow) and isinstance(expression.left, ast.Name) and expression.left.id == "number" and isinstance(expression.right, ast.Constant) and expression.right.value == 2
                checks["square_expression"] = multiplies_argument or squares_argument
                def evaluate(node: ast.AST, number: int | float) -> int | float:
                    if isinstance(node, ast.Name) and node.id == "number": return number
                    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)): return node.value
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult): return evaluate(node.left, number) * evaluate(node.right, number)
                    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and isinstance(node.left, ast.Name) and node.left.id == "number" and isinstance(node.right, ast.Constant) and node.right.value == 2: return number ** 2
                    raise ValueError("unsupported expression")
                checks["square_examples"] = checks["square_expression"] and all(evaluate(expression, number) == number * number for number in (4, 0, -3, 2.5))
            except Exception:
                checks["valid_python"] = False
                checks["defines_square_function"] = False
                checks["has_type_hint"] = False
                checks["has_docstring"] = False
                checks["square_expression"] = False
                checks["square_examples"] = False
    elif capability == "decision":
        decisions = result.get("decisions")
        checks["completed"] = result.get("status") == "completed"
        answers = decisions.get("answers") if isinstance(decisions, dict) else None
        answer = answers.get("refund") if isinstance(answers, dict) else None
        noul = answer.get("noul") if isinstance(answer, dict) and answer.get("type") == "noul" else None
        checks["refund_decision_present"] = isinstance(noul, (int, float)) and not isinstance(noul, bool) and 0.0 <= noul <= 1.0
        checks["refund_requested"] = isinstance(noul, (int, float)) and not isinstance(noul, bool) and noul >= 0.5
    elif capability == "extraction":
        data = result.get("output", {}).get("data") if isinstance(result.get("output"), dict) else None
        checks["completed"] = result.get("status") == "completed"
        checks["invoice_number"] = isinstance(data, dict) and str(data.get("invoice_number")) == "1042"
        checks["vendor"] = isinstance(data, dict) and str(data.get("vendor", "")).lower() == "acme"
        try:
            checks["total"] = float(data["total"]) == 85.0
        except (KeyError, TypeError, ValueError):
            checks["total"] = False
    elif capability in ("text_to_video", "image_to_video"):
        checks["profile_reported"] = isinstance(result.get("profile"), str) and bool(result.get("profile"))
        checks["artifact_written"] = bool(artifact_trace_attributes(result).get("atom.output.sha256"))
        if capability == "image_to_video":
            image = result.get("input_image")
            checks["input_image_recorded"] = isinstance(image, dict) and bool(image.get("sha256"))
        else:
            checks["text_conditioning"] = "input_image" not in result
    else:
        checks["artifact_written"] = bool(artifact_trace_attributes(result).get("atom.output.sha256"))
    return {"passed": all(checks.values()), "checks": checks}


def format_elapsed_ms(elapsed_ms: int | float) -> str:
    seconds = elapsed_ms / 1000
    if seconds < 1:
        return f"{round(elapsed_ms)} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds:02d} s"


def run_skill_test(client: AtomClient, output_dir: Path, runs: int = 3, progress: Optional[Callable[[str], None]] = None, profile_name: str = "quick") -> dict[str, Any]:
    if not 1 <= runs <= 10:
        raise AtomClientError("Skill test runs must be between 1 and 10")
    profile = TEST_PROFILES.get(profile_name)
    if not profile:
        raise AtomClientError("Skill test profile must be quick or benchmark")
    started = time.monotonic()
    started_ns = time.time_ns()
    output_dir.mkdir(parents=True, exist_ok=True)
    trace_id, root_span_id = uuid.uuid4().hex, uuid.uuid4().hex[:16]
    spans: list[dict[str, Any]] = []
    try:
        preflight_skill_test(client)
    except Exception as error:
        ended_ns = time.time_ns()
        write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, profile_name, client, spans, error)
        write_test_failure_manifest(output_dir, profile_name, trace_id, error)
        raise

    def measure(capability: str, operation: Any, attributes: dict[str, Any], evaluator: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None) -> tuple[dict[str, Any], int, dict[str, Any]]:
        operation_started = time.monotonic()
        started_operation_ns = time.time_ns()
        result: Optional[dict[str, Any]] = None
        evaluation: Optional[dict[str, Any]] = None
        try:
            result = operation()
            evaluation = evaluator(result) if evaluator else {"passed": True, "checks": {"request_succeeded": True}}
            if not evaluation["passed"]:
                failed_checks = [name for name, passed in evaluation["checks"].items() if not passed]
                raise AtomClientError(f"{capability} output failed deterministic validation: {', '.join(failed_checks)}")
        except Exception as error:
            ended_operation_ns = time.time_ns()
            failure_attributes = {**attributes, "atom.capability": capability, "atom.validation.status": "failed"}
            if evaluation is not None:
                failure_attributes["atom.validation.checks"] = json.dumps(evaluation.get("checks", {}), sort_keys=True)
            if result is not None:
                failure_attributes["gen_ai.output.messages"] = json.dumps(result, ensure_ascii=False, default=str)[:4096]
                if isinstance(result.get("model"), str):
                    failure_attributes["gen_ai.response.model"] = result["model"]
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"gen_ai.{capability}", started_operation_ns, ended_operation_ns, failure_attributes, error))
            write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_operation_ns, profile_name, client, spans, error)
            write_test_failure_manifest(output_dir, profile_name, trace_id, error)
            raise
        ended_operation_ns = time.time_ns()
        elapsed_ms = round((time.monotonic() - operation_started) * 1000)
        spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"gen_ai.{capability}", started_operation_ns, ended_operation_ns, {**attributes, "atom.capability": capability, "atom.elapsed_ms": elapsed_ms, "atom.validation.status": "passed", "atom.validation.checks": json.dumps(evaluation["checks"], sort_keys=True), **artifact_trace_attributes(result)}))
        return result, elapsed_ms, evaluation

    iterations = []
    for number in range(1, runs + 1):
        run_started = time.monotonic()
        run_dir = output_dir / f"run-{number}"
        if progress:
            progress(f"Run {number}/{runs}")
        text_prompt = "Summarize this incident in three concise bullet points: the checkout service failed for 12 minutes, 8% of payments were declined, retries recovered most orders, and no customer data was lost. Include the duration, payment impact, recovery, and data status."
        text_result, elapsed_ms, evaluation = measure("chat", lambda: generate_text(client, text_prompt), {"gen_ai.operation.name": "chat", "gen_ai.request.model": DEFAULT_MODEL, "gen_ai.input.messages": text_prompt, "atom.test.run": number}, lambda result: evaluate_test_output("text", result))
        text = text_result.get("output", {}).get("text")
        if not isinstance(text, str) or not text.strip():
            raise AtomClientError("Text check returned no output")
        checks = {"text": {"elapsed_ms": elapsed_ms, **evaluation}}
        if progress:
            progress(f"  Text generation passed  {format_elapsed_ms(elapsed_ms)}")

        code_prompt = "Return only Python code. Define square(number) for integers and floats. It must return number * number, include a type hint and a short docstring, and handle negative values correctly."
        code, elapsed_ms, evaluation = measure("chat", lambda: generate_code(client, code_prompt), {"gen_ai.operation.name": "chat", "gen_ai.request.model": DEFAULT_MODEL, "gen_ai.input.messages": code_prompt, "atom.test.run": number}, lambda result: evaluate_test_output("code", result))
        code_text = code.get("output", {}).get("text")
        checks["code"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Code generation passed  {format_elapsed_ms(elapsed_ms)}")

        decision_state = "A customer says: I was charged twice for this order. Please refund the duplicate charge."
        decision_questions = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
        decision, elapsed_ms, evaluation = measure(
            "decision",
            lambda: decide(client, decision_state, decision_questions),
            {"gen_ai.operation.name": "decision", "gen_ai.request.model": "d1-3b", "gen_ai.input.messages": json.dumps({"state": decision_state, "questions": decision_questions}, ensure_ascii=False, sort_keys=True), "atom.test.run": number},
            lambda result: evaluate_test_output("decision", result),
        )
        checks["decision"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Decision        passed  {format_elapsed_ms(elapsed_ms)}")

        extraction_document = "Invoice 1042 from Acme, total $85.00."
        extraction_template = {"invoice_number": "string", "vendor": "string", "total": "number"}
        extraction, elapsed_ms, evaluation = measure("extract", lambda: extract(client, extraction_document, extraction_template), {"gen_ai.operation.name": "extract", "gen_ai.request.model": "nuextract-2.0-2b", "gen_ai.input.messages": json.dumps({"document": extraction_document, "template": extraction_template}, ensure_ascii=False, sort_keys=True), "atom.test.run": number}, lambda result: evaluate_test_output("extraction", result))
        checks["extraction"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Extraction      passed  {format_elapsed_ms(elapsed_ms)}")

        image_workload = profile["image"]
        _, elapsed_ms, evaluation = measure("generate_image", lambda: generate_image(client, TEST_IMAGE_PROMPT, run_dir / "image.png", image_workload["width"], image_workload["height"], image_workload["steps"]), {"gen_ai.operation.name": "generate_image", "gen_ai.input.messages": TEST_IMAGE_PROMPT, "gen_ai.output.type": "image", "atom.test.run": number, "atom.image.width": image_workload["width"], "atom.image.height": image_workload["height"], "atom.sample.steps": image_workload["steps"]}, lambda result: evaluate_test_output("image", result))
        checks["image"] = {"elapsed_ms": elapsed_ms, **evaluation}
        if progress:
            progress(f"  Image           passed  {format_elapsed_ms(elapsed_ms)}")

        if progress:
            if number < runs:
                run_elapsed_ms = round((time.monotonic() - run_started) * 1000)
                progress(f"  Estimated remaining test time: {format_elapsed_ms(run_elapsed_ms * (runs - number))}")
        iterations.append({"run": number, "checks": checks})

    summary = {}
    for name in ("text", "code", "decision", "extraction", "image"):
        values = [run["checks"][name]["elapsed_ms"] for run in iterations]
        summary[name] = {"min_elapsed_ms": min(values), "median_elapsed_ms": round(statistics.median(values)), "max_elapsed_ms": max(values)}
    workloads = {
            "text": "incident summary preserves 4 facts in 3 bullets", "code": "Python function parsed and tested on 4, 0, -3, and 2.5", "decision": "System One noul probability returned", "extraction": "invoice fields match expected values",
        "image": f"Himalayan expedition film still, {image_workload['width']}x{image_workload['height']}, {image_workload['steps']} steps",
    }
    ended_ns = time.time_ns()
    trace_path = write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, profile_name, client, spans)
    report = {"result": "passed", "profile": profile_name, "profile_description": profile["description"], "workloads": workloads, "runs": runs, "output_dir": str(output_dir), "trace_file": str(trace_path), "trace_id": trace_id, "total_elapsed_ms": round((time.monotonic() - started) * 1000), "summary": summary, "iterations": iterations}
    manifest_path = write_test_manifest(output_dir, report)
    report["manifest_file"] = str(manifest_path)
    return report


def skill_test_summary(report: dict[str, Any]) -> str:
    labels = {"text": "Text generation", "code": "Code generation", "decision": "Decision", "extraction": "Extraction", "image": "Image generation"}
    names = ("text", "code", "decision", "extraction", "image")
    title = "Inference benchmark passed" if report["profile"] == "benchmark" else "Inference validation passed"
    lines = ["", title, f"Profile: {report['profile']} ({report['profile_description']}).", f"Completed {report['runs']} runs in {format_elapsed_ms(report['total_elapsed_ms'])}.", ""]
    if report["runs"] == 1:
        lines.extend(["Single end-to-end measurement.", ""])
        for name in names:
            lines.append(f"  {labels[name]:<15} passed  {format_elapsed_ms(report['summary'][name]['median_elapsed_ms'])}")
        output_text = f"Test outputs: {report['output_dir']}/run-1"
    else:
        for name in names:
            timing = report["summary"][name]
            range_text = f"{format_elapsed_ms(timing['min_elapsed_ms'])}–{format_elapsed_ms(timing['max_elapsed_ms'])}"
            lines.append(f"  {labels[name]:<15} passed  median {format_elapsed_ms(timing['median_elapsed_ms'])}  range {range_text}")
        output_text = f"Test outputs: {report['output_dir']}/run-1 through run-{report['runs']}"
    lines.extend(["", output_text, f"Manifest: {report['manifest_file']}", f"Trace: {report['trace_file']}"])
    lines.append("Workloads: " + "; ".join(f"{name} {workload}" for name, workload in report["workloads"].items()))
    return "\n".join(lines)


GPU_TEST_IMAGE_PROMPTS = (
    "Editorial photograph of a small vineyard at dawn, a worker checking a soil sensor between green vine rows, warm side light, natural detail, documentary realism, no text.",
    "Premium product photograph of a brushed steel soil sensor resting beside dark vineyard earth, grape leaves in soft background, controlled studio-like natural light, realistic texture, no text.",
    "Wide documentary photograph of Chilean vineyard rows after light rain, mountains in distant haze, foreground leaves with water droplets, balanced natural color, no text.",
    "Close editorial photograph of hands adjusting a compact irrigation valve beside a vine trunk, authentic field work, crisp subject and layered background, no text.",
    "Landscape photograph of a vineyard at golden hour with irrigation lines visible between rows, quiet cinematic atmosphere, realistic foliage and soil, no text.",
)


def _outside_atom_checkout(output_dir: Path) -> Path:
    destination = output_dir.expanduser().resolve()
    repository = factory_root().resolve()
    try:
        destination.relative_to(repository)
    except ValueError:
        pass
    else:
        raise AtomClientError("GPU test outputs must be outside the Atom source checkout")
    if destination.exists():
        if not destination.is_dir():
            raise AtomClientError(f"GPU test output path must be a directory: {destination}")
        if any(destination.iterdir()):
            raise AtomClientError(f"GPU test output directory must be empty: {destination}")
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def _snapshot_span(trace_id: str, parent_id: str, started_ns: int, ended_ns: int, name: str, system: dict[str, Any], error: Optional[Exception] = None) -> dict[str, Any]:
    gpu = system.get("gpu") if isinstance(system.get("gpu"), dict) else {}
    software = system.get("software") if isinstance(system.get("software"), dict) else {}
    llama = software.get("llama-server") if isinstance(software.get("llama-server"), dict) else {}
    acceleration = llama.get("acceleration") if isinstance(llama.get("acceleration"), dict) else {}
    bootstrap = system.get("bootstrap") if isinstance(system.get("bootstrap"), dict) else {}
    attributes = {
        "atom.gpu.snapshot": json.dumps(gpu, ensure_ascii=False, sort_keys=True),
        "atom.gpu.name": gpu.get("name") or "unavailable",
        "atom.gpu.available": bool(gpu.get("available")),
        "atom.gpu.process_attribution": gpu.get("process_attribution", "unavailable"),
        "atom.inference.acceleration": json.dumps(acceleration, ensure_ascii=False, sort_keys=True),
        "atom.bootstrap.status": bootstrap.get("status", "unknown"),
    }
    for key, value in (("atom.gpu.memory_total_mb", gpu.get("memory_total_mb")), ("atom.gpu.memory_free_mb", gpu.get("memory_free_mb")), ("atom.bootstrap.elapsed_ms", bootstrap.get("elapsed_ms"))):
        if isinstance(value, int) and not isinstance(value, bool):
            attributes[key] = value
    return trace_span(trace_id, uuid.uuid4().hex[:16], parent_id, name, started_ns, ended_ns, attributes, error)


def run_gpu_test(client: AtomClient, output_dir: Path, runs: int = 1, progress: Optional[Callable[[str], None]] = None) -> dict[str, Any]:
    if not 1 <= runs <= 5:
        raise AtomClientError("GPU diagnostic runs must be between 1 and 5")
    output_dir = _outside_atom_checkout(output_dir)
    started = time.monotonic()
    started_ns = time.time_ns()
    trace_id, root_span_id = uuid.uuid4().hex, uuid.uuid4().hex[:16]
    spans: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    response_records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    responses_path = output_dir / "responses.json"
    response_archive = {"schema": "atom.test.gpu-responses/v1", "trace_id": trace_id, "records": response_records}
    _write_json(responses_path, response_archive)
    status = client.require("GET", "/status")
    system_before = client.require("GET", "/system")
    version = str((status.get("server") or {}).get("version", ""))
    try:
        if tuple(int(part) for part in version.split(".")) < (0, 4, 33):
            raise AtomClientError(f"atom test gpu needs Atom Server 0.4.33 or later; this node reports {version or 'unknown'}")
    except ValueError as error:
        raise AtomClientError(f"Atom Server returned an invalid version: {version!r}") from error
    try:
        preflight_skill_test(client)
    except Exception as error:
        spans.append(_snapshot_span(trace_id, root_span_id, started_ns, time.time_ns(), "atom.gpu.snapshot.before", system_before, error))
        ended_ns = time.time_ns()
        write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, "gpu", client, spans, error)
        write_test_failure_manifest(output_dir, "gpu", trace_id, error)
        raise

    (output_dir / "system-before.json").write_text(json.dumps(system_before, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spans.append(_snapshot_span(trace_id, root_span_id, started_ns, time.time_ns(), "atom.gpu.snapshot.before", system_before))

    def measure(run_number: int, name: str, prompt: str, operation: Callable[[], dict[str, Any]], evaluator: Callable[[dict[str, Any]], dict[str, Any]], extra: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        operation_started = time.monotonic()
        span_started = time.time_ns()
        attributes = {
            "atom.test.run": run_number, "atom.capability": name,
            "gen_ai.input.messages": prompt, "gen_ai.operation.name": name,
            **(extra or {}),
        }
        requested_model = (extra or {}).get("gen_ai.request.model")
        try:
            result = operation()
            evaluation = evaluator(result)
            if not evaluation.get("passed"):
                failed = [key for key, passed in evaluation.get("checks", {}).items() if not passed]
                raise AtomClientError(f"{name} output failed deterministic validation: {', '.join(failed)}")
            elapsed_ms = round((time.monotonic() - operation_started) * 1000)
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"atom.gpu.{name}", span_started, time.time_ns(), {
                **attributes, "atom.elapsed_ms": elapsed_ms, "atom.validation.status": "passed",
                "atom.validation.checks": json.dumps(evaluation.get("checks", {}), sort_keys=True),
                **artifact_trace_attributes(result),
            }))
            response_records.append(gpu_response_record(output_dir, run_number, name, prompt, result, "passed", elapsed_ms, model=requested_model, parameters={key: value for key, value in (extra or {}).items() if key != "gen_ai.request.model"}))
            _write_json(responses_path, response_archive)
            return {"capability": name, "status": "passed", "elapsed_ms": elapsed_ms, "checks": evaluation.get("checks", {}), "result": result}
        except Exception as error:
            elapsed_ms = round((time.monotonic() - operation_started) * 1000)
            spans.append(trace_span(trace_id, uuid.uuid4().hex[:16], root_span_id, f"atom.gpu.{name}", span_started, time.time_ns(), {
                **attributes, "atom.validation.status": "failed",
            }, error))
            response_records.append(gpu_response_record(output_dir, run_number, name, prompt, locals().get("result"), "failed", elapsed_ms, model=requested_model, parameters={key: value for key, value in (extra or {}).items() if key != "gen_ai.request.model"}, error=str(error)))
            _write_json(responses_path, response_archive)
            errors.append({"capability": name, "type": type(error).__name__, "message": str(error)})
            return {"capability": name, "status": "failed", "elapsed_ms": elapsed_ms, "error": str(error)}

    def text_evaluator(result: dict[str, Any]) -> dict[str, Any]:
        value = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else None
        return {"passed": isinstance(value, str) and bool(value.strip()), "checks": {"nonempty_text": isinstance(value, str) and bool(value.strip())}}

    def scene_evaluator(result: dict[str, Any]) -> dict[str, Any]:
        text = result.get("output", {}).get("text") if isinstance(result.get("output"), dict) else ""
        candidate = text.find("{") if isinstance(text, str) else -1
        parsed: dict[str, Any] = {}
        if candidate >= 0:
            try:
                parsed, _ = json.JSONDecoder().raw_decode(text[candidate:])
            except json.JSONDecodeError:
                pass
        scenes = parsed.get("scenes") if isinstance(parsed, dict) else None
        valid = isinstance(scenes, list) and len(scenes) == 3 and all(isinstance(item, dict) and all(isinstance(item.get(key), str) and item[key].strip() for key in ("beat", "visual", "narration")) for item in scenes)
        return {"passed": valid, "checks": {"three_structured_scenes": valid}}

    text_prompt = "Summarize this incident in three concise bullet points: the checkout service failed for 12 minutes, 8% of payments were declined, retries recovered most orders, and no customer data was lost. Include the duration, payment impact, recovery, and data status."
    code_prompt = "Return only Python code. Define square(number) for integers and floats. It must return number * number, include a type hint and a short docstring, and handle negative values correctly."
    scene_prompt = "Create exactly three concise video scenes using only these facts: vineyard soil sensors changed irrigation timing; water use fell 18% over six months; yield stayed the same. Return JSON only in this shape: {\"scenes\":[{\"beat\":\"...\",\"visual\":\"...\",\"narration\":\"...\"}]}. Do not invent facts."
    decision_state = "A customer says: I was charged twice for this order. Please refund the duplicate charge."
    decision_questions = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
    extraction_document = "Invoice 1042 from Acme, total $85.00."
    extraction_template = {"invoice_number": "string", "vendor": "string", "total": "number"}
    image_specs = [(prompt, 43001 + index) for index, prompt in enumerate(GPU_TEST_IMAGE_PROMPTS)]
    image_metrics: list[int] = []
    text_metrics: list[int] = []
    token_rates: list[float] = []

    for run_number in range(1, runs + 1):
        if progress:
            progress(f"Run {run_number}/{runs}")
        run_dir = output_dir / f"run-{run_number}"
        run_dir.mkdir(parents=True, exist_ok=True)
        step_records: list[dict[str, Any]] = []

        def add(record: dict[str, Any]) -> bool:
            step_records.append({key: value for key, value in record.items() if key != "result"})
            if record["status"] == "passed":
                if record["capability"].startswith("image-"):
                    image_metrics.append(record["elapsed_ms"])
                else:
                    text_metrics.append(record["elapsed_ms"])
                result = record.get("result", {})
                usage = result.get("usage") if isinstance(result, dict) and isinstance(result.get("usage"), dict) else {}
                timings = usage.get("runtime_timings") if isinstance(usage.get("runtime_timings"), dict) else {}
                rate = timings.get("predicted_per_second")
                if isinstance(rate, (int, float)):
                    token_rates.append(float(rate))
                if progress:
                    progress(f"  {record['capability']:<21} passed  {format_elapsed_ms(record['elapsed_ms'])}")
                return True
            if progress:
                progress(f"  {record['capability']:<21} failed  {record.get('error', 'unknown error')}")
            return False

        text_record = measure(run_number, "text-generation", text_prompt, lambda: generate_text(client, text_prompt), lambda result: evaluate_test_output("text", result), {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(text_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        code_record = measure(run_number, "code-generation", code_prompt, lambda: generate_code(client, code_prompt), lambda result: evaluate_test_output("code", result), {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(code_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        scene_record = measure(run_number, "scene-composition", scene_prompt, lambda: generate_text(client, scene_prompt, max_tokens=1024, chat_template_kwargs={"enable_thinking": False}), scene_evaluator, {"gen_ai.request.model": DEFAULT_MODEL})
        if not add(scene_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        decision_prompt = json.dumps({"state": decision_state, "questions": decision_questions}, ensure_ascii=False, sort_keys=True)
        decision_record = measure(run_number, "decision", decision_prompt, lambda: decide(client, decision_state, decision_questions), lambda result: evaluate_test_output("decision", result), {"gen_ai.request.model": "d1-3b"})
        if not add(decision_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        extraction_prompt = json.dumps({"document": extraction_document, "template": extraction_template}, ensure_ascii=False, sort_keys=True)
        extraction_record = measure(run_number, "extraction", extraction_prompt, lambda: extract(client, extraction_document, extraction_template), lambda result: evaluate_test_output("extraction", result), {"gen_ai.request.model": "nuextract-2.0-2b"})
        if not add(extraction_record):
            results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break

        for image_index, (prompt, seed) in enumerate(image_specs, start=1):
            image_path = run_dir / f"image-{image_index:02d}.png"
            record = measure(run_number, f"image-{image_index:02d}", prompt, lambda prompt=prompt, image_path=image_path, seed=seed: generate_image(client, prompt, image_path, 512, 512, 8, seed), lambda result: evaluate_test_output("image", result), {
                "gen_ai.output.type": "image", "atom.image.width": 512, "atom.image.height": 512, "atom.sample.steps": 8, "atom.image.seed": seed,
            })
            if not add(record):
                results.append({"id": f"run-{run_number}", "status": "failed", "steps": step_records}); break
        else:
            results.append({"id": f"run-{run_number}", "status": "passed", "steps": step_records})
            continue
        break

    system_after = client.require("GET", "/system")
    (output_dir / "system-after.json").write_text(json.dumps(system_after, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    spans.append(_snapshot_span(trace_id, root_span_id, time.time_ns(), time.time_ns(), "atom.gpu.snapshot.after", system_after))
    passed = bool(results) and not errors and all(item["status"] == "passed" for item in results) and len(results) == runs
    summary = {
        "text_generation": {"median_elapsed_ms": round(statistics.median(text_metrics)) if text_metrics else None, "samples": len(text_metrics)},
        "image_generation": {"median_elapsed_ms": round(statistics.median(image_metrics)) if image_metrics else None, "samples": len(image_metrics)},
        "output_tokens_per_second": {"median": round(statistics.median(token_rates), 2) if token_rates else None, "samples": len(token_rates)},
    }
    manifest = {
        "schema": "atom.test.gpu-manifest/v1", "result": "passed" if passed else "failed", "profile": "gpu",
        "server_version": version, "runs_requested": runs, "runs_completed": len(results),
        "hardware_before": {key: system_before.get(key) for key in ("gpu", "ram_mb", "software")},
        "hardware_after": {key: system_after.get(key) for key in ("gpu", "ram_mb", "software")},
        "startup": (system_after.get("bootstrap") or {}).get("elapsed_ms"),
        "summary": summary, "runs": results, "errors": errors,
        "responses": {"path": "responses.json", "records": len(response_records)},
        "quality_scope": "deterministic text and image-file checks; image aesthetics require human review",
        "workloads": {"text": text_prompt, "code": code_prompt, "scene_composition": scene_prompt, "decision": {"state": decision_state, "questions": decision_questions}, "extraction": {"document": extraction_document, "template": extraction_template}, "images": [{"prompt": prompt, "seed": seed, "width": 512, "height": 512, "steps": 8} for prompt, seed in image_specs]},
        "total_elapsed_ms": round((time.monotonic() - started) * 1000),
        "trace": {"format": "otlp-json", "path": "trace.json", "trace_id": trace_id},
    }
    ended_ns = time.time_ns()
    test_error = AtomClientError(errors[0]["message"]) if errors else None
    write_test_trace(output_dir, trace_id, root_span_id, started_ns, ended_ns, "gpu", client, spans, test_error)
    _write_json(output_dir / "manifest.json", manifest)
    (output_dir / "README.txt").write_text(
        "Atom GPU diagnostic output\n\n"
        "manifest.json is the summary and hardware comparison. responses.json contains full synthetic inputs and outputs in an easy-to-review form.\n"
        "trace.json is OTLP JSON with one span per request and before/after GPU snapshots.\n"
        "system-before.json and system-after.json contain node diagnostics. run-N/image-NN.png are the fixed-seed image artifacts.\n"
        "This test sends no video workload. A valid PNG is a technical check; review the images for visual quality.\n",
        encoding="utf-8",
    )
    return {"result": manifest["result"], "output_dir": str(output_dir), "manifest_file": str(output_dir / "manifest.json"), "trace_file": str(output_dir / "trace.json"), "trace_id": trace_id, "total_elapsed_ms": manifest["total_elapsed_ms"], "summary": summary, "runs": results, "errors": errors}


def gpu_test_summary(report: dict[str, Any]) -> str:
    result = "GPU resource check passed" if report.get("result") == "passed" else "GPU resource check failed"
    lines = [result, f"Elapsed: {format_elapsed_ms(report['total_elapsed_ms'])}"]
    for name, value in report.get("summary", {}).items():
        median = value.get("median_elapsed_ms")
        rate = value.get("median")
        if median is not None:
            lines.append(f"  {name.replace('_', ' ').title()}: median {format_elapsed_ms(median)} ({value['samples']} samples)")
        elif rate is not None:
            lines.append(f"  Output generation: median {rate} tokens/s ({value['samples']} samples)")
        else:
            lines.append(f"  {name.replace('_', ' ').title()}: unavailable")
    lines.extend([f"Output: {report['output_dir']}", f"Manifest: {report['manifest_file']}", f"OTLP trace: {report['trace_file']}", "No GPU video workload was sent."])
    return "\n".join(lines)


def wait_until_ready(client: AtomClient, timeout_seconds: int = READY_TIMEOUT_SECONDS, on_wait: Optional[Callable[[str], None]] = None) -> None:
    deadline = time.monotonic() + timeout_seconds
    announced = False
    while time.monotonic() < deadline:
        ready = client.require("GET", "/ready")
        bootstrap = ready.get("bootstrap", {}) if isinstance(ready, dict) else {}
        status = bootstrap.get("status") if isinstance(bootstrap, dict) else None
        if status == "ready":
            return
        if status == "failed":
            raise AtomClientError("Atom setup failed. Run: atom logs")
        if on_wait and not announced:
            on_wait("Atom is preparing inference services. The test starts when the node is ready.")
            announced = True
        time.sleep(1)
    raise AtomClientError("Atom setup is taking longer than expected. Run: atom logs")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="atom")
    parser.add_argument("--version", action="version", version=f"{CLIENT_PACKAGE} {CLIENT_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    hyperframes_parser = sub.add_parser("hyperframes", help="Use the pinned HyperFrames CLI and component catalog")
    hyperframes_parser.add_argument("arguments", nargs=argparse.REMAINDER, help="HyperFrames command and options")
    connect = sub.add_parser("connect"); connect.add_argument("name", nargs="?"); connect.add_argument("--url"); connect.add_argument("--host"); connect.add_argument("--port", type=int, default=DEFAULT_PORT); connect.add_argument("--code")
    status = sub.add_parser("status"); status.add_argument("name", nargs="?"); status.add_argument("--details", action="store_true")
    voice = sub.add_parser("voice", help="Install and inspect local voice models")
    voice_sub = voice.add_subparsers(dest="voice_command", required=True)
    voice_sub.add_parser("install", help="Install local CPU narration and transcription models")
    voice_sub.add_parser("status", help="Show local voice model readiness")
    skills = sub.add_parser("skill", help="List or execute an Atom Skill"); skills.add_argument("--name")
    skills_sub = skills.add_subparsers(dest="skill_command")
    skills_sub.add_parser("list", help="Show Skills and where they run")
    factory = sub.add_parser("factory", help="Run an AI Factory Line through Atom Skills")
    factory_sub = factory.add_subparsers(dest="factory_command", required=True)
    factory_sub.add_parser("doctor", help="Check local skills and the paired Atom Server")
    factory_sub.add_parser("list", help="List Lines available in the associated Factory")
    factory_sub.add_parser("profiles", help="List shared composition, format, and quality profiles")
    factory_run = factory_sub.add_parser("run", help="Create and execute a local Factory Run")
    factory_run.add_argument("factory", help="Factory id from factories/<factory>/factory.yaml")
    factory_run.add_argument("line", help="Line id declared by that Factory")
    factory_run.add_argument("--newsletter", type=Path)
    factory_run.add_argument("--storyboard", dest="storyboard_seed", type=Path, help="Optional validated storyboard JSON; skips model drafting and keeps the same traced Line")
    factory_run.add_argument("--brand-profile", type=Path)
    factory_run.add_argument("--composition", help="Composition catalog ID or profile JSON path")
    factory_run.add_argument("--format", dest="format_id", help="Format catalog ID or profile JSON path")
    factory_run.add_argument("--deliverables", type=Path, help="JSON request for additional social copy, blog, or email outputs in this Run")
    factory_run.add_argument("--quality", help="Quality catalog ID or profile JSON path")
    factory_run.add_argument("--profile", choices=tuple(available_profiles()), help="Deprecated alias for the old combined visual presets")
    factory_run.add_argument("--brand-source", type=Path)
    factory_run.add_argument("--brand-brief", type=Path)
    factory_run.add_argument("--output-dir", type=Path, help="Media: atom-run root for <line>/<run-uuid>. Brand: candidate output directory.")
    produce = factory_sub.add_parser("produce", help="Start or resume a production with a Factory in the Core format, until it waits for a person or ends")
    produce.add_argument("production_id")
    produce.add_argument("--definitions", help="A set of definitions: a known name or the path of a directory with factories/ (needed to start)")
    produce.add_argument("--recipe", help="The recipe of the Factory (needed to start)")
    produce.add_argument("--input", action="append", default=[], metavar="ARTIFACT=PATH", help="An input Artifact of the production")
    produce.add_argument("--choose", action="append", default=[], metavar="SLOT=OPTION", help="A choice of the recipe")
    decide = factory_sub.add_parser("decide", help="Record the decision of a person on what a production waits for, and continue it")
    decide.add_argument("production_id")
    decide.add_argument("--role", required=True, help="The role in which the person decides")
    decide.add_argument("--reject", action="store_true", help="Reject instead of approve")
    decide.add_argument("--reason", default="")
    decide.add_argument("--stage", help="The Stage to decide, when more than one waits")
    for command, help_text in (("progress", "Show where a production is and what it waits for"), ("cost", "Show what the Skills of a production reported as cost")):
        item = factory_sub.add_parser(command, help=help_text)
        item.add_argument("production_id")
    for item in (produce, decide, *(factory_sub.choices[name] for name in ("progress", "cost"))):
        item.add_argument("--productions-dir", type=Path, help="Where productions live (defaults to <atom-run>/productions)")
    approve_brand = factory_sub.add_parser("approve-brand-profile", help="Approve and store a reviewed Brand Profile candidate")
    approve_brand.add_argument("candidate", type=Path)
    factory_run.add_argument("--voice", type=Path, help="Optional supplied narration WAV, MP3, or M4A")
    factory_run.add_argument("--music", type=Path, help="Optional licensed music, mixed below --voice")
    for command, help_text in (
        ("status", "Show a local Factory Run"),
        ("approve-treatment", "Approve the current editorial treatment"),
        ("approve-storyboard", "Approve the current storyboard and shot list"),
        ("approve-assets", "Record review approval for generated assets"),
        ("approve-release", "Record final review approval for delivery"),
        ("submit-scene-review", "Submit scene-by-scene review decisions"),
        ("submit-sequence-review", "Submit narrative and continuity review"),
        ("resume", "Continue a paused Factory Run"),
    ):
        item = factory_sub.add_parser(command, help=help_text)
        item.add_argument("run_id")
        item.add_argument("--output-dir", type=Path, help="atom-run root used by `factory run` (defaults to ~/agents/atom-run)")
        if command.startswith("submit-"):
            item.add_argument("--input", required=True, type=Path, help="Edited review-template.json")
    retry_stage = factory_sub.add_parser("retry-stage", help="Retry one Stage in the same Run and retain prior attempts")
    retry_stage.add_argument("run_id")
    retry_stage.add_argument("stage_id")
    retry_stage.add_argument("--reason", required=True, help="What failed review or validation and must be corrected")
    retry_stage.add_argument("--output-dir", type=Path, help="atom-run root used by `factory run` (defaults to ~/agents/atom-run)")
    annotate_stage = factory_sub.add_parser("annotate-stage", help="Record criterion-level evaluation for a Stage attempt")
    annotate_stage.add_argument("run_id")
    annotate_stage.add_argument("stage_id")
    annotate_stage.add_argument("--criterion", required=True, help="Acceptance criterion id declared by the Stage")
    annotate_stage.add_argument("--result", required=True, choices=("passed", "failed", "needs_review"))
    annotate_stage.add_argument("--source", required=True, choices=("deterministic", "semantic", "human"))
    annotate_stage.add_argument("--actor", required=True, help="Evaluator or reviewer identifier")
    annotate_stage.add_argument("--comment", default="", help="Evidence-based explanation of the result")
    annotate_stage.add_argument("--attempt", type=int, help="Stage attempt number; defaults to latest")
    annotate_stage.add_argument("--evidence", type=Path, help="Optional file copied into the Stage's evidence folder")
    annotate_stage.add_argument("--output-dir", type=Path, help="atom-run root used by the original Run")
    export_case = factory_sub.add_parser("export-case", help="Export a Stage attempt and its inputs as a regression case")
    export_case.add_argument("run_id")
    export_case.add_argument("stage_id")
    export_case.add_argument("--output-dir", required=True, type=Path, help="New or empty folder for the portable case")
    export_case.add_argument("--root", type=Path, help="atom-run root used by the original Run")
    skill_prompt = skills_sub.add_parser("prompt-to-image", help="Generate an image on the Windows GPU node")
    skill_prompt.add_argument("--prompt", required=True)
    skill_prompt.add_argument("--output", type=Path, default=Path("atom-image.png"))
    skill_prompt.add_argument("--width", type=int, default=1024)
    skill_prompt.add_argument("--height", type=int, default=576)
    skill_prompt.add_argument("--steps", type=int, default=12)
    skill_gpu_motion = skills_sub.add_parser("motion-image", help="Render image-motion frames on the Windows GPU and save them as a reusable frame sequence")
    skill_gpu_motion.add_argument("--input", required=True, type=Path)
    skill_gpu_motion.add_argument("--output-dir", type=Path, default=Path("atom-gpu-motion"))
    skill_gpu_motion.add_argument("--width", type=int, default=720)
    skill_gpu_motion.add_argument("--height", type=int, default=1280)
    skill_gpu_motion.add_argument("--frames", type=int, default=48)
    skill_gpu_motion.add_argument("--fps", type=int, default=24)
    skill_gpu_motion.add_argument("--motion", choices=("static", "slow_push", "slow_pull", "pan_left", "pan_right", "drift"), default="slow_push")
    skill_motion = skills_sub.add_parser("image-to-motion", help="Animate an existing image locally on this Mac")
    skill_motion.add_argument("--input", required=True, type=Path)
    skill_motion.add_argument("--output", type=Path, default=Path("atom-motion.mp4"))
    skill_motion.add_argument("--duration", type=float, default=8)
    skill_motion.add_argument("--preset", choices=("cinematic", "gentle", "static"), default="cinematic")
    compose = skills_sub.add_parser("scene-compose", help="Draft and compose a newsletter into a LinkedIn scene project")
    compose_input = compose.add_mutually_exclusive_group(required=True)
    compose_input.add_argument("--newsletter", type=Path, help="Newsletter source in Markdown or plain text")
    compose_input.add_argument("--storyboard", type=Path, help="Edit and recompose an existing project storyboard")
    compose.add_argument("--scene-plan", type=Path, help="Apply the Factory Director's per-scene layout decisions")
    compose.add_argument("--source", type=Path, help="Newsletter source for a storyboard outside its project folder")
    compose.add_argument("--source-url")
    compose.add_argument("--duration", type=int, default=DEFAULT_DURATION_SECONDS, help="Target video length from 30 to 60 seconds")
    compose.add_argument("--audience", default="LinkedIn professionals")
    compose.add_argument("--tone", default="clear, informed, and conversational")
    compose.add_argument("--model", default=DEFAULT_MODEL)
    compose.add_argument("--factory-stage", help=argparse.SUPPRESS)
    compose.add_argument("--pattern", choices=PATTERNS)
    compose.add_argument("--style", help="Visual profile name or resolved style JSON generated by the Media Factory")
    compose.add_argument("--output-dir", type=Path, default=Path("newsletter-video"))
    content_extract = skills_sub.add_parser("content-extract", help=argparse.SUPPRESS)
    content_extract.add_argument("--newsletter", required=True, type=Path)
    content_extract.add_argument("--output", required=True, type=Path)
    content_extract.add_argument("--name")
    content_adapt = skills_sub.add_parser("content-adapt", help=argparse.SUPPRESS)
    content_adapt.add_argument("--request", type=Path)
    content_adapt.add_argument("--source", required=True, type=Path)
    content_adapt.add_argument("--content-brief", required=True, type=Path)
    content_adapt.add_argument("--treatment", required=True, type=Path)
    content_adapt.add_argument("--output-dir", required=True, type=Path)
    scene_plan = skills_sub.add_parser("scene-plan", help=argparse.SUPPRESS)
    scene_plan.add_argument("--project-dir", required=True, type=Path)
    scene_plan.add_argument("--duration", type=int, required=True)
    scene_components = skills_sub.add_parser("scene-components", help=argparse.SUPPRESS)
    scene_components.add_argument("--project-dir", required=True, type=Path)
    for command in ("scene-preview", "sequence-preview"):
        preview = skills_sub.add_parser(command, help=argparse.SUPPRESS)
        preview.add_argument("--project-dir", required=True, type=Path)
        preview.add_argument("--output-dir", required=True, type=Path)
        preview.add_argument("--provider", default="remote.gpu")
        preview.add_argument("--quality", default="low")
        preview.add_argument("--name")
    for command in ("scene-review-submit", "sequence-review-submit"):
        review = skills_sub.add_parser(command, help=argparse.SUPPRESS)
        review.add_argument("--project-dir", required=True, type=Path)
        review.add_argument("--evidence-path", required=True, type=Path)
        review.add_argument("--output", required=True, type=Path)
    style_preview = skills_sub.add_parser("style-preview", help="Render both local visual directions for review")
    style_preview.add_argument("--style", action="append", choices=tuple(available_profiles()), help="Render one or more styles; omit to render all")
    style_preview.add_argument("--output-dir", type=Path, default=Path("style-preview"))
    for command_name, help_text in (
        ("motion-typography", "Compose reusable kinetic typography tracks"),
        ("motion-transition", "Add a frame-based scene transition track"),
        ("motion-camera", "Add a bounded CPU camera move to scene tracks"),
        ("motion-composition", "Set safe-area and layout rules for motion scenes"),
        ("motion-graphics", "Set animation rules for charts and diagrams"),
        ("motion-effects", "Set deterministic CPU texture and lighting effects"),
        ("motion-choreography", "Compile scene timing into a shared frame timeline"),
        ("motion-scene", "Declare persistent and scene-scoped motion elements"),
        ("motion-synchronization", "Align scene motion with narration and caption cues"),
    ):
        motion_skill = skills_sub.add_parser(command_name, help=help_text)
        motion_skill.add_argument("--input-dir", required=True, type=Path)
        motion_skill.add_argument("--scene", help="Limit this component to one scene id")
        motion_skill.add_argument("--config", type=Path, help="Validated atom.motion-skill-config/v1 JSON")
    motion_evaluate = skills_sub.add_parser("motion-evaluate", help="Inspect rendered motion frames and save quality evidence")
    motion_evaluate.add_argument("--input-dir", required=True, type=Path)
    motion_evaluate.add_argument("--video", required=True, type=Path)
    motion_evaluate.add_argument("--output-dir", type=Path)
    assets = skills_sub.add_parser("scene-assets", help="Generate optional stills for selected storyboard scenes")
    assets.add_argument("--input-dir", required=True, type=Path)
    asset_action = assets.add_mutually_exclusive_group(required=True)
    asset_action.add_argument("--generate-missing", action="store_true", help="Generate missing selected-image scenes, up to five per command")
    asset_action.add_argument("--scene", help="Generate or regenerate one generated_image scene")
    asset_action.add_argument("--mark-reviewed", action="store_true", help="Approve the current images after opening asset-review.html")
    assets.add_argument("--force", action="store_true", help="Regenerate one Atom-generated still; requires --scene")
    assets.add_argument("--width", type=int, default=1024)
    assets.add_argument("--height", type=int, default=576)
    assets.add_argument("--steps", type=int, default=12)
    effects = skills_sub.add_parser("scene-effects", help="Apply reusable effects or a composition recipe to a scene project")
    effects.add_argument("--input-dir", required=True, type=Path)
    effect_choice = effects.add_mutually_exclusive_group(required=True)
    effect_choice.add_argument("--recipe", choices=MEDIA_EFFECT_RECIPES)
    effect_choice.add_argument("--effects", type=Path, help="JSON file with scene effect components")
    kinetic = skills_sub.add_parser("kinetic-type", help="Animate a scene title with a reusable text treatment")
    kinetic.add_argument("--input-dir", required=True, type=Path); kinetic.add_argument("--scene", help="Scene ID. Omit to apply to every scene")
    kinetic.add_argument("--entrance", choices=("rise", "fade", "pop"), default="rise")
    kinetic.add_argument("--emphasis", choices=("none", "underline", "highlight"), default="underline")
    parallax = skills_sub.add_parser("image-parallax", help="Add layered CPU parallax to one scene")
    parallax.add_argument("--input-dir", required=True, type=Path); parallax.add_argument("--scene", required=True)
    parallax.add_argument("--background", required=True, help="Aligned background image under the project directory")
    parallax.add_argument("--foreground", required=True, help="Aligned foreground image under the project directory")
    parallax.add_argument("--direction", choices=("left", "right"), default="right"); parallax.add_argument("--intensity", type=float, default=0.035)
    image_motion = skills_sub.add_parser("image-motion", help="Set bounded CPU motion for a scene still")
    image_motion.add_argument("--input-dir", required=True, type=Path); image_motion.add_argument("--scene", required=True)
    image_motion.add_argument("--mode", choices=("static", "slow-push", "slow-pull", "horizontal-drift"), required=True)
    image_motion.add_argument("--direction", choices=("left", "right"), default="right")
    callout = skills_sub.add_parser("stat-callout", help="Add an animated metric to one scene")
    callout.add_argument("--input-dir", required=True, type=Path); callout.add_argument("--scene", required=True)
    callout.add_argument("--value", required=True); callout.add_argument("--label", required=True); callout.add_argument("--source")
    brand = skills_sub.add_parser("brand-motion-kit", help="Set project colors for the scene renderer")
    brand.add_argument("--input-dir", required=True, type=Path); brand.add_argument("--background"); brand.add_argument("--foreground"); brand.add_argument("--accent"); brand.add_argument("--muted")
    pacing = skills_sub.add_parser("editorial-pacing", help="Set scene entrance pacing")
    pacing.add_argument("--input-dir", required=True, type=Path); pacing.add_argument("--scene", help="Scene ID. Omit to apply to every scene")
    pacing.add_argument("--tempo", choices=("calm", "balanced", "energetic"), default="balanced")
    lower = skills_sub.add_parser("lower-third", help="Add an attributed lower-third label")
    lower.add_argument("--input-dir", required=True, type=Path); lower.add_argument("--scene", required=True)
    lower.add_argument("--label", required=True); lower.add_argument("--detail"); lower.add_argument("--source")
    quote = skills_sub.add_parser("quote-card", help="Display an exact source quote as a card")
    quote.add_argument("--input-dir", required=True, type=Path); quote.add_argument("--scene", required=True)
    quote.add_argument("--quote", required=True); quote.add_argument("--attribution")
    captions = skills_sub.add_parser("kinetic-captions", help="Add timed, animated caption cues")
    captions.add_argument("--input-dir", required=True, type=Path); captions.add_argument("--scene", required=True)
    captions.add_argument("--cues", required=True, type=Path, help="JSON file with a cues array")
    counter = skills_sub.add_parser("number-counter", help="Animate a numeric metric")
    counter.add_argument("--input-dir", required=True, type=Path); counter.add_argument("--scene", required=True)
    counter.add_argument("--value", required=True, type=float); counter.add_argument("--label", required=True)
    counter.add_argument("--prefix", default=""); counter.add_argument("--suffix", default="")
    counter.add_argument("--decimals", type=int, default=0); counter.add_argument("--duration-seconds", type=float, default=1.2)
    bars = skills_sub.add_parser("bar-chart", help="Animate labeled values as horizontal bars")
    bars.add_argument("--input-dir", required=True, type=Path); bars.add_argument("--scene", required=True)
    bars.add_argument("--title", required=True); bars.add_argument("--data", required=True, type=Path, help="JSON file with an items array")
    line = skills_sub.add_parser("line-chart", help="Animate a labeled time series")
    line.add_argument("--input-dir", required=True, type=Path); line.add_argument("--scene", required=True)
    line.add_argument("--title", required=True); line.add_argument("--data", required=True, type=Path, help="JSON file with a points array")
    flow = skills_sub.add_parser("flow-diagram", help="Reveal connected process steps")
    flow.add_argument("--input-dir", required=True, type=Path); flow.add_argument("--scene", required=True)
    flow.add_argument("--steps", required=True, help='JSON array, for example ["Read","Review","Publish"]')
    section = skills_sub.add_parser("section-label", help="Add an editorial label above a scene title")
    section.add_argument("--input-dir", required=True, type=Path); section.add_argument("--scene", required=True); section.add_argument("--text", required=True)
    treatment = skills_sub.add_parser("image-treatment", help="Apply a CPU color treatment to a scene image")
    treatment.add_argument("--input-dir", required=True, type=Path); treatment.add_argument("--scene", required=True)
    treatment.add_argument("--style", choices=("cinematic", "warm", "cool", "mono"), default="cinematic")
    transition = skills_sub.add_parser("scene-transition", help="Add a short fade or wipe at a scene entrance")
    transition.add_argument("--input-dir", required=True, type=Path); transition.add_argument("--scene", required=True)
    transition.add_argument("--mode", choices=("cut", "dissolve", "wipe", "push", "none"), default="wipe")
    transition.add_argument("--duration-seconds", type=float, default=0.45)
    render = skills_sub.add_parser("scene-render", help="Render a composed LinkedIn scene project to MP4")
    render.add_argument("--input-dir", required=True, type=Path)
    render.add_argument("--output", type=Path, default=Path("linkedin-video.mp4"))
    render.add_argument("--preset", choices=("linkedin",), default="linkedin")
    render.add_argument("--provider", choices=("local.cpu", "remote.cpu", "remote.gpu"), default="local.cpu", help="Render locally or on the paired Atom Server")
    review = skills_sub.add_parser("scene-review", help="Check source/style evidence and create scene review images")
    review.add_argument("--input-dir", required=True, type=Path)
    review.add_argument("--video", type=Path, help="Optional final video to sample instead of the browser scene project")
    review.add_argument("--output-dir", type=Path)
    package = skills_sub.add_parser("video-package", help="Package a reviewed video, poster, subtitles, and optional cropped versions")
    package.add_argument("--input", required=True, type=Path)
    package.add_argument("--subtitles", required=True, type=Path, help="SRT subtitles to include in the delivery package")
    package.add_argument("--review-dir", required=True, type=Path)
    package.add_argument("--output-dir", type=Path, default=Path("video-package"))
    package.add_argument("--thumbnail-at", type=float, default=1.0)
    package.add_argument("--alternate", action="append", choices=tuple(MEDIA_VARIANTS), help="Optional output aspect ratio: square, portrait, or landscape")
    package.add_argument("--human-reviewed", action="store_true", help="Confirm you reviewed the full video and scene report")
    for name, help_text in (
        ("script-to-captions", "Write an SRT file from timed cue JSON"),
        ("linkedin-render-plan", "Create a vertical render plan from scene JSON"),
    ):
        item = skills_sub.add_parser(name, help=help_text)
        item.add_argument("--input", required=True, type=Path)
        item.add_argument("--output", required=True, type=Path)
    audio_inspect = skills_sub.add_parser("audio-inspect", help="Inspect a local audio file")
    audio_inspect.add_argument("--input", required=True, type=Path)
    audio_mix = skills_sub.add_parser("audio-mix", help="Mix supplied narration and optional music into a silent MP4")
    audio_mix.add_argument("--input", required=True, type=Path, help="Silent scene-render MP4")
    audio_mix.add_argument("--voice", required=True, type=Path, help="Recorded narration WAV, MP3, or M4A")
    audio_mix.add_argument("--music", type=Path, help="Optional user-supplied music WAV, MP3, or M4A")
    audio_mix.add_argument("--output", required=True, type=Path)
    audio_mix.add_argument("--duration-policy", choices=("strict", "fit"), default="strict", help="Reject mismatched narration or explicitly trim/pad it to the video duration")
    audio_mix.add_argument("--music-gain", type=float, default=0.16, help="Music bed gain from 0 to 0.5")
    voice_generate = skills_sub.add_parser("voice-generate", help="Generate a local narration WAV from an approved narrative")
    voice_generate.add_argument("--narrative", required=True, type=Path)
    voice_generate.add_argument("--output", required=True, type=Path)
    voice_generate.add_argument("--voice", help="Kokoro voice (af_heart, ef_dora, em_alex), or macOS voice when models are not installed")
    voice_generate.add_argument("--language", choices=("en", "es"), default="en", help="Narration language (default: en)")
    voice_generate.add_argument("--rate", type=int, default=180)
    voice_generate.add_argument("--provided-voice", type=Path, help="Copy a reviewed narration instead of synthesizing it")
    audio_transcribe = skills_sub.add_parser("audio-transcribe", help="Transcribe speech locally and create timed SRT captions")
    audio_transcribe.add_argument("--input", required=True, type=Path, help="Audio file with speech")
    audio_transcribe.add_argument("--output", required=True, type=Path, help="SRT output path")
    audio_transcribe.add_argument("--language", choices=("en", "es"), help="Speech language; omit for automatic detection")
    video_validate = skills_sub.add_parser("video-validate", help="Validate a local MP4 video file")
    video_validate.add_argument("--input", required=True, type=Path)
    audio_evaluate = skills_sub.add_parser("audio-evaluate", help="Evaluate final-video audio measurements")
    audio_evaluate.add_argument("--input", required=True, type=Path)
    captions_verify = skills_sub.add_parser("captions-verify", help="Verify SRT timing against final video")
    captions_verify.add_argument("--input", required=True, type=Path)
    captions_verify.add_argument("--video", required=True, type=Path)
    thumbnail_generate = skills_sub.add_parser("thumbnail-generate", help="Extract a validated vertical poster from a video")
    thumbnail_generate.add_argument("--input", required=True, type=Path)
    thumbnail_generate.add_argument("--output", required=True, type=Path)
    thumbnail_generate.add_argument("--timestamp", type=float, default=1.0)
    release_record = skills_sub.add_parser("release-record", help="Record approval evidence for a delivery package")
    release_record.add_argument("--package", required=True, type=Path)
    release_record.add_argument("--output", required=True, type=Path)
    test = sub.add_parser("test", help="Validate one Atom Skill or a Skill sequence")
    test.add_argument("target", choices=("all", "prompt-to-motion", "cpu", "gpu"))
    test.add_argument("--name")
    test.add_argument("--output-dir", type=Path)
    test.add_argument("--runs", type=int, default=1)
    test.add_argument("--profile", choices=tuple(TEST_PROFILES), default="quick")
    logs = sub.add_parser("logs", help="Fetch diagnostic logs from the Windows node"); logs.add_argument("name", nargs="?")
    image = sub.add_parser("image"); image.add_argument("prompt"); image.add_argument("--name"); image.add_argument("--output", type=Path, default=Path("atom-image.png")); image.add_argument("--width", type=int, default=1024); image.add_argument("--height", type=int, default=1024); image.add_argument("--steps", type=int, default=8)
    video = sub.add_parser("video"); video.add_argument("prompt"); video.add_argument("--name"); video.add_argument("--input-image", type=Path, help="Condition video generation on a PNG or JPEG image"); video.add_argument("--output", type=Path, default=Path("atom-video.webm")); video.add_argument("--width", type=int, default=832); video.add_argument("--height", type=int, default=480); video.add_argument("--frames", type=int, default=33); video.add_argument("--fps", type=int, default=16); video.add_argument("--steps", type=int, default=20)
    text = sub.add_parser("text"); text.add_argument("prompt"); text.add_argument("--name"); text.add_argument("--model", default=DEFAULT_MODEL)
    code = sub.add_parser("code"); code.add_argument("prompt"); code.add_argument("--name"); code.add_argument("--model", default=DEFAULT_MODEL)
    decision = sub.add_parser("decide"); decision.add_argument("state"); decision.add_argument("--questions", required=True, help="JSON object with System One typed questions"); decision.add_argument("--model", default="d1-3b"); decision.add_argument("--name")
    extraction = sub.add_parser("extract"); extraction.add_argument("document"); extraction.add_argument("--template", required=True, help="JSON object describing the fields to extract"); extraction.add_argument("--name")
    sub.add_parser("version")
    args = parser.parse_args(argv)
    skill_registry = atom_skill_registry()
    try:
        if args.command == "hyperframes":
            if args.arguments and args.arguments[0] == "remote-render":
                remote_parser = argparse.ArgumentParser(prog="atom hyperframes remote-render")
                remote_parser.add_argument("--project-dir", required=True, type=Path)
                remote_parser.add_argument("--output", type=Path, default=Path("hyperframes-video.mp4"))
                remote_parser.add_argument("--provider", choices=("remote.cpu", "remote.gpu"), default="remote.cpu")
                remote_parser.add_argument("--fps", type=int, default=30)
                remote_parser.add_argument("--quality", choices=("draft", "standard", "high"), default="high")
                remote_parser.add_argument("--max-render-seconds", type=int, default=900)
                remote_parser.add_argument("--name")
                remote_args = remote_parser.parse_args(args.arguments[1:])
                result = remote_hyperframes_render(remote_args.project_dir, remote_args.output, remote_args.provider, name=remote_args.name, fps=remote_args.fps, quality=remote_args.quality, max_render_ms=remote_args.max_render_seconds * 1000)
                print(f"HyperFrames render complete on {result['provider']}.")
                print(f"File: {result['path']} · {result['width']} × {result['height']} · {format_elapsed_ms(result['render_elapsed_ms'])}")
                print(f"Manifest: {result['manifest']}")
                return 0
            executable = hyperframes_executable()
            if not executable:
                raise AtomClientError("Pinned HyperFrames is not installed. Run `cd hyperframes && npm ci && npx hyperframes browser ensure`.")
            environment = dict(os.environ)
            environment["HYPERFRAMES_NO_TELEMETRY"] = "1"
            try:
                return subprocess.run([executable, *args.arguments], env=environment, check=False).returncode
            except OSError as error:
                raise AtomClientError(f"Could not start the pinned HyperFrames CLI: {error}") from error
        elif args.command == "voice":
            if args.voice_command == "install":
                try:
                    output = install_voice_models(client_home(), progress=print)
                except VoiceRuntimeError as error:
                    raise AtomClientError(str(error)) from error
            else:
                output = voice_models_status(client_home())
        elif args.command == "factory":
            if args.factory_command == "doctor":
                output = factory_doctor()
            elif args.factory_command == "list":
                definitions = DefinitionRepository(factory_root())
                output = {
                    "factories": [
                        {
                            "id": factory.id,
                            "name": factory.name,
                            "version": factory.version,
                            "outputs": factory.outputs,
                            "lines": [
                                {"id": line.id, "version": line.version, "inputs": line.inputs, "outputs": line.outputs}
                                for line in definitions.lines(factory.id)
                            ],
                        }
                        for factory in definitions.factories()
                    ]
                }
            elif args.factory_command == "profiles":
                def catalog(directory: Path) -> list[dict[str, Any]]:
                    values = []
                    for path in sorted(directory.glob("*.json")):
                        payload = json.loads(path.read_text(encoding="utf-8"))
                        item = {"id": str(payload.get("id", path.stem)), "version": str(payload.get("version", "")), "description": str(payload.get("description", ""))}
                        channel = payload.get("channel")
                        if isinstance(channel, dict):
                            item["channel"] = str(channel.get("id", ""))
                            item["placement"] = str(channel.get("placement", ""))
                        if isinstance(payload.get("target_duration_seconds"), int):
                            item["target_duration_seconds"] = payload["target_duration_seconds"]
                        values.append(item)
                    return values
                output = {
                    "compositions": catalog(COMPOSITION_DIR),
                    "formats": catalog(FORMAT_DIR),
                    "quality": catalog(QUALITY_DIR),
                }
            elif args.factory_command in ("produce", "decide", "progress", "cost"):
                from factory_adapters.produce import ProduceError, Workbench, parse_pairs
                try:
                    bench = Workbench(args.productions_dir or factory_runs_root() / "productions", args.production_id)
                    if args.factory_command == "produce":
                        if not bench._setup_path.is_file() and not (args.definitions and args.recipe):
                            raise ProduceError("Starting a production needs --definitions and --recipe")
                        output = bench.produce(args.definitions or "", args.recipe or "", {name: Path(value) for name, value in parse_pairs(args.input, "input").items()}, parse_pairs(args.choose, "choice"))
                    elif args.factory_command == "decide":
                        output = bench.decide(not args.reject, args.role, args.reason, args.stage)
                    elif args.factory_command == "progress":
                        output = bench.progress()
                    else:
                        output = bench.cost()
                except (ProduceError, ValueError) as error:
                    raise AtomClientError(str(error)) from error
            elif args.factory_command == "approve-brand-profile":
                try:
                    approved_path = approve_brand_candidate(args.candidate, client_home() / "brand-profiles")
                except BrandFactoryError as error:
                    raise AtomClientError(str(error)) from error
                output = {"status": "approved", "brand_profile": str(approved_path)}
            elif args.factory_command == "run" and args.factory == "brand" and args.line == "identity-to-profile":
                if args.brand_source is None:
                    raise AtomClientError("Brand Factory needs --brand-source DIR")
                brief = args.brand_brief or args.brand_source / "brand-brief.json"
                target = args.output_dir or (client_home() / "brand-profiles" / "candidates" / args.brand_source.name)
                try:
                    candidate = create_brand_candidate(args.brand_source, brief, target)
                except BrandFactoryError as error:
                    raise AtomClientError(str(error)) from error
                output = {"status": "candidate", "brand_profile": str(candidate), "next_step": f"Review the candidate, then run: atom factory approve-brand-profile {candidate}"}
            elif args.factory_command == "run":
                if args.factory != "media" or args.line not in {"newsletter-to-video", "newsletter-to-storyboard"}:
                    raise AtomClientError(f"No local runner is configured for {args.factory}/{args.line}")
                if args.deliverables is not None and args.line != "newsletter-to-video":
                    raise AtomClientError("--deliverables is supported by media/newsletter-to-video")
                if args.deliverables is not None:
                    try:
                        load_request(args.deliverables)
                    except ContentAdaptError as error:
                        raise AtomClientError(str(error)) from error
                if args.newsletter is None or args.brand_profile is None:
                    raise AtomClientError("Media Factory needs --newsletter FILE and --brand-profile FILE")
                if args.profile and any((args.composition, args.format_id, args.quality)):
                    raise AtomClientError("Use either deprecated --profile or the independent --composition, --format, and --quality inputs")
                aliases = {
                    "cinematic-editorial": ("editorial", "premium"),
                    "data-newsroom": ("data-story", "premium"),
                    "cinematic-premium-v2": ("editorial", "premium"),
                }
                legacy = aliases.get(args.profile) if args.profile else None
                composition_id, composition_path = _profile_input(args.composition or (legacy[0] if legacy else None), COMPOSITION_DIR, "editorial", "composition")
                format_id, format_path = _profile_input(args.format_id, FORMAT_DIR, "linkedin-vertical", "format")
                quality_id, quality_path = _profile_input(args.quality or (legacy[1] if legacy else None), QUALITY_DIR, "premium", "quality")
                if args.profile:
                    print(f"Deprecated preset '{args.profile}' maps to --composition {composition_id} --format {format_id} --quality {quality_id}", file=sys.stderr)
                doctor = factory_preflight(
                    composition_id=composition_id if composition_id in available_compositions() else None,
                    format_id=format_id if format_id in available_formats() else None,
                    quality_id=quality_id if quality_id in available_quality_profiles() else None,
                    factory_id=args.factory, line_id=args.line,
                    brand_profile_path=args.brand_profile,
                )
                if doctor["result"] != "passed":
                    text_error = doctor["text_service"]["error"]
                    if doctor["brand_profile"]["status"] != "approved":
                        raise AtomClientError(f"Factory is blocked: {doctor['brand_profile']['error'] or 'Brand Profile is not approved'}")
                    if doctor["image_service"]["ready"] is False:
                        raise AtomClientError("Factory is blocked: the connected Atom server does not report image generation ready. Check `atom status` on the node and `atom status --details` on this Mac.")
                    if doctor["render_service"]["ready"] is False:
                        providers = ", ".join(doctor["render_service"].get("required_providers", [])) or "remote.gpu"
                        raise AtomClientError(f"Factory Run needs an unavailable Atom Server HyperFrames provider ({providers}). Inspect `atom status --details`, update or start the server, then retry the Run.")
                    if doctor["text_service"].get("ready") is False:
                        raise AtomClientError("Factory Run needs Atom Server text inference. Inspect `atom status --details` and server logs, then retry the Run.")
                    if not doctor["profiles"].get(composition_id, False):
                        raise AtomClientError("Factory Run needs local profile or renderer inputs that are unavailable. Check the Run preflight report and install the missing local dependency.")
                    raise AtomClientError(f"Factory Run needs a connected Atom Server: {text_error or 'inspect atom status --details'}")
                inputs = {
                    "newsletter": args.newsletter,
                    "brand-profile": args.brand_profile,
                    "composition-profile": composition_path,
                    "format-profile": format_path,
                    "quality-profile": quality_path,
                }
                if args.voice is not None:
                    inputs["voice-audio"] = args.voice
                if args.music is not None:
                    inputs["music-audio"] = args.music
                if args.deliverables is not None:
                    inputs["deliverable-request"] = args.deliverables
                if args.storyboard_seed is not None:
                    inputs["storyboard-seed"] = args.storyboard_seed
                runner = factory_runner(args.factory, args.line, runs_root=args.output_dir)
                run = runner.start(inputs=inputs)
                output = runner.status(run.id)
            else:
                runner_root = args.root if args.factory_command == "export-case" else args.output_dir
                runner = factory_runner(runs_root=runner_root)
                if args.factory_command == "status":
                    output = runner.status(args.run_id)
                elif args.factory_command == "approve-treatment":
                    runner.approve_treatment(args.run_id)
                    output = runner.status(args.run_id)
                elif args.factory_command == "approve-storyboard":
                    runner.approve_storyboard(args.run_id)
                    output = runner.status(args.run_id)
                elif args.factory_command == "approve-assets":
                    runner.approve_assets(args.run_id)
                    output = runner.status(args.run_id)
                elif args.factory_command == "approve-release":
                    runner.approve_release(args.run_id)
                    output = runner.status(args.run_id)
                elif args.factory_command == "submit-scene-review":
                    run = runner.submit_scene_review(args.run_id, args.input)
                    output = runner.status(run.id)
                elif args.factory_command == "submit-sequence-review":
                    run = runner.submit_sequence_review(args.run_id, args.input)
                    output = runner.status(run.id)
                elif args.factory_command == "retry-stage":
                    run = runner.retry_stage(args.run_id, args.stage_id, args.reason)
                    output = runner.status(run.id)
                elif args.factory_command == "annotate-stage":
                    output = runner.annotate_stage(
                        args.run_id, args.stage_id, criterion_id=args.criterion, result=args.result,
                        source=args.source, actor=args.actor, comment=args.comment,
                        attempt_number=args.attempt, evidence_path=args.evidence,
                    )
                elif args.factory_command == "export-case":
                    output = runner.export_regression_case(args.run_id, args.stage_id, args.output_dir)
                else:
                    run = runner.resume(args.run_id)
                    output = runner.status(run.id)
        elif args.command == "connect":
            name = args.name or default_client_name()
            url = connection_url(args.url, args.host, args.port)
            code = args.code or input("Pairing code: ").strip()
            token = pair_node(url, name, code)
            client = AtomClient(url, token); client.require("GET", "/health")
            keychain_store(name, token); connections = load_connections(); connections["nodes"][name] = {"url": url.rstrip("/")}; connections["default"] = name; save_connections(connections)
            print(f"Connected to Atom server at {url.rstrip('/')}.\nTest Atom Skills: atom test all")
            return 0
        elif args.command == "version":
            print(f"{CLIENT_PACKAGE} {CLIENT_VERSION}"); return 0
        elif args.command == "skill" and args.skill_command in skill_registry.names:
            output = skill_registry.invoke(args.skill_command, SkillRequest(dict(vars(args)))).payload
        elif args.command == "skill" and args.skill_command in (None, "list"):
            try:
                output = skills_status(client_for(args.name))
            except AtomClientError:
                output = {"server": "not connected", "skills": local_skills_status()}
        elif args.command == "test" and args.target == "cpu":
            if args.runs != 1:
                raise AtomClientError("The local CPU media check runs once; omit --runs or use --runs 1")
            output = run_cpu_media_test(args.output_dir or Path("atom-cpu-test"), progress=print)
        else:
            client = client_for(args.name)
            if args.command == "status": output = status_details(client) if args.details else client.require("GET", "/status")
            elif args.command == "skill": output = generate_image(client, args.prompt, args.output, args.width, args.height, args.steps)
            elif args.command == "test":
                wait_until_ready(client, on_wait=print)
                if args.target == "prompt-to-motion":
                    if args.runs != 1: raise AtomClientError("prompt-to-motion test uses exactly one run")
                    print("Testing prompt-to-image and image-to-motion.")
                    output = run_prompt_to_motion_test(client, args.output_dir or Path("atom-skills-test"))
                elif args.target == "gpu":
                    default_output = Path(f"atom-gpu-test-{time.strftime('%Y%m%d-%H%M%S')}")
                    print(f"Measuring text and still-image performance with {args.runs} run(s); no video workload will be sent.")
                    output = run_gpu_test(client, args.output_dir or default_output, args.runs, progress=print)
                else:
                    noun = "run" if args.runs == 1 else "runs"
                    print(f"Testing text, code, decision, extraction, and image inference with {args.runs} {args.profile} {noun}.")
                    output = run_skill_test(client, args.output_dir or Path("atom-skills-test"), args.runs, progress=print, profile_name=args.profile)
            elif args.command == "logs": output = client.require("GET", "/logs")
            elif args.command == "image": output = generate_image(client, args.prompt, args.output, args.width, args.height, args.steps)
            elif args.command == "video": output = generate_video(client, args.prompt, args.output, args.width, args.height, args.frames, args.fps, args.steps, input_image=args.input_image)
            elif args.command == "text": output = generate_text(client, args.prompt, args.model)
            elif args.command == "code": output = generate_code(client, args.prompt, args.model)
            elif args.command == "decide":
                try: questions = json.loads(args.questions)
                except json.JSONDecodeError as error: raise AtomClientError("--questions must be valid JSON") from error
                if not isinstance(questions, dict): raise AtomClientError("--questions must be a JSON object")
                output = decide(client, args.state, questions, args.model)
            elif args.command == "extract":
                try: template = json.loads(args.template)
                except json.JSONDecodeError as error: raise AtomClientError("--template must be valid JSON") from error
                if not isinstance(template, dict): raise AtomClientError("--template must be a JSON object")
                output = extract(client, args.document, template)
            else: parser.error(f"unknown command: {args.command}")
        if args.command == "test":
            if args.target == "prompt-to-motion":
                print(json.dumps(output, indent=2))
            elif args.target == "gpu":
                print(gpu_test_summary(output))
                if output.get("result") != "passed":
                    return 2
            elif args.target == "cpu":
                print("CPU media skills passed.")
                print("Components: " + ", ".join(output["components"]))
                print(f"MP4: {output['render']['path']} · {output['render']['width']} × {output['render']['height']} · {format_elapsed_ms(round(output['render']['duration_seconds'] * 1000))}")
                print(f"CPU render: {format_elapsed_ms(output['render']['render_elapsed_ms'])}")
                print(f"Report: {output['report_file']}")
            else:
                print(skill_test_summary(output))
        elif args.command == "skill" and args.skill_command == "scene-compose":
            print("Newsletter scene project created.")
            print(f"Style: {output['style']} · {output['scenes']} scenes · {output['duration_seconds']} s")
            for attempt in output.get("validation_attempts", []):
                state = "passed" if attempt.get("status") == "passed" else "rejected"
                detail = f": {attempt['validation_error']}" if attempt.get("validation_error") else ""
                print(f"Storyboard model attempt {attempt['attempt']}: {state}{detail}")
                for normalization in attempt.get("normalizations", []):
                    print(f"Storyboard evidence normalization: {json.dumps(normalization, ensure_ascii=False, sort_keys=True)}")
            print(f"Review: {output['storyboard']}")
            print(f"Project: {output['project_dir']}")
            print(f"Apply storyboard edits: atom skill scene-compose --storyboard {output['storyboard']} --output-dir {output['project_dir']}")
            print(f"Render: atom skill scene-render --input-dir {output['project_dir']} --output linkedin-video.mp4")
        elif args.command == "skill" and args.skill_command == "style-preview":
            print("Style previews rendered locally on CPU.")
            for style in output["styles"]:
                print(f"{style['style_id']}: {style['path']}/contact-sheet.png")
                print(f"  Mobile scenes: {style['path']}/scene-1.png through scene-5.png")
                print(f"  Contrast: {style['contrast_ratio']}:1 · Profile SHA-256: {style['sha256']}")
        elif args.command == "skill" and args.skill_command == "scene-assets":
            if output.get("review_status") == "approved_by_operator":
                print("Scene images approved for recomposition.")
                print(f"Asset trace: {output['plan']}")
                print(f"Rebuild: atom skill scene-compose --storyboard {args.input_dir / 'storyboard.json'} --output-dir {args.input_dir}")
            else:
                print(f"Scene images generated: {output['generated']}")
                print(f"Review: {output['review']}")
                print(f"Asset trace: {output['plan']}")
                print(f"After review, approve and rebuild: atom skill scene-assets --input-dir {args.input_dir} --mark-reviewed")
        elif args.command == "skill" and args.skill_command == "scene-render":
            print("LinkedIn video rendered.")
            print(f"File: {output['path']} · {output['width']} × {output['height']} · {format_elapsed_ms(output['render_elapsed_ms'])}")
            print(f"Provider: {output.get('provider', 'local.cpu')}")
            print(f"Manifest: {output['manifest']}")
        elif args.command == "skill" and args.skill_command == "scene-review":
            print(f"Deterministic review: {output['result']} · {output['scenes']} scenes · style {output['style'].get('id', 'unverified')}")
            for check in output["checks"]:
                print(f"  {'passed' if check['passed'] else 'review'}  {check['id']}")
            print(f"Contact sheet: {output['contact_sheet']}")
            print(f"Report: {output['review_dir']}/report.md")
            print("Source matching does not prove semantic support; review the images, narrative, and audio manually.")
        elif args.command == "skill" and args.skill_command == "video-package":
            print(f"Video package created: {output['output_dir']}")
            for item in output["files"]:
                details = f"{item['width']} × {item['height']}" if "width" in item and "height" in item else f"{item.get('bytes', 0)} bytes"
                print(f"  {item['role']}: {item['path']} · {details}")
            print(f"Manifest: {output['manifest']}")
        elif args.command == "voice":
            if args.voice_command == "install":
                print("Local voice models installed.")
                print("Narration: Kokoro-82M · English and Spanish · CPU")
                print("Transcription: faster-whisper-small · English and Spanish · CPU")
                print(f"Install report: {output['install_report']}")
            else:
                for name, model in output["models"].items():
                    print(f"{name}: {'ready' if model['ready'] else 'missing'} · {model['id']} · {model['license']}")
                if output["ready"]:
                    print("Execution: local CPU")
                else:
                    print("Install local speech models with: atom voice install")
        else:
            print(json.dumps(output, indent=2))
        return 0
    except (AtomClientError, AtomSkillRegistryError, MotionDesignError) as error:
        print(f"atom: {error}", file=sys.stderr); return 2
    except (StoryboardError, SceneError, RenderError, MediaEffectsError, LocalSkillError, SceneAssetError, MediaAudioError, MediaTtsError, MediaReviewError, MediaPackageError, RunError, VoiceRuntimeError, OSError) as error:
        print(f"atom: {error}", file=sys.stderr); return 2
    except StyleError as error:
        print(f"atom: {error}", file=sys.stderr); return 2


if __name__ == "__main__":
    raise SystemExit(main())
