"""Local execution of one AI Factory Line through an Atom capability binding."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
from pathlib import Path
import shutil
import sys
from typing import Callable

from .artifacts import ArtifactRegistry
from .atom_executor import AtomCommandError, AtomExecutor, CommandResult
from .bindings import AtomLocalBinding
from .contracts import Run, SkillAttempt, StageAttempt
from .definitions import DefinitionRepository, LineDefinition
from .run_store import RunStore
from atom_skill_registry import AtomSkillRegistry, AtomSkillRegistryError, SkillRequest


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
        optional_audio = {"voice-audio", "music-audio"}
        if not expected.issubset(inputs) or set(inputs) - expected - optional_audio:
            accepted = sorted(expected | optional_audio)
            raise RunError(f"Run inputs must include {sorted(expected)} and may include {accepted}")
        if "music-audio" in inputs and "voice-audio" not in inputs:
            raise RunError("music-audio requires voice-audio because Atom mixes music beneath narration")
        profile_id = self._profile_id(inputs["production-profile"])
        self.binding.profile(profile_id)
        run = self.store.create(Run.create(self.line.factory, self.line.id, self.line.version))
        workspace = self._workspace(run.id)
        for artifact_type, source in inputs.items():
            copied = workspace / "inputs" / f"{artifact_type}-{source.name}"
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copied)
            if artifact_type in expected:
                self.artifacts.register_file(run, artifact_type, self.definitions.artifact_version(artifact_type), "input", copied)
        self.store.write_evidence(run.id, "execution.json", {"production_profile": profile_id, "project_dir": "workspace/project"})
        self.store.set_status(run.id, "running")
        return self.resume(run.id)

    def resume(self, run_id: str) -> Run:
        record = self.store.load(run_id)
        if record["status"] in {"done", "failed"}:
            return self._run_from_record(record)
        run = self._run_from_record(record)
        self.store.set_status(run_id, "running")
        remaining = [stage_id for stage_id in self.line.stages if not self._stage_done(run_id, stage_id)]
        while remaining:
            stage_id = next(
                (stage for stage in remaining if self._dependencies_done(run_id, stage) and self._inputs_available(run_id, stage)),
                None,
            )
            if stage_id is None:
                raise RunError(f"No runnable Stage remains for Run '{run_id}'; check Stage dependencies")
            gate = self._stage_gate(stage_id)
            if gate is not None and not self._approved(run_id, f"{gate['evidence']}.json"):
                status = self._gate_status(gate["evidence"])
                self.store.set_status(run_id, status)
                return replace(run, status=status)  # type: ignore[arg-type]
            try:
                self._run_stage(run, stage_id)
            except (AtomCommandError, AtomSkillRegistryError, FileNotFoundError, RunError, ValueError) as error:
                self._write_failed_attempt(run, stage_id, str(error))
                self.store.set_status(run_id, "failed")
                return replace(run, status="failed")
            remaining.remove(stage_id)
        self.store.set_status(run_id, "done")
        return replace(run, status="done")

    def approve_assets(self, run_id: str) -> None:
        self._assert_status(run_id, "awaiting_asset_approval")
        self.store.write_evidence(run_id, "asset-approval.json", {"approved": True})

    def approve_release(self, run_id: str) -> None:
        self._assert_status(run_id, "awaiting_release_approval")
        self.store.write_evidence(run_id, "release-approval.json", {"approved": True})

    def status(self, run_id: str) -> dict[str, object]:
        value = self.store.load(run_id)
        pending = [stage for stage in self.line.stages if not self._stage_done(run_id, stage)]
        value["next_stage"] = next(
            (stage for stage in pending if self._dependencies_done(run_id, stage) and self._inputs_available(run_id, stage)),
            pending[0] if pending else None,
        )
        value["run_dir"] = str(self.store.run_dir(run_id))
        return value

    def _run_stage(self, run: Run, stage_id: str) -> None:
        attempt = StageAttempt.pending(run.id, stage_id, self._attempt_number(run.id, stage_id))
        self.store.write_attempt(replace(attempt, status="running"), {"status": "running"})
        results = self._execute_atom(run, stage_id)
        instances = self._collect(run, stage_id)
        self.store.write_attempt(replace(attempt, status="done"), {
            "status": "done", "commands": [self._command_dict(item) for item in results],
            "skill_attempts": [item.to_dict() for item in self._skill_attempts(stage_id, results)],
            "artifacts": [item.id for item in instances],
        })

    def _execute_atom(self, run: Run, stage_id: str) -> list[CommandResult]:
        binding = self.binding.stages[stage_id]
        workspace = self._workspace(run.id)
        profile = self.binding.profile(self._profile_for_run(run.id))
        results: list[CommandResult] = []
        for command in binding.commands:
            arguments = self._atom_arguments(command, stage_id, workspace, profile.style, profile.effects_recipe, binding.arguments)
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
            result = self.skill_registry.invoke(
                command,
                SkillRequest(self._skill_request(command, stage_id, workspace, profile.style, profile.effects_recipe, binding.arguments)),
            )
            if result.status != "succeeded":
                raise RunError(f"Atom Skill '{command}' returned {result.status}")
            if command == "video-validate":
                self._write_final_video_report(workspace, result.payload)
            if command in {"audio-evaluate", "captions-verify"}:
                self._write_measurement_report(workspace, command, result.payload)
            results.append(CommandResult((command,), 0, json.dumps(result.payload, default=str), ""))
        return results

    def _skill_request(
        self, command: str, stage: str, workspace: Path, style: str, recipe: str, binding_args: tuple[str, ...],
    ) -> dict[str, object]:
        """Build a typed, in-process request for Atom's executable Skill registry."""
        project = workspace / "project"
        newsletter = next((workspace / "inputs").glob("newsletter-*"), workspace / "inputs" / "newsletter.md")
        if command == "scene-compose":
            return {
                "newsletter": newsletter if stage == "content.extract" else None,
                "storyboard": None if stage == "content.extract" else project / "storyboard.json",
                "source": None, "source_url": None, "duration": 45,
                "audience": "LinkedIn professionals", "tone": "clear, informed, and conversational",
                "model": "lfm3-1.7b", "pattern": None, "style": style,
                "output_dir": project, "name": None,
            }
        if command == "scene-assets":
            return {
                "input_dir": project, "generate_missing": "--generate-missing" in binding_args,
                "scene": None, "mark_reviewed": "--mark-reviewed" in binding_args,
                "force": False, "width": 1024, "height": 576, "steps": 12, "name": None,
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
        if command == "scene-review":
            return {"input_dir": project, "output_dir": project / "review", "video": None}
        if command == "scene-render":
            return {"input_dir": project, "output": workspace / "delivery" / "rendered-video.mp4", "preset": "linkedin"}
        if command == "audio-mix":
            supplied_voice = self._audio_input(workspace, "voice-audio")
            return {
                "skill_command": command, "input": workspace / "delivery" / "rendered-video.mp4",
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
                "human_reviewed": True, "thumbnail_at": None, "alternate": [],
                "output_dir": workspace / "delivery" / "package",
            }
        raise RunError(f"Unsupported Atom Skill '{command}' for stage '{stage}'")

    def _atom_arguments(self, command: str, stage: str, workspace: Path, style: str, recipe: str, binding_args: tuple[str, ...]) -> list[str]:
        project = workspace / "project"
        inputs = workspace / "inputs"
        newsletter = next(inputs.glob("newsletter-*"), inputs / "newsletter.md")
        if command == "scene-compose" and stage == "content.extract":
            return ["skill", command, "--newsletter", str(newsletter), "--style", style, "--output-dir", str(project)]
        if command == "scene-compose":
            return ["skill", command, "--storyboard", str(project / "storyboard.json"), "--style", style, "--output-dir", str(project)]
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
        if command == "scene-review":
            return ["skill", command, "--input-dir", str(project), "--output-dir", str(project / "review")]
        if command == "scene-render":
            return ["skill", command, "--input-dir", str(project), "--output", str(workspace / "delivery" / "rendered-video.mp4")]
        if command == "audio-mix":
            supplied_voice = self._audio_input(workspace, "voice-audio")
            voice = supplied_voice or project / "voice.wav"
            music = self._audio_input(workspace, "music-audio")
            arguments = ["skill", command, "--input", str(workspace / "delivery" / "rendered-video.mp4"), "--voice", str(voice), "--output", str(workspace / "delivery" / "video.mp4"), "--duration-policy", "strict" if supplied_voice else "fit"]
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
            return ["skill", command, "--input", str(workspace / "delivery" / "video.mp4"), "--review-dir", str(project / "review"), "--human-reviewed", "--output-dir", str(workspace / "delivery" / "package")]
        raise RunError(f"Unsupported Atom command '{command}' for stage '{stage}'")

    def _collect(self, run: Run, stage_id: str):
        workspace = self._workspace(run.id)
        project = workspace / "project"
        collector = self.binding.stages[stage_id].collector
        files: dict[str, Path] = {
            "content-brief": project / "content-brief.json",
            "video-blueprint": project / "video-blueprint.json",
            "narrative": project / "narrative.json",
            "asset-set": project / "asset-plan.json",
            "voice-audio": project / "voice.wav",
            "approved-asset-set": project / "asset-plan.json",
            "timeline": project / "scene.json",
            "caption-cues": project / "caption-cues.json",
            "quality-report": project / "review" / "premium-quality.json",
            "rendered-video": workspace / "delivery" / "rendered-video.mp4",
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
        source = files.get(collector)
        if source is None:
            raise RunError(f"No collector source for '{collector}'")
        if collector == "quality-report":
            if stage_id == "video.validate":
                source = project / "review" / "final-video.json"
            report = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(report, dict) or report.get("status", report.get("result")) not in {"passed", "succeeded"}:
                raise RunError("Quality report did not pass")
        primary = self.artifacts.register_file(run, collector, self.definitions.artifact_version(collector), stage_id, source)
        if stage_id == "video.blueprint.design":
            narrative = files["narrative"]
            return [
                primary,
                self.artifacts.register_file(run, "narrative", self.definitions.artifact_version("narrative"), stage_id, narrative),
            ]
        if stage_id == "timeline.compose":
            cues = files["caption-cues"]
            return [
                primary,
                self.artifacts.register_file(run, "caption-cues", self.definitions.artifact_version("caption-cues"), stage_id, cues),
            ]
        return [primary]

    def _write_failed_attempt(self, run: Run, stage_id: str, message: str) -> None:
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

    def _profile_for_run(self, run_id: str) -> str:
        evidence = json.loads((self.store.run_dir(run_id) / "evidence" / "execution.json").read_text(encoding="utf-8"))
        value = evidence.get("production_profile")
        if not isinstance(value, str):
            raise RunError("Run has no production profile")
        return value

    @staticmethod
    def _profile_id(path: Path) -> str:
        value = json.loads(path.read_text(encoding="utf-8"))
        profile_id = (value.get("id") or value.get("style_id")) if isinstance(value, dict) else None
        if not isinstance(profile_id, str) or not profile_id:
            raise RunError("production-profile must be a JSON object with a nonempty id or style_id")
        return profile_id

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

    def _stage_done(self, run_id: str, stage_id: str) -> bool:
        return any(path.name.endswith(f"-{stage_id}.json") and json.loads(path.read_text())["attempt"]["status"] == "done" for path in (self.store.run_dir(run_id) / "attempts").glob("*.json"))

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
        if kind != "human-approval" or not isinstance(evidence, str) or not evidence:
            raise RunError(f"Stage '{stage_id}' has an invalid gate")
        return {"kind": kind, "evidence": evidence}

    @staticmethod
    def _gate_status(evidence: str) -> str:
        statuses = {
            "asset-approval": "awaiting_asset_approval",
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

    def _approved(self, run_id: str, name: str) -> bool:
        path = self.store.run_dir(run_id) / "evidence" / name
        return path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("approved") is True

    def _assert_status(self, run_id: str, status: str) -> None:
        if self.store.load(run_id).get("status") != status:
            raise RunError(f"Run '{run_id}' is not {status}")

    @staticmethod
    def _command_dict(result: CommandResult) -> dict[str, object]:
        return {"argv": list(result.argv), "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr}

    @staticmethod
    def _run_from_record(record: dict[str, object]) -> Run:
        return Run(**{key: str(record[key]) for key in ("id", "factory", "line", "line_version", "status", "created_at")})
