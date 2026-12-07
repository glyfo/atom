"""Local execution of one AI Factory Line through an Atom capability binding."""

from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
from datetime import datetime, timezone
from typing import Callable

from .artifacts import ArtifactRegistry
from .atom_executor import AtomCommandError, AtomExecutor, CommandResult
from .bindings import AtomLocalBinding
from .contracts import Run, SkillAttempt, StageAttempt
from .definitions import DefinitionRepository, LineDefinition
from .run_store import RunStore
from .stage_view import StageView
from atom_skill_registry import AtomSkillRegistry, AtomSkillRegistryError, SkillRequest
from media_profiles import MediaProfileError, resolve_media_profile


class RunError(RuntimeError):
    """The local Run cannot advance."""


@dataclass(frozen=True)
class LocalRunner:
    definitions: DefinitionRepository
    line: LineDefinition
    binding: AtomLocalBinding
    store: RunStore
    artifacts: ArtifactRegistry
    atom: AtomExecutor
    skill_registry: AtomSkillRegistry | None = None

    @classmethod
    def create(
        cls, *, factory_root: Path, runs_root: Path, atom_root: Path, binding_path: Path,
        factory_id: str = "media", line_id: str = "newsletter-to-video",
        skill_registry: AtomSkillRegistry | None = None,
    ) -> "LocalRunner":
        definitions = DefinitionRepository(factory_root)
        line = definitions.load_line(factory_id, line_id)
        definitions.validate_line(line)
        binding = AtomLocalBinding.load(binding_path)
        binding.validate_against_line(line, factory=factory_id)
        store = RunStore(runs_root)
        return cls(
            definitions, line, binding, store,
            ArtifactRegistry(store, definitions.factory(factory_id).version, definitions=definitions),
            AtomExecutor(sys.executable, atom_root / "atom_client.py"), skill_registry,
        )

    def start(self, *, inputs: dict[str, Path]) -> Run:
        expected = set(self.line.inputs)
        optional_inputs = {"voice-audio", "music-audio", "storyboard-seed"}
        if not expected.issubset(inputs) or set(inputs) - expected - optional_inputs:
            accepted = sorted(expected | optional_inputs)
            raise RunError(f"Run inputs must include {sorted(expected)} and may include {accepted}")
        if "music-audio" in inputs and "voice-audio" not in inputs:
            raise RunError("music-audio requires voice-audio because Atom mixes music beneath narration")
        run = self.store.create(Run.create(self.line.factory, self.line.id, self.line.version))
        workspace = self._workspace(run.id)
        for artifact_type, source in inputs.items():
            copied = workspace / "inputs" / f"{artifact_type}-{source.name}"
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copied)
            if artifact_type == "brand-profile" and (source.parent / "assets").is_dir():
                shutil.copytree(source.parent / "assets", copied.parent / "assets", dirs_exist_ok=True)
            if artifact_type in expected:
                self.artifacts.register_file(run, artifact_type, self.definitions.artifact_version(artifact_type), "input", copied)
        selectors: dict[str, object] = {}
        for artifact_type in ("composition-profile", "format-profile", "quality-profile"):
            payload = json.loads(inputs[artifact_type].read_text(encoding="utf-8"))
            selectors[artifact_type.replace("-profile", "_profile")] = payload.get("id")
            selectors[f"{artifact_type.replace('-profile', '_profile')}_path"] = str(
                (workspace / "inputs" / f"{artifact_type}-{inputs[artifact_type].name}").relative_to(workspace)
            )
        seed = inputs.get("storyboard-seed")
        seed_evidence = None
        if seed is not None:
            seed_copy = workspace / "inputs" / f"storyboard-seed-{seed.name}"
            seed_evidence = {"path": str(seed_copy.relative_to(workspace)), "sha256": hashlib.sha256(seed_copy.read_bytes()).hexdigest()}
        self.store.write_evidence(run.id, "execution.json", {**selectors, "project_dir": "workspace/project", "storyboard_seed": seed_evidence})
        self.store.set_status(run.id, "running")
        return self.resume(run.id)

    def resume(self, run_id: str) -> Run:
        record = self.store.load(run_id)
        if record["status"] == "done":
            return self._run_from_record(record)
        run = self._run_from_record(record)
        self.store.set_status(run_id, "running")
        self._refresh_trace(run)
        remaining = [stage_id for stage_id in self.line.stages if not self._stage_done(run_id, stage_id)]
        while remaining:
            stage_id = next(
                (stage for stage in remaining if self._dependencies_done(run_id, stage) and self._inputs_available(run_id, stage)),
                None,
            )
            if stage_id is None:
                raise RunError(f"No runnable Stage remains for Run '{run_id}'; check Stage dependencies")
            gate = self._stage_gate(stage_id)
            if gate is not None and not self._approved(run_id, gate):
                status = self._gate_status(gate["evidence"])
                self.store.set_status(run_id, status)
                self._refresh_trace(replace(run, status=status))
                return replace(run, status=status)  # type: ignore[arg-type]
            try:
                self._run_stage(run, stage_id)
            except (AtomCommandError, AtomSkillRegistryError, FileNotFoundError, RunError, ValueError) as error:
                self._write_failed_attempt(run, stage_id, str(error))
                stage_view = StageView(
                    store=self.store, artifacts=self.artifacts, definitions=self.definitions, line=self.line,
                )
                stage_view.fail(run, stage_id, self._attempt_number(run.id, stage_id) - 1, str(error))
                self.store.set_status(run_id, "failed")
                self._refresh_trace(replace(run, status="failed"))
                return replace(run, status="failed")
            if gate is not None and gate["kind"] == "review-submission":
                report = self._review_report(run_id, stage_id)
                self._archive_review_submission(run_id, gate["evidence"])
                if report.get("decision") == "revise":
                    self._invalidate_for_review(run_id, stage_id)
                    remaining = [item for item in self.line.stages if not self._stage_done(run_id, item)]
                    continue
            remaining.remove(stage_id)
        self.store.set_status(run_id, "done")
        self._refresh_trace(replace(run, status="done"))
        return replace(run, status="done")

    def approve_treatment(self, run_id: str) -> None:
        self._approve(run_id, "awaiting_treatment_approval", "treatment-approval", "directorial-treatment")

    def approve_storyboard(self, run_id: str) -> None:
        self._approve(run_id, "awaiting_storyboard_approval", "storyboard-approval", "storyboard")

    def approve_assets(self, run_id: str) -> None:
        self._approve(run_id, "awaiting_asset_approval", "asset-approval", "asset-set")

    def approve_release(self, run_id: str) -> None:
        self._approve(run_id, "awaiting_release_approval", "release-approval", "video")

    def _approve(self, run_id: str, status: str, evidence: str, artifact_type: str) -> None:
        self._assert_status(run_id, status)
        artifact = self.artifacts.resolve(run_id, artifact_type)
        self.store.write_evidence(run_id, f"{evidence}.json", {
            "approved": True,
            "artifact_type": artifact_type,
            "artifact_sha256": artifact.sha256,
            "approved_at": datetime.now(timezone.utc).isoformat(),
        })

    def submit_scene_review(self, run_id: str, source: Path) -> Run:
        return self._submit_review(run_id, source, evidence="scene-review-submission", status="awaiting_scene_review")

    def submit_sequence_review(self, run_id: str, source: Path) -> Run:
        return self._submit_review(run_id, source, evidence="sequence-review-submission", status="awaiting_sequence_review")

    def _submit_review(self, run_id: str, source: Path, *, evidence: str, status: str) -> Run:
        self._assert_status(run_id, status)
        try:
            review = json.loads(source.expanduser().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RunError(f"Cannot read review submission JSON: {source}") from error
        if not isinstance(review, dict):
            raise RunError("Review submission must be a JSON object")
        if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
            raise RunError("Review submission must identify reviewer")
        if review.get("decision") not in {"passed", "revise"}:
            raise RunError("Review decision must be passed or revise")
        preview_dir = self._workspace(run_id) / "project" / ("scene-previews" if evidence == "scene-review-submission" else "sequence-preview")
        try:
            preview_manifest = json.loads((preview_dir / "manifest.json").read_text(encoding="utf-8"))
            preview_record = preview_manifest.get("render", {}) if isinstance(preview_manifest, dict) else {}
            preview_sha256 = preview_record.get("sha256") if isinstance(preview_record, dict) else None
        except (OSError, json.JSONDecodeError):
            preview_sha256 = None
        if not isinstance(preview_sha256, str) or review.get("preview_sha256") != preview_sha256:
            raise RunError("Review submission does not match the current preview. Use its current review-template.json.")
        trace_id = hashlib.sha256(f"{run_id}:{evidence}:{time.time_ns()}".encode()).hexdigest()[:32]
        self.store.write_evidence(run_id, f"{evidence}.json", {
            "approved": True, "review": review, "submitted_at": datetime.now(timezone.utc).isoformat(),
            "trace_id": trace_id, "input_sha256": hashlib.sha256(source.expanduser().read_bytes()).hexdigest(),
            "reviewed_preview_sha256": preview_sha256,
        })
        return self.resume(run_id)

    def status(self, run_id: str) -> dict[str, object]:
        value = self.store.load(run_id)
        pending = [stage for stage in self.line.stages if not self._stage_done(run_id, stage)]
        value["next_stage"] = next(
            (stage for stage in pending if self._dependencies_done(run_id, stage) and self._inputs_available(run_id, stage)),
            pending[0] if pending else None,
        )
        value["run_dir"] = str(self.store.run_dir(run_id))
        value["line_output_dir"] = str(self.store.run_dir(run_id) / self.line.id)
        value["trace_file"] = str(self.store.run_dir(run_id) / self.line.id / "trace.json")
        next_stage = value.get("next_stage")
        if isinstance(next_stage, str):
            definition = self.definitions.stage(next_stage, self.line.factory)
            value["next_stage_name"] = definition.get("display_name", next_stage)
            value["next_production_phase"] = definition.get("production_phase")
            value["next_stage_dir"] = str(StageView(
                store=self.store, artifacts=self.artifacts, definitions=self.definitions, line=self.line,
            ).stage_dir(run_id, next_stage))
        return value

    def _run_stage(self, run: Run, stage_id: str) -> None:
        attempt = StageAttempt.pending(run.id, stage_id, self._attempt_number(run.id, stage_id))
        self.store.write_attempt(replace(attempt, status="running"), {"status": "running"})
        stage_view = StageView(
            store=self.store, artifacts=self.artifacts, definitions=self.definitions, line=self.line,
        )
        stage_view.prepare(run, stage_id, attempt.number)
        results = self._execute_atom(run, stage_id)
        instances = self._collect(run, stage_id)
        if stage_id == "audio.mix":
            # The silent master remains in the immutable Artifact store, but its
            # workspace copy is an implementation intermediate, not a delivery.
            (self._workspace(run.id) / "intermediates" / "rendered-video.mp4").unlink(missing_ok=True)
        attempt_payload = {
            "status": "done", "commands": [self._command_dict(item) for item in results],
            "skill_attempts": [item.to_dict() for item in self._skill_attempts(stage_id, results)],
            "artifacts": [item.id for item in instances],
        }
        self.store.write_attempt(replace(attempt, status="done"), attempt_payload)
        stage_view.complete(run, stage_id, attempt.number, instances, {
            "attempt": replace(attempt, status="done").to_dict(), "payload": attempt_payload,
        })

    def _refresh_trace(self, run: Run) -> None:
        StageView(
            store=self.store, artifacts=self.artifacts, definitions=self.definitions, line=self.line,
        ).refresh_trace(run)

    def _execute_atom(self, run: Run, stage_id: str) -> list[CommandResult]:
        binding = self.binding.stages[stage_id]
        workspace = self._workspace(run.id)
        if stage_id == "profile.resolve":
            inputs = workspace / "inputs"
            brand_path = next(inputs.glob("brand-profile-*"), None)
            if brand_path is None:
                raise RunError("Run is missing its Brand Profile input")
            try:
                resolve_media_profile(
                    brand_path,
                    str(self._selector(run.id, "composition-profile")),
                    str(self._selector(run.id, "format-profile")),
                    str(self._selector(run.id, "quality-profile")),
                    workspace / "project",
                    composition_path=self._selector_path(run.id, "composition-profile"),
                    format_path=self._selector_path(run.id, "format-profile"),
                    quality_path=self._selector_path(run.id, "quality-profile"),
                )
            except MediaProfileError as error:
                raise RunError(str(error)) from error
            return [CommandResult(("skill", "profile-resolve"), 0, "resolved-media-profile.json\n", "")]
        profile = self._resolved_style(run.id)
        style_path = str(workspace / "project" / "render-style.json")
        composition_rules = profile.get("composition_rules", {})
        recipe = composition_rules.get("effects_recipe", "premium-v2") if isinstance(composition_rules, dict) else "premium-v2"
        pattern = composition_rules.get("pattern", "hook-story-cta") if isinstance(composition_rules, dict) else "hook-story-cta"
        results: list[CommandResult] = []
        for command in binding.commands:
            arguments = self._atom_arguments(command, stage_id, workspace, style_path, str(recipe), str(pattern), binding.arguments)
            if self.skill_registry is None:
                result = self.atom.run(arguments, cwd=workspace)
                if command == "video-validate":
                    try:
                        payload = json.loads(result.stdout)
                    except json.JSONDecodeError:
                        payload = {"status": "succeeded", "output": result.stdout}
                    self._write_final_video_report(workspace, payload)
                results.append(result)
                continue
            skill_started = str(time.time_ns())
            result = self.skill_registry.invoke(
                command,
                SkillRequest(self._skill_request(command, stage_id, workspace, style_path, str(recipe), binding.arguments)),
            )
            if result.status != "succeeded":
                raise RunError(f"Atom Skill '{command}' returned {result.status}")
            if command == "video-validate":
                self._write_final_video_report(workspace, result.payload)
            if command in {"audio-evaluate", "captions-verify"}:
                self._write_measurement_report(workspace, command, result.payload)
            skill_ended = str(time.time_ns())
            results.append(CommandResult((command,), 0, json.dumps(result.payload, default=str), "", skill_started, skill_ended))
        return results

    def _skill_request(
        self, command: str, stage: str, workspace: Path, style: str, recipe: str, binding_args: tuple[str, ...],
    ) -> dict[str, object]:
        """Build a typed, in-process request for Atom's executable Skill registry."""
        project = workspace / "project"
        newsletter = next((workspace / "inputs").glob("newsletter-*"), workspace / "inputs" / "newsletter.md")
        if command == "scene-compose":
            run_id = workspace.parent.name
            resolved = self._resolved_style(run_id)
            composition_rules = resolved.get("composition_rules", {})
            voice = resolved.get("voice", {})
            return {
                "newsletter": newsletter if stage == "video.blueprint.design" and not any((workspace / "inputs").glob("storyboard-seed-*")) else None,
                "storyboard": next((workspace / "inputs").glob("storyboard-seed-*"), None) if stage == "video.blueprint.design" else project / "storyboard.json",
                "source": newsletter if stage == "video.blueprint.design" and any((workspace / "inputs").glob("storyboard-seed-*")) else None, "source_url": None, "duration": self.line.target_duration_seconds,
                "audience": "LinkedIn professionals", "tone": voice.get("tone", "clear, informed, and conversational") if isinstance(voice, dict) else "clear, informed, and conversational",
                "model": "lfm3-1.7b", "pattern": composition_rules.get("pattern", "hook-story-cta") if isinstance(composition_rules, dict) else "hook-story-cta", "style": style,
                "output_dir": project, "name": None, "factory_stage": stage,
            }
        if command == "content-extract":
            return {"newsletter": newsletter, "output": project / "content-brief.json", "name": None}
        if command == "scene-plan":
            return {"project_dir": project, "duration": self.line.target_duration_seconds}
        if command == "scene-components":
            return {"project_dir": project}
        if command in {"scene-preview", "sequence-preview"}:
            return {
                "project_dir": project,
                "output_dir": project / ("scene-previews" if command == "scene-preview" else "sequence-preview"),
                "provider": "remote.gpu", "quality": "low", "name": None,
            }
        if command in {"scene-review-submit", "sequence-review-submit"}:
            kind = "scene" if command == "scene-review-submit" else "sequence"
            evidence = "scene-review-submission.json" if kind == "scene" else "sequence-review-submission.json"
            return {
                "project_dir": project,
                "evidence_path": self.store.run_dir(workspace.parent.name) / "evidence" / evidence,
                "output": project / "review" / ("scene-review-report.json" if kind == "scene" else "sequence-review-report.json"),
                "kind": kind,
            }
        if command == "scene-assets":
            imagery = self._resolved_style(workspace.parent.name).get("imagery", {})
            return {
                "input_dir": project, "generate_missing": "--generate-missing" in binding_args,
                "scene": None, "mark_reviewed": "--mark-reviewed" in binding_args,
                "force": False,
                "width": int(imagery.get("minimum_width", 1024)) if isinstance(imagery, dict) else 1024,
                "height": int(imagery.get("minimum_height", 1536)) if isinstance(imagery, dict) else 1536,
                "steps": 12, "name": None,
            }
        if command == "voice-generate":
            return {
                "narrative": project / "narrative.json", "output": project / "voice.wav",
                "voice": None, "rate": 180, "provided_voice": self._audio_input(workspace, "voice-audio"),
            }
        if command == "audio-transcribe":
            return {"input": workspace / "delivery" / "video.mp4", "output": workspace / "delivery" / "subtitles.srt", "language": None}
        if command == "scene-effects":
            return {"input_dir": project, "recipe": recipe, "effects": None}
        if command.startswith("motion-") and command != "motion-evaluate":
            return {"input_dir": project, "scene": None, "config": None, "factory_execution": True}
        if command == "motion-evaluate":
            return {
                "input_dir": project,
                "video": workspace / "intermediates" / "rendered-video.mp4",
                "output_dir": project / "review" / "motion",
            }
        if command == "scene-review":
            return {
                "input_dir": project, "output_dir": project / "review",
                "video": workspace / "delivery" / "video.mp4" if stage == "video.review" else None,
            }
        if command == "scene-render":
            provider = next((item.split("=", 1)[1] for item in binding_args if item.startswith("--provider=")), "local.cpu")
            return {"input_dir": project, "output": workspace / "intermediates" / "rendered-video.mp4", "preset": "linkedin", "provider": provider}
        if command == "audio-mix":
            supplied_voice = next((workspace / "inputs").glob("voice-audio-*"), None)
            return {
                "skill_command": command, "input": workspace / "intermediates" / "rendered-video.mp4",
                "voice": supplied_voice or project / "voice.wav",
                "music": self._audio_input(workspace, "music-audio"),
                "output": workspace / "delivery" / "video.mp4", "duration_policy": "strict" if supplied_voice else "fit", "music_gain": 0.16,
            }
        if command == "video-validate":
            return {"skill_command": command, "input": workspace / "delivery" / "video.mp4"}
        if command == "audio-evaluate":
            return {"input": workspace / "delivery" / "video.mp4"}
        if command == "captions-verify":
            return {"input": workspace / "delivery" / "subtitles.srt", "video": workspace / "delivery" / "video.mp4"}
        if command == "thumbnail-generate":
            return {"input": workspace / "delivery" / "video.mp4", "output": workspace / "delivery" / "thumbnail.png", "timestamp": 1.0}
        if command == "release-record":
            return {"package": workspace / "delivery" / "package", "output": project / "review" / "release-evidence.json"}
        if command == "script-to-captions":
            return {"skill_command": command, "input": project / "caption-cues.json", "output": workspace / "delivery" / "subtitles.srt"}
        if command == "video-package":
            return {
                "input": workspace / "delivery" / "video.mp4", "review_dir": project / "review",
                "subtitles": workspace / "delivery" / "subtitles.srt",
                "human_reviewed": True, "thumbnail_at": 1.0, "alternate": [],
                "output_dir": workspace / "delivery" / "package",
            }
        raise RunError(f"Unsupported Atom Skill '{command}' for stage '{stage}'")

    def _atom_arguments(self, command: str, stage: str, workspace: Path, style: str, recipe: str, pattern: str, binding_args: tuple[str, ...]) -> list[str]:
        project = workspace / "project"
        inputs = workspace / "inputs"
        newsletter = next(inputs.glob("newsletter-*"), inputs / "newsletter.md")
        if command == "scene-compose":
            input_storyboard = next(inputs.glob("storyboard-seed-*"), None)
            stage_args = ["--factory-stage", stage] if stage == "video.blueprint.design" else []
            if input_storyboard is not None:
                return ["skill", command, "--storyboard", str(input_storyboard), "--source", str(newsletter), "--duration", str(self.line.target_duration_seconds), "--style", style, "--pattern", pattern, "--output-dir", str(project), *stage_args]
            return ["skill", command, "--newsletter", str(newsletter), "--duration", str(self.line.target_duration_seconds), "--style", style, "--pattern", pattern, "--output-dir", str(project), *stage_args]
        if command == "content-extract":
            return ["skill", command, "--newsletter", str(newsletter), "--output", str(project / "content-brief.json")]
        if command == "scene-plan":
            return ["skill", command, "--project-dir", str(project), "--duration", str(self.line.target_duration_seconds)]
        if command == "scene-components":
            return ["skill", command, "--project-dir", str(project)]
        if command in {"scene-preview", "sequence-preview"}:
            output_dir = project / ("scene-previews" if command == "scene-preview" else "sequence-preview")
            return ["skill", command, "--project-dir", str(project), "--output-dir", str(output_dir), "--provider=remote.gpu", "--quality=low"]
        if command in {"scene-review-submit", "sequence-review-submit"}:
            kind = "scene" if command == "scene-review-submit" else "sequence"
            evidence = "scene-review-submission.json" if kind == "scene" else "sequence-review-submission.json"
            output = project / "review" / ("scene-review-report.json" if kind == "scene" else "sequence-review-report.json")
            return ["skill", command, "--project-dir", str(project), "--evidence-path", str(self.store.run_dir(workspace.parent.name) / "evidence" / evidence), "--output", str(output)]
        if command == "content-extract":
            return ["skill", command, "--newsletter", str(newsletter), "--output", str(project / "content-brief.json")]
        if command == "scene-plan":
            return ["skill", command, "--project-dir", str(project), "--duration", str(self.line.target_duration_seconds)]
        if command == "scene-components":
            return ["skill", command, "--project-dir", str(project)]
        if command in {"scene-preview", "sequence-preview"}:
            output_dir = project / ("scene-previews" if command == "scene-preview" else "sequence-preview")
            return ["skill", command, "--project-dir", str(project), "--output-dir", str(output_dir), *binding_args]
        if command == "scene-assets":
            return ["skill", command, "--input-dir", str(project), *binding_args]
        if command == "voice-generate":
            arguments = ["skill", command, "--narrative", str(project / "narrative.json"), "--output", str(project / "voice.wav")]
            provided_voice = self._audio_input(workspace, "voice-audio")
            if provided_voice is not None:
                arguments.extend(["--provided-voice", str(provided_voice)])
            return arguments
        if command == "scene-effects":
            return ["skill", command, "--input-dir", str(project), "--recipe", recipe]
        if command.startswith("motion-") and command != "motion-evaluate":
            return ["skill", command, "--input-dir", str(project)]
        if command == "motion-evaluate":
            return [
                "skill", command, "--input-dir", str(project),
                "--video", str(workspace / "intermediates" / "rendered-video.mp4"),
                "--output-dir", str(project / "review" / "motion"),
            ]
        if command == "scene-review":
            arguments = ["skill", command, "--input-dir", str(project), "--output-dir", str(project / "review")]
            if stage == "video.review":
                arguments.extend(["--video", str(workspace / "delivery" / "video.mp4")])
            return arguments
        if command == "scene-render":
            return ["skill", command, "--input-dir", str(project), "--output", str(workspace / "intermediates" / "rendered-video.mp4"), *binding_args]
        if command == "audio-mix":
            supplied_voice = next((workspace / "inputs").glob("voice-audio-*"), None)
            voice = supplied_voice or project / "voice.wav"
            music = self._audio_input(workspace, "music-audio")
            arguments = ["skill", command, "--input", str(workspace / "intermediates" / "rendered-video.mp4"), "--voice", str(voice), "--output", str(workspace / "delivery" / "video.mp4"), "--duration-policy", "strict" if supplied_voice else "fit"]
            if music is not None:
                arguments.extend(["--music", str(music)])
            return arguments
        if command == "video-validate":
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4")]
        if command == "audio-evaluate":
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4")]
        if command == "captions-verify":
            return ["skill", command, "--input", str(workspace / "delivery" / "subtitles.srt"), "--video", str(workspace / "delivery" / "video.mp4")]
        if command == "thumbnail-generate":
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4"), "--output", str(workspace / "delivery" / "thumbnail.png")]
        if command == "release-record":
            return ["skill", command, "--package", str(workspace / "delivery" / "package"), "--output", str(project / "review" / "release-evidence.json")]
        if command == "script-to-captions":
            return ["skill", command, "--input", str(project / "caption-cues.json"), "--output", str(workspace / "delivery" / "subtitles.srt")]
        if command == "audio-transcribe":
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4"), "--output", str(workspace / "delivery" / "subtitles.srt")]
        if command == "video-package":
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4"), "--subtitles", str(workspace / "delivery" / "subtitles.srt"), "--review-dir", str(project / "review"), "--human-reviewed", "--output-dir", str(workspace / "delivery" / "package")]
        raise RunError(f"Unsupported Atom command '{command}' for stage '{stage}'")

    def _collect(self, run: Run, stage_id: str):
        workspace = self._workspace(run.id)
        project = workspace / "project"
        collector = self.binding.stages[stage_id].collector
        files: dict[str, Path] = {
            "resolved-media-profile": project / "resolved-media-profile.json",
            "content-brief": project / "content-brief.json",
            "video-blueprint": project / "video-blueprint.json",
            "directorial-treatment": project / "directorial-treatment.json",
            "scene-plan": project / "scene-plan.json",
            "scene-components": project / "scene-components",
            "scene-previews": project / "scene-previews",
            "scene-review-report": project / "review" / "scene-review-report.json",
            "sequence-preview": project / "sequence-preview",
            "sequence-review-report": project / "review" / "sequence-review-report.json",
            "narrative": project / "narrative.json",
            "asset-set": project / "asset-plan.json",
            "voice-audio": project / "voice.wav",
            "approved-asset-set": project / "asset-plan.json",
            "timeline": project / "scene.json",
            "motion-plan": project / "motion-plan.json",
            "motion-report": project / "review" / "motion" / "motion-evaluation.json",
            "caption-cues": project / "caption-cues.json",
            "quality-report": project / "review" / "premium-quality.json",
            "rendered-video": workspace / "intermediates" / "rendered-video.mp4",
            "video": workspace / "delivery" / "video.mp4",
            "thumbnail": workspace / "delivery" / "thumbnail.png",
            "subtitles": workspace / "delivery" / "subtitles.srt",
            "release-evidence": project / "review" / "release-evidence.json",
            "audio-report": project / "review" / "audio-report.json",
            "caption-report": project / "review" / "caption-report.json",
        }
        outputs = self.definitions.stage(stage_id)["outputs"]
        if not isinstance(outputs, list):
            raise RunError(f"Stage '{stage_id}' has no output list")
        if collector == "video-package":
            source = workspace / "delivery" / "package"
            return [self.artifacts.register_directory(run, "video-package", self.definitions.artifact_version("video-package"), stage_id, source)]
        if collector in {"scene-components", "scene-previews", "sequence-preview"}:
            source = files[collector]
            return [self.artifacts.register_directory(run, collector, self.definitions.artifact_version(collector), stage_id, source)]
        source = files.get(collector)
        if source is None:
            raise RunError(f"No collector source for '{collector}'")
        if collector == "quality-report":
            if stage_id == "video.validate":
                source = project / "review" / "final-video.json"
            elif stage_id == "video.review":
                review_path = project / "review" / "report.json"
                try:
                    review = json.loads(review_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as error:
                    raise RunError("Final scene review report is unavailable") from error
                video_path = (workspace / "delivery" / "video.mp4").resolve()
                if review.get("final_video_sampled") != str(video_path):
                    raise RunError("Final scene review did not sample the exact delivery video")
                video_digest = hashlib.sha256(video_path.read_bytes()).hexdigest()
                if review.get("final_video_sha256") != video_digest:
                    raise RunError("Final scene review hash does not match the delivery video")
                if review.get("result") != "passed":
                    raise RunError("Final visual review did not pass")
                checks = review.get("checks", [])
                if not isinstance(checks, list):
                    raise RunError("Final scene review checks are invalid")
                normalized = {
                    "subject": "final-video",
                    "result": "passed",
                    "checks": [
                        {
                            "criterion": check.get("id", "scene-review"),
                            "method": "deterministic",
                            "result": "passed" if check.get("passed") is True else "failed",
                            "evidence": {key: value for key, value in check.items() if key not in {"id", "passed"}},
                        }
                        for check in checks if isinstance(check, dict)
                    ],
                }
                if any(check["result"] != "passed" for check in normalized["checks"]):
                    raise RunError("Final visual review contains failed checks")
                source = project / "review" / "final-quality-report.json"
                source.write_text(json.dumps(normalized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            report = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(report, dict) or report.get("status", report.get("result")) not in {"passed", "succeeded"}:
                raise RunError("Quality report did not pass")
        primary = self.artifacts.register_file(run, collector, self.definitions.artifact_version(collector), stage_id, source)
        if stage_id == "video.blueprint.design":
            narrative = files["narrative"]
            return [
                primary,
                self.artifacts.register_file(run, "narrative", self.definitions.artifact_version("narrative"), stage_id, narrative),
                self.artifacts.register_file(run, "directorial-treatment", self.definitions.artifact_version("directorial-treatment"), stage_id, files["directorial-treatment"]),
            ]
        if stage_id == "scene.plan":
            return [
                primary,
                self.artifacts.register_file(run, "storyboard", self.definitions.artifact_version("storyboard"), stage_id, project / "storyboard.json"),
            ]
        if stage_id == "timeline.compose":
            cues = files["caption-cues"]
            return [
                primary,
                self.artifacts.register_file(run, "caption-cues", self.definitions.artifact_version("caption-cues"), stage_id, cues),
            ]
        if stage_id == "motion.design":
            return [
                primary,
                self.artifacts.register_file(run, "timeline", self.definitions.artifact_version("timeline"), stage_id, files["timeline"]),
            ]
        return [primary]

    def _write_failed_attempt(self, run: Run, stage_id: str, message: str) -> None:
        skipped = {
            "scene.plan": ["assets.produce", "scene.preview", "sequence.preview", "video.render"],
            "quality.evaluate": ["sequence.preview", "video.render"],
        }.get(stage_id)
        if skipped:
            self.store.write_evidence(run.id, f"preflight-{stage_id.replace('.', '-')}.json", {
                "schema": "atom.factory-preflight-check/v1",
                "check_id": f"{stage_id}.acceptance",
                "status": "failed",
                "reason": message,
                "stage": stage_id,
                "skipped_operations": skipped,
                "remote_operations_skipped": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        existing = sorted((self.store.run_dir(run.id) / "attempts").glob(f"*-{stage_id}.json"))
        if existing:
            record = json.loads(existing[-1].read_text(encoding="utf-8"))
            raw_attempt = record.get("attempt") if isinstance(record, dict) else None
            if isinstance(raw_attempt, dict) and raw_attempt.get("status") == "running":
                attempt = StageAttempt(
                    id=str(raw_attempt["id"]), run_id=run.id, stage=stage_id,
                    number=int(raw_attempt["number"]), status="failed",
                )
                self.store.write_attempt(attempt, {"status": "failed", "error": message})
                return
        attempt = StageAttempt.pending(run.id, stage_id, self._attempt_number(run.id, stage_id))
        self.store.write_attempt(replace(attempt, status="failed"), {"status": "failed", "error": message})

    def _workspace(self, run_id: str) -> Path:
        path = self.store.run_dir(run_id) / "workspace"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _selector(self, run_id: str, input_name: str) -> object:
        key = input_name.replace("-profile", "_profile")
        evidence = json.loads((self.store.run_dir(run_id) / "evidence" / "execution.json").read_text(encoding="utf-8"))
        return evidence.get(key)

    def _selector_path(self, run_id: str, input_name: str) -> Path:
        key = f"{input_name.replace('-profile', '_profile')}_path"
        evidence = json.loads((self.store.run_dir(run_id) / "evidence" / "execution.json").read_text(encoding="utf-8"))
        relative = evidence.get(key)
        if not isinstance(relative, str):
            raise RunError(f"Run is missing its {input_name} source path")
        path = (self._workspace(run_id) / relative).resolve()
        try:
            path.relative_to(self._workspace(run_id).resolve())
        except ValueError as error:
            raise RunError(f"{input_name} source escapes the Run workspace") from error
        return path

    def _resolved_style(self, run_id: str) -> dict[str, object]:
        path = self._workspace(run_id) / "project" / "resolved-media-profile.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RunError("Resolved media profile is unavailable") from error
        if not isinstance(value, dict):
            raise RunError("Resolved media profile is invalid")
        return value

    @staticmethod
    def _audio_input(workspace: Path, artifact_type: str) -> Path | None:
        generated = workspace / "project" / "voice.wav" if artifact_type == "voice-audio" else None
        if generated is not None and generated.is_file():
            return generated
        return next((workspace / "inputs").glob(f"{artifact_type}-*"), None)

    @staticmethod
    def _write_final_video_report(workspace: Path, payload: object) -> None:
        if not isinstance(payload, dict) or payload.get("status") != "succeeded":
            raise RunError("Final video validation did not succeed")
        target = workspace / "project" / "review" / "final-video.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"subject": "final-video", "result": "passed", "checks": payload}, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def _write_measurement_report(workspace: Path, command: str, payload: object) -> None:
        if not isinstance(payload, dict) or payload.get("result") != "passed":
            raise RunError(f"{command} did not pass")
        name = "audio-report.json" if command == "audio-evaluate" else "caption-report.json"
        target = workspace / "project" / "review" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def _review_report(self, run_id: str, stage_id: str) -> dict[str, object]:
        name = "scene-review-report.json" if stage_id == "scene.review" else "sequence-review-report.json"
        path = self._workspace(run_id) / "project" / "review" / name
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise RunError(f"Review report is missing or invalid: {path}") from error
        if not isinstance(value, dict) or value.get("decision") not in {"passed", "revise"}:
            raise RunError(f"Review report has no valid decision: {path}")
        return value

    def _archive_review_submission(self, run_id: str, evidence: str) -> None:
        source = self.store.run_dir(run_id) / "evidence" / f"{evidence}.json"
        if not source.is_file():
            return
        raw = json.loads(source.read_text(encoding="utf-8"))
        attempt = 1
        if isinstance(raw, dict) and isinstance(raw.get("review"), dict):
            history = self.store.run_dir(run_id) / "evidence" / "reviews"
            history.mkdir(parents=True, exist_ok=True)
            existing = list(history.glob(f"{evidence}-*.json"))
            attempt = len(existing) + 1
            target = history / f"{evidence}-{attempt:03d}.json"
            shutil.move(str(source), target)

    def _invalidate_for_review(self, run_id: str, stage_id: str) -> None:
        report = self._review_report(run_id, stage_id)
        # Scene patches do not change source claims, treatment, narration, or
        # generated images. Rebuild scene components and downstream renders;
        # content-addressed components retain hashes for unchanged scenes.
        evidence_name = "scene-revisions.json" if stage_id == "scene.review" else "sequence-revisions.json"
        changed_ids = report.get("scene_ids", []) if stage_id == "sequence.review" else [
            item.get("scene_id") for item in report.get("scenes", [])
            if isinstance(item, dict) and item.get("decision") == "revise"
        ]
        downstream = list(self.line.stages[self.line.stages.index("scene.component.build"):])
        reason = f"superseded after {stage_id} requested revisions for {', '.join(map(str, changed_ids))}"
        stage_view = StageView(store=self.store, artifacts=self.artifacts, definitions=self.definitions, line=self.line)
        for affected in downstream:
            self.store.supersede_stage_attempt(run_id, affected, reason)
            stage_path = stage_view.stage_dir(run_id, affected) / "evidence" / "stage.json"
            if stage_path.is_file():
                try:
                    record = json.loads(stage_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    record = {}
                if isinstance(record, dict) and record.get("status") == "passed":
                    record.update({"status": "superseded", "superseded_reason": reason, "superseded_by": stage_id})
                    stage_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.store.write_evidence(run_id, evidence_name, {
            "source_review_stage": stage_id,
            "decision": report.get("decision"),
            "scene_ids": changed_ids,
            "report_sha256": hashlib.sha256(json.dumps(report, sort_keys=True).encode("utf-8")).hexdigest(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        })

    def _stage_done(self, run_id: str, stage_id: str) -> bool:
        paths = sorted((self.store.run_dir(run_id) / "attempts").glob(f"*-{stage_id}.json"))
        if not paths:
            return False
        return json.loads(paths[-1].read_text(encoding="utf-8"))["attempt"]["status"] == "done"

    def _dependencies_done(self, run_id: str, stage_id: str) -> bool:
        dependencies = self.definitions.stage(stage_id).get("depends_on", [])
        if not isinstance(dependencies, list) or not all(isinstance(item, str) for item in dependencies):
            raise RunError(f"Stage '{stage_id}' has invalid dependencies")
        return all(self._stage_done(run_id, dependency) for dependency in dependencies)

    def _inputs_available(self, run_id: str, stage_id: str) -> bool:
        stage = self.definitions.stage(stage_id, self.line.factory)
        inputs = stage.get("inputs")
        if not isinstance(inputs, list) or not all(isinstance(item, str) for item in inputs):
            raise RunError(f"Stage '{stage_id}' has invalid Artifact inputs")
        try:
            for artifact_type in inputs:
                instance = self.artifacts.resolve(run_id, artifact_type)
                if instance.validation.get("status") != "passed":
                    return False
        except FileNotFoundError:
            return False
        return True

    def _stage_gate(self, stage_id: str) -> dict[str, str] | None:
        raw = self.definitions.stage(stage_id).get("gate")
        if raw in ({}, None):
            return None
        if not isinstance(raw, dict):
            raise RunError(f"Stage '{stage_id}' gate must be an object")
        kind, evidence = raw.get("kind"), raw.get("evidence")
        if kind not in {"human-approval", "review-submission"} or not isinstance(evidence, str) or not evidence:
            raise RunError(f"Stage '{stage_id}' has an invalid gate")
        artifact = raw.get("artifact")
        if artifact is not None and (not isinstance(artifact, str) or not artifact):
            raise RunError(f"Stage '{stage_id}' gate artifact must be a nonempty string")
        return {"kind": kind, "evidence": evidence, **({"artifact": artifact} if artifact else {})}

    @staticmethod
    def _gate_status(evidence: str) -> str:
        statuses = {
            "treatment-approval": "awaiting_treatment_approval",
            "storyboard-approval": "awaiting_storyboard_approval",
            "asset-approval": "awaiting_asset_approval",
            "scene-review-submission": "awaiting_scene_review",
            "sequence-review-submission": "awaiting_sequence_review",
            "release-approval": "awaiting_release_approval",
        }
        try:
            return statuses[evidence]
        except KeyError as error:
            raise RunError(f"No Run status is defined for gate evidence '{evidence}'") from error

    def _skill_attempts(self, stage_id: str, results: list[CommandResult]) -> list[SkillAttempt]:
        stage = self.definitions.stage(stage_id)
        implementations = self.binding.implementations_for_stage(stage_id, stage)
        by_command = {result.argv[1] if len(result.argv) > 1 else result.argv[0]: result for result in results}
        attempts: list[SkillAttempt] = []
        for implementation in implementations:
            result = by_command.get(implementation.atom_skill)
            if result is None:
                raise RunError(f"Stage '{stage_id}' did not execute Atom Skill '{implementation.atom_skill}'")
            attempts.append(SkillAttempt(
                factory_skill=implementation.factory_skill,
                atom_skill=implementation.atom_skill,
                status="done",
                evidence=self._command_dict(result),
            ))
        return attempts

    def _attempt_number(self, run_id: str, stage_id: str) -> int:
        return 1 + sum(path.name.endswith(f"-{stage_id}.json") for path in (self.store.run_dir(run_id) / "attempts").glob("*.json"))

    def _approved(self, run_id: str, gate: dict[str, str]) -> bool:
        path = self.store.run_dir(run_id) / "evidence" / f"{gate['evidence']}.json"
        if not path.is_file():
            return False
        evidence = json.loads(path.read_text(encoding="utf-8"))
        if evidence.get("approved") is not True:
            return False
        artifact_type = gate.get("artifact")
        if not artifact_type:
            return True
        try:
            artifact = self.artifacts.resolve(run_id, artifact_type)
        except FileNotFoundError:
            return False
        return evidence.get("artifact_type") == artifact_type and evidence.get("artifact_sha256") == artifact.sha256

    def _assert_status(self, run_id: str, status: str) -> None:
        if self.store.load(run_id).get("status") != status:
            raise RunError(f"Run '{run_id}' is not {status}")

    @staticmethod
    def _command_dict(result: CommandResult) -> dict[str, object]:
        return {
            "argv": list(result.argv), "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
            "start_time_unix_nano": result.start_time_unix_nano,
            "end_time_unix_nano": result.end_time_unix_nano,
        }

    @staticmethod
    def _run_from_record(record: dict[str, object]) -> Run:
        return Run(**{key: str(record[key]) for key in ("id", "factory", "line", "line_version", "status", "created_at")})
