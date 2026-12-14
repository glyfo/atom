"""The registry of the `atom skill` commands: which command runs which function."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Callable
from atom_media.checks import LocalSkillError, evaluate_audio, inspect_audio, linkedin_render_plan, script_to_captions, validate_video, verify_captions
from atom_media.effects import COMPONENTS as MEDIA_EFFECT_COMPONENTS, apply_to_bundle as apply_media_effects
from media_motion import evaluate_render as evaluate_motion_render
from atom_media.style_preview import render_style_preview
from atom_media.audio_files import mix_audio
from atom_media.tts import synthesize_narration
from atom_media.voice import VoiceRuntimeError, status as voice_models_status, synthesize as synthesize_voice, transcribe as transcribe_voice
from atom_media.review import scene_review
from atom_media.newsletter_stages import build_scene_components, build_scene_plan
from atom_media.reviews import consume_review_submission
from atom_media.packaging import generate_thumbnail, package_video
from atom_media.deliverables import ContentAdaptError, create_deliverables
from atom_skill_registry import AtomSkillRegistry, SkillRequest, SkillResult

from atom_capabilities.atom_server import AtomClientError, apply_remote_motion_skill, client_for, client_home, generate_remote_gpu_motion, generate_text
from atom_media.composition import _write_factory_timeline_artifacts, _write_json, apply_media_component, compose_newsletter_project, extract_newsletter_content, generate_image_to_motion, generate_scene_assets, render_factory_preview, render_scene_project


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
