"""Build the Finder-visible Stage tree and the Line's single OTLP trace."""

from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any
from uuid import uuid4

from .artifacts import ArtifactRegistry
from .contracts import ArtifactInstance, Run
from .definitions import DefinitionRepository, LineDefinition
from .run_store import RunStore
from .trace_html import write_trace_html


class StageView:
    def __init__(
        self,
        *,
        store: RunStore,
        artifacts: ArtifactRegistry,
        definitions: DefinitionRepository,
        line: LineDefinition,
    ) -> None:
        self.store = store
        self.artifacts = artifacts
        self.definitions = definitions
        self.line = line

    def prepare(self, run: Run, stage_id: str, attempt_number: int) -> Path:
        """Create the Stage's readable input/output/evidence folders."""
        directory = self.stage_dir(run.id, stage_id)
        if attempt_number == 1:
            target = directory
        else:
            target = directory / "attempts" / f"attempt-{attempt_number:03d}"
        for name in ("input", "output", "evidence"):
            (target / name).mkdir(parents=True, exist_ok=True)

        stage = self.definitions.stage(stage_id, self.line.factory)
        inputs = stage.get("inputs", [])
        outputs = stage.get("outputs", [])
        if isinstance(inputs, list):
            for artifact_type in inputs:
                if not isinstance(artifact_type, str):
                    continue
                try:
                    instance = self.artifacts.resolve(run.id, artifact_type)
                except FileNotFoundError:
                    continue
                self._expose_artifact(run.id, instance, target / "input" / artifact_type)

        stage_record: dict[str, Any] = {
            "stage": stage_id,
            "stage_version": stage.get("version", "unknown"),
            "line_version": self.line.version,
            "objective": stage.get("objective", ""),
            "purpose": stage.get("purpose", ""),
            "skills": list(stage.get("skills", [])) if isinstance(stage.get("skills"), list) else [],
            "acceptance": list(stage.get("acceptance", [])) if isinstance(stage.get("acceptance"), list) else [],
            "execution_mode": stage.get("execution", {}).get("mode", "") if isinstance(stage.get("execution"), dict) else "",
            "attempt": attempt_number,
            "inputs": list(inputs) if isinstance(inputs, list) else [],
            "expected_outputs": list(outputs) if isinstance(outputs, list) else [],
            "status": "running",
            "start_time_unix_nano": str(time.time_ns()),
            "input_artifacts": [],
        }
        if isinstance(inputs, list):
            for artifact_type in inputs:
                if isinstance(artifact_type, str):
                    try:
                        instance = self.artifacts.resolve(run.id, artifact_type)
                    except FileNotFoundError:
                        continue
                    stage_record["input_artifacts"].append(self._artifact_ref(run.id, instance))
        self._write_json(target / "evidence" / "stage.json", stage_record)
        self._write_json(target / "evidence" / "evaluation.json", self._empty_evaluation(stage_record))
        self._write_stage_guides(directory, target, stage, attempt_number, "running", stage_record)
        self.refresh_index(run)
        return target

    def complete(
        self,
        run: Run,
        stage_id: str,
        attempt_number: int,
        instances: list[ArtifactInstance],
        attempt_record: dict[str, Any],
    ) -> None:
        target = self.stage_dir(run.id, stage_id)
        if attempt_number > 1:
            target = target / "attempts" / f"attempt-{attempt_number:03d}"
        for instance in instances:
            self._expose_artifact(run.id, instance, target / "output" / instance.type)
        self._write_json(target / "evidence" / "attempt.json", attempt_record)
        previous = json.loads((target / "evidence" / "stage.json").read_text(encoding="utf-8"))
        evaluation = self._evaluate_acceptance(previous, attempt_record, failed=False)
        self._write_json(target / "evidence" / "evaluation.json", evaluation)
        previous.update({
            "status": "passed",
            "outputs": [item.type for item in instances],
            "output_artifacts": [self._artifact_ref(run.id, item) for item in instances],
            "end_time_unix_nano": str(time.time_ns()),
            "attempt_record": attempt_record,
            "acceptance_evaluation": evaluation,
        })
        self._write_json(target / "evidence" / "stage.json", previous)
        stage = self.definitions.stage(stage_id, self.line.factory)
        self._write_stage_guides(self.stage_dir(run.id, stage_id), target, stage, attempt_number, "passed", previous)
        self._write_trace(run)
        self.refresh_index(run)

    def fail(self, run: Run, stage_id: str, attempt_number: int, message: str, execution: dict[str, Any] | None = None) -> None:
        target = self.stage_dir(run.id, stage_id)
        if attempt_number > 1:
            target = target / "attempts" / f"attempt-{attempt_number:03d}"
        evidence = target / "evidence" / "stage.json"
        if evidence.is_file():
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload.update({"status": "failed", "error": message, "end_time_unix_nano": str(time.time_ns())})
            execution_record = {**(execution or {}), "error": message}
            payload["attempt_record"] = {"payload": execution_record}
            evaluation = self._evaluate_acceptance(payload, execution_record, failed=True)
            self._write_json(target / "evidence" / "evaluation.json", evaluation)
            payload["acceptance_evaluation"] = evaluation
            self._write_json(evidence, payload)
            evaluation_path = target / "evidence" / "evaluation.json"
            if not evaluation_path.is_file():
                self._write_json(evaluation_path, self._empty_evaluation(payload))
            stage = self.definitions.stage(stage_id, self.line.factory)
            self._write_stage_guides(self.stage_dir(run.id, stage_id), target, stage, attempt_number, "failed", payload)
            self._write_trace(run)
            self.refresh_index(run)

    def annotate_criterion(
        self, run: Run, stage_id: str, attempt_number: int, *, criterion_id: str,
        result: str, source: str, actor: str, comment: str, evidence_path: Path | None = None,
    ) -> dict[str, Any]:
        """Append a criterion-level evaluation tied to one immutable Stage attempt."""
        target = self.stage_dir(run.id, stage_id)
        if attempt_number > 1:
            target = target / "attempts" / f"attempt-{attempt_number:03d}"
        record_path = target / "evidence" / "stage.json"
        if not record_path.is_file():
            raise FileNotFoundError(f"No evidence record for Stage {stage_id} attempt {attempt_number}")
        stage_record = json.loads(record_path.read_text(encoding="utf-8"))
        declared = stage_record.get("acceptance", [])
        if criterion_id not in declared:
            raise ValueError(f"Unknown acceptance criterion '{criterion_id}' for Stage '{stage_id}'")
        evaluation_path = target / "evidence" / "evaluation.json"
        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8")) if evaluation_path.is_file() else self._empty_evaluation(stage_record)
        event_id = f"feedback-{uuid4().hex}"
        verification_source = source
        evidence_ref: dict[str, str] | None = None
        if evidence_path is not None:
            evidence_file = evidence_path.expanduser().resolve()
            if not evidence_file.is_file():
                raise FileNotFoundError(f"Evaluation evidence file does not exist: {evidence_file}")
            destination = target / "evidence" / "feedback" / f"{event_id}-{evidence_file.name}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(evidence_file, destination)
            evidence_ref = {"path": str(destination.relative_to(target)), "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()}
        event = {
            "id": event_id, "criterion_id": criterion_id, "result": result, "source": verification_source,
            "actor": actor, "comment": comment.strip(), "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "evidence": evidence_ref,
        }
        events = evaluation.setdefault("feedback", [])
        if not isinstance(events, list):
            events = []
            evaluation["feedback"] = events
        events.append(event)
        criteria = evaluation.setdefault("criteria", [])
        criterion = next((item for item in criteria if isinstance(item, dict) and item.get("id") == criterion_id), None)
        if criterion is None:
            criterion = {"id": criterion_id}
            criteria.append(criterion)
        criterion.update({"result": result, "source": verification_source, "actor": actor, "comment": comment.strip(), "evidence": evidence_ref, "feedback_id": event_id})
        results = [item.get("result", "not_evaluated") for item in criteria if isinstance(item, dict)]
        evaluation["result"] = "failed" if "failed" in results else "needs_review" if "needs_review" in results else "passed" if results and all(item == "passed" for item in results) else "incomplete"
        self._write_json(evaluation_path, evaluation)
        stage_record["acceptance_evaluation"] = evaluation
        self._write_json(record_path, stage_record)
        self._write_trace(run)
        return evaluation

    @staticmethod
    def _empty_evaluation(stage_record: dict[str, Any]) -> dict[str, Any]:
        return {
            "schema": "atom.factory-stage-evaluation/v1",
            "stage": stage_record.get("stage"),
            "stage_version": stage_record.get("stage_version"),
            "attempt": stage_record.get("attempt"),
            "result": "incomplete",
            "criteria": [
                {"id": criterion, "result": "not_evaluated", "source": None, "actor": None, "comment": "", "evidence": None}
                for criterion in stage_record.get("acceptance", []) if isinstance(criterion, str)
            ],
            "feedback": [],
        }

    @classmethod
    def _evaluate_acceptance(
        cls, stage_record: dict[str, Any], attempt_record: dict[str, Any], *, failed: bool,
    ) -> dict[str, Any]:
        """Record only explicit criterion evidence; unknown checks stay unevaluated."""
        evaluation = cls._empty_evaluation(stage_record)
        payload = attempt_record.get("payload", attempt_record)
        payload = payload if isinstance(payload, dict) else {}
        observed: list[tuple[str, dict[str, Any]]] = []
        for section in (payload.get("commands", []), payload.get("skill_attempts", [])):
            if not isinstance(section, list):
                continue
            for item in section:
                if not isinstance(item, dict):
                    continue
                evidence = item.get("evidence", item)
                evidence = evidence if isinstance(evidence, dict) else {}
                stdout = evidence.get("stdout")
                if not isinstance(stdout, str):
                    continue
                try:
                    report = json.loads(stdout)
                except json.JSONDecodeError:
                    continue
                cls._find_check_records(report, str(item.get("atom_skill", "command")), observed)
        criterion_map = {str(item.get("id")): item for item in evaluation["criteria"] if isinstance(item, dict)}
        for check_id, check in observed:
            normalized = check_id.lower().replace("_", "-")
            criterion = criterion_map.get(check_id) or next((value for key, value in criterion_map.items() if key.lower().replace("_", "-") == normalized), None)
            if criterion is not None and isinstance(check.get("passed"), bool):
                criterion.update({
                    "result": "passed" if check["passed"] else "failed",
                    "source": str(check.get("source", "deterministic")),
                    "actor": check.get("evaluator", "Atom Skill"),
                    "comment": str(check.get("message", check.get("meaning", ""))),
                    "evidence": {"executor": check.get("executor", ""), "check_id": check_id},
                })
        if failed:
            error_texts = [str(payload.get("error", ""))]
            for attempt in payload.get("generation_attempts", []) if isinstance(payload.get("generation_attempts"), list) else []:
                if isinstance(attempt, dict):
                    error_texts.append(str(attempt.get("validation_error", "")))
            combined = " ".join(error_texts).lower()
            if "source_quote_ids" in combined or "unknown source" in combined:
                cls._set_failure(criterion_map, "source-coverage", "Validator rejected a scene's source quote reference.")
            if "unsupported visual_mode" in combined or "schema" in combined and "invalid" in combined:
                cls._set_failure(criterion_map, "schema-valid", "Validator rejected a field or schema value in the generated output.")
        results = [item.get("result", "not_evaluated") for item in evaluation["criteria"]]
        evaluation["result"] = "failed" if "failed" in results else "needs_review" if "needs_review" in results else "passed" if results and all(item == "passed" for item in results) else "incomplete"
        return evaluation

    @staticmethod
    def _find_check_records(value: Any, executor: str, found: list[tuple[str, dict[str, Any]]]) -> None:
        if isinstance(value, dict):
            checks = value.get("checks")
            if isinstance(checks, list):
                for check in checks:
                    if isinstance(check, dict):
                        identifier = check.get("criterion_id", check.get("id"))
                        if isinstance(identifier, str):
                            found.append((identifier, {**check, "executor": executor}))
            for nested in value.values():
                StageView._find_check_records(nested, executor, found)
        elif isinstance(value, list):
            for nested in value:
                StageView._find_check_records(nested, executor, found)

    @staticmethod
    def _set_failure(criteria: dict[str, dict[str, Any]], criterion_id: str, explanation: str) -> None:
        criterion = criteria.get(criterion_id)
        if criterion is not None:
            criterion.update({"result": "failed", "source": "deterministic", "actor": "Stage validator", "comment": explanation})

    def stage_dir(self, run_id: str, stage_id: str) -> Path:
        index = self.line.stages.index(stage_id) + 1
        slug = stage_id.strip().lower().replace(".", "-").replace("_", "-")
        return self.store.run_dir(run_id) / "stages" / f"{index:02d}-{slug}"

    def _write_stage_guides(
        self,
        stage_root: Path,
        attempt_root: Path,
        stage: dict[str, object],
        attempt_number: int,
        status: str,
        record: dict[str, Any],
    ) -> None:
        """Explain the Stage folder and distinguish its evidence from the Run trace."""
        stage_id = str(stage.get("id", "unknown"))
        stage_version = str(stage.get("version", "unknown"))
        display_name = str(stage.get("display_name", stage_id))
        objective = str(stage.get("objective", ""))
        inputs = stage.get("inputs", [])
        outputs = stage.get("outputs", [])
        input_names = ", ".join(str(item) for item in inputs) if isinstance(inputs, list) else "No declared inputs"
        output_names = ", ".join(str(item) for item in outputs) if isinstance(outputs, list) else "No declared outputs"
        attempt_root.mkdir(parents=True, exist_ok=True)
        attempt_label = f"attempt-{attempt_number:03d}" if attempt_root != stage_root else "attempt 001"
        current_status = str(record.get("status", status))
        stage_readme = (
            f"# {display_name}\n\n"
            f"- Stage ID: `{stage_id}`\n"
            f"- Stage definition version: `{stage_version}`\n"
            f"- Line definition version: `{self.line.version}`\n"
            f"- Latest attempt: `{attempt_label}` ({current_status})\n\n"
            f"{objective}\n\n"
            f"- Declared inputs: {input_names}\n"
            f"- Declared outputs: {output_names}\n\n"
            "## Folders\n\n"
            "- `input/`: immutable Artifact snapshots consumed by this Stage.\n"
            "- `output/`: Artifacts produced by this Stage. Each Artifact has an `artifact.json` with its type, hash, validation state, and source Stage.\n"
            "- `evidence/`: records that explain this Stage execution and its checks; see its README.\n"
            "- `attempts/`: additional numbered attempts when this Stage is retried. Each attempt has its own input, output, and evidence.\n\n"
            "The visual timeline is `../../trace.html`; the raw OTLP/JSON export is `../../trace.json`. Both cover the full Run and all Stage/Skill spans.\n"
        )
        (stage_root / "README.md").write_text(stage_readme, encoding="utf-8")
        if attempt_root != stage_root:
            (attempt_root / "README.md").write_text(
                f"# {display_name} — {attempt_label}\n\n"
                f"- Stage: `{stage_id}` v`{stage_version}`\n"
                f"- Line: `{self.line.id}` v`{self.line.version}`\n"
                f"- Status: **{current_status}**\n"
                f"- Declared inputs: {input_names}\n"
                f"- Declared outputs: {output_names}\n\n"
                "Open `input/` to see the Artifacts consumed and `output/` to see the Artifacts produced. "
                "Open `evidence/` for the execution record and validation evidence. The complete ordered trace is at `../../../../trace.json` from this attempt folder.\n",
                encoding="utf-8",
            )
        evidence_readme = (
            f"# Evidence — {display_name}, {attempt_label}\n\n"
            "This folder records why this Stage attempt passed, failed, or is still running. It is not the Artifact input/output store and it is not a second trace.\n\n"
            "- `stage.json`: Stage ID and definition versions, status, timestamps, and references to input/output Artifacts.\n"
            "- `attempt.json`: execution result for this attempt, including the Skills invoked and their reported evidence, when available.\n"
            "- `evaluation.json`: per-criterion result, verification source, evaluator, comment, and append-only feedback history. Unevaluated criteria remain explicit.\n"
            "- `feedback/`: copied files attached as evidence to a criterion annotation, with recorded hashes.\n"
            "- Additional validation or review records belong here when the Stage produces them.\n\n"
            "For the visual timeline, open `trace.html` at the Run root. The canonical raw trace is the single `trace.json` there. Artifact contents are in the sibling `input/` and `output/` folders.\n"
        )
        (attempt_root / "evidence" / "README.md").write_text(evidence_readme, encoding="utf-8")

    def _expose_artifact(self, run_id: str, instance: ArtifactInstance, destination: Path) -> None:
        source = (self.store.run_dir(run_id) / instance.location).resolve()
        destination.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            self._link_or_copy(source, destination / source.name)
        elif source.is_dir():
            for item in sorted(source.rglob("*")):
                relative = item.relative_to(source)
                target = destination / relative
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                elif item.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self._link_or_copy(item, target)
        self._write_json(destination / "artifact.json", instance.to_dict())

    @staticmethod
    def _link_or_copy(source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.unlink(missing_ok=True)
        try:
            destination.symlink_to(source.resolve())
        except OSError:
            shutil.copy2(source, destination)

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def refresh_index(self, run: Run) -> None:
        """Write producer-facing Run and Line indexes from stage evidence."""
        self._write_line_guide(run)

    def _write_line_guide(self, run: Run) -> None:
        """Keep only numbered Stages and trace.json visible at Line level."""
        root = self.store.run_dir(run.id)
        root.mkdir(parents=True, exist_ok=True)
        notes = self.store.runtime_dir(run.id) / "notes"
        for name in ("README.md", "production-board.md"):
            stale = root / name
            if stale.is_file():
                notes.mkdir(parents=True, exist_ok=True)
                stale.replace(notes / name)
        usage_path = self.store.runtime_dir(run.id) / "evidence" / "remote-usage.json"
        self._write_json(usage_path, self._remote_usage_summary(run.id))

    def _artifact_ref(self, run_id: str, instance: ArtifactInstance) -> dict[str, str]:
        path = (self.store.run_dir(run_id) / instance.location).resolve()
        return {
            "type": instance.type,
            "uri": path.as_uri(),
            "path": str(path),
            "sha256": instance.sha256,
            "status": str(instance.validation.get("status", "unknown")),
        }

    def _remote_usage_summary(self, run_id: str) -> dict[str, Any]:
        """Summarize remote service use using fields reported by the provider."""
        remote_stages = {"assets.produce", "scene.preview", "sequence.preview", "video.render"}
        operations: list[dict[str, Any]] = []
        for path in sorted((self.store.runtime_dir(run_id) / "attempts").glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            attempt = record.get("attempt", {}) if isinstance(record, dict) else {}
            payload = record.get("payload", {}) if isinstance(record, dict) else {}
            stage_id = str(attempt.get("stage", "")) if isinstance(attempt, dict) else ""
            if stage_id not in remote_stages or not isinstance(payload, dict):
                continue
            skill_rows = payload.get("skill_attempts", [])
            skill_evidence = {}
            if isinstance(skill_rows, list) and skill_rows:
                first = skill_rows[0]
                skill_evidence = first.get("evidence", {}) if isinstance(first, dict) else {}
            skill_evidence = skill_evidence if isinstance(skill_evidence, dict) else {}
            output: dict[str, Any] = {}
            stdout = skill_evidence.get("stdout")
            if isinstance(stdout, str):
                try:
                    decoded = json.loads(stdout)
                    output = decoded if isinstance(decoded, dict) else {}
                except json.JSONDecodeError:
                    output = {}
            execution = output.get("execution") if isinstance(output.get("execution"), dict) else {}
            started = skill_evidence.get("start_time_unix_nano")
            ended = skill_evidence.get("end_time_unix_nano")
            elapsed_ms = None
            if isinstance(started, str) and isinstance(ended, str):
                try:
                    elapsed_ms = max(0, round((int(ended) - int(started)) / 1_000_000))
                except ValueError:
                    pass
            generated = output.get("generated")
            operations.append({
                "stage": stage_id,
                "status": attempt.get("status", "unknown") if isinstance(attempt, dict) else "unknown",
                "provider": output.get("provider", execution.get("provider")),
                "server_version": output.get("server_version", execution.get("server_version")),
                "renderer_version": output.get("renderer_version", execution.get("renderer_version")),
                "gpu_evidence": {key: execution[key] for key in ("browser_gpu", "browser_renderer", "gpu", "video_encoder", "gpu_encoding") if key in execution},
                "elapsed_ms": elapsed_ms,
                "generated_assets": generated if isinstance(generated, int) else None,
                "transferred_bytes": output.get("transferred_bytes"),
                "input_artifacts": payload.get("input_artifacts", []),
                "output_artifacts": payload.get("artifacts", []),
            })
        elapsed = [item["elapsed_ms"] for item in operations if isinstance(item["elapsed_ms"], int)]
        return {
            "schema": "atom.factory-remote-usage/v1",
            "measurement_note": "Values appear only when the Atom Server or remote renderer reports them. Atom records only measurements reported by the remote provider.",
            "remote_operations": len(operations),
            "completed_operations": sum(item["status"] == "done" for item in operations),
            "failed_operations": sum(item["status"] == "failed" for item in operations),
            "elapsed_ms": sum(elapsed) if elapsed else None,
            "transferred_bytes": None,
            "operations": operations,
        }

    def _write_trace(self, run: Run) -> None:
        """Write an OTLP/JSON trace with one run span and one span per Stage."""
        root = self.store.run_dir(run.id)
        root.mkdir(parents=True, exist_ok=True)
        trace_id = hashlib.sha256(run.id.encode("utf-8")).hexdigest()[:32]
        run_span_id = hashlib.sha256(f"{run.id}:root".encode("utf-8")).hexdigest()[:16]
        stage_spans: list[dict[str, Any]] = []
        starts: list[int] = []
        ends: list[int] = []
        for index, stage_id in enumerate(self.line.stages, 1):
            stage_root = self.stage_dir(run.id, stage_id)
            candidates = [stage_root / "evidence" / "stage.json", *sorted((stage_root / "attempts").glob("attempt-*/evidence/stage.json"))]
            for stage_record in candidates:
                if not stage_record.is_file():
                    continue
                payload = json.loads(stage_record.read_text(encoding="utf-8"))
                definition = self.definitions.stage(stage_id, self.line.factory)
                started = int(payload.get("start_time_unix_nano", time.time_ns()))
                ended = int(payload.get("end_time_unix_nano", started))
                attempt_record = payload.get("attempt_record")
                legacy_executor_timing = False
                if not isinstance(attempt_record, dict) and payload.get("status") == "failed":
                    # Older Runs kept only the failure string at Stage level.
                    # Recover the named command and diagnostics, while labeling
                    # its interval as the enclosing Stage window, not a measured
                    # command duration.
                    error_text = str(payload.get("error", ""))
                    match = re.search(r"Atom Skill '([^']+)' failed", error_text)
                    if match:
                        draft_path = self.store.runtime_dir(run.id) / "workspace" / "project" / "draft.json"
                        generations: list[dict[str, Any]] = []
                        if draft_path.is_file():
                            try:
                                draft = json.loads(draft_path.read_text(encoding="utf-8"))
                            except (OSError, json.JSONDecodeError):
                                draft = {}
                            for generation in draft.get("generation_attempts", []) if isinstance(draft, dict) else []:
                                if not isinstance(generation, dict):
                                    continue
                                usage = generation.get("usage", {})
                                usage = usage if isinstance(usage, dict) else {}
                                generations.append({
                                    "attempt": generation.get("attempt"),
                                    "elapsed_ms": generation.get("elapsed_ms"),
                                    "validation_error": generation.get("validation_error"),
                                    "prompt_tokens": usage.get("prompt_tokens"),
                                    "completion_tokens": usage.get("completion_tokens"),
                                    "total_tokens": usage.get("total_tokens"),
                                    "performance": usage.get("performance"),
                                })
                        attempt_record = {"payload": {
                            "skill_attempts": [{
                                "atom_skill": match.group(1),
                                "factory_skills": definition.get("skills", []),
                                "status": "failed",
                                "evidence": {"stderr": error_text, "start_time_unix_nano": str(started), "end_time_unix_nano": str(ended)},
                            }],
                            "generation_attempts": generations,
                            "diagnostics_path": str(draft_path.relative_to(root)) if draft_path.is_file() else "",
                        }}
                        legacy_executor_timing = True
                starts.append(started)
                ends.append(ended)
                span_id = hashlib.sha256(
                    f"{run.id}:{stage_id}:{payload.get('attempt', 1)}".encode("utf-8")
                ).hexdigest()[:16]
                attrs: list[dict[str, Any]] = [
                    self._kv("atom.run.id", run.id),
                    self._kv("atom.factory.id", run.factory),
                    self._kv("atom.factory.line", self.line.id),
                    self._kv("atom.factory.stage", stage_id),
                    self._kv("atom.factory.stage.order", index),
                    self._kv("atom.factory.stage.name", self.definitions.stage(stage_id, self.line.factory).get("display_name", stage_id)),
                    self._kv("atom.factory.stage.version", payload.get("stage_version", "unknown")),
                    self._kv("atom.factory.line.version", payload.get("line_version", self.line.version)),
                    self._kv("gen_ai.operation.name", "factory.stage.execute"),
                    self._kv("atom.factory.stage.objective", payload.get("objective", definition.get("objective", ""))),
                    self._kv("atom.factory.stage.purpose", payload.get("purpose", definition.get("purpose", ""))),
                    self._kv("atom.factory.stage.execution_mode", payload.get("execution_mode", "")),
                    self._kv("atom.factory.stage.skills", json.dumps(payload.get("skills", definition.get("skills", [])), ensure_ascii=False)),
                    self._kv("atom.factory.stage.acceptance", json.dumps(payload.get("acceptance", definition.get("acceptance", [])), ensure_ascii=False)),
                    self._kv("atom.factory.stage.input_types", json.dumps(payload.get("inputs", definition.get("inputs", [])), ensure_ascii=False)),
                    self._kv("atom.factory.stage.output_types", json.dumps(payload.get("expected_outputs", definition.get("outputs", [])), ensure_ascii=False)),
                    self._kv("atom.stage.attempt", int(payload.get("attempt", 1))),
                    self._kv("atom.stage.status", payload.get("status", "unknown")),
                    self._kv("atom.stage.error", payload.get("error", "")),
                    self._kv("atom.input.artifacts", json.dumps(payload.get("input_artifacts", []), ensure_ascii=False)),
                    self._kv("atom.output.artifacts", json.dumps(payload.get("output_artifacts", []), ensure_ascii=False)),
                ]
                evaluation_path = stage_record.parent / "evaluation.json"
                if evaluation_path.is_file():
                    try:
                        evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        evaluation = {}
                    if isinstance(evaluation, dict) and not evaluation.get("criteria") and definition.get("acceptance"):
                        evaluation_seed = {
                            **payload,
                            "acceptance": payload.get("acceptance", definition.get("acceptance", [])),
                            "stage": payload.get("stage", stage_id),
                            "stage_version": payload.get("stage_version", definition.get("version", "unknown")),
                        }
                        evaluation = self._evaluate_acceptance(evaluation_seed, attempt_record or {}, failed=payload.get("status") == "failed")
                        self._write_json(evaluation_path, evaluation)
                else:
                    evaluation_seed = {
                        **payload,
                        "acceptance": payload.get("acceptance", definition.get("acceptance", [])),
                        "stage": payload.get("stage", stage_id),
                        "stage_version": payload.get("stage_version", definition.get("version", "unknown")),
                    }
                    evaluation = self._evaluate_acceptance(evaluation_seed, attempt_record or {}, failed=payload.get("status") == "failed")
                    self._write_json(evaluation_path, evaluation)
                if isinstance(evaluation, dict):
                    attrs.extend([
                        self._kv("atom.stage.evaluation.result", evaluation.get("result", "incomplete")),
                        self._kv("atom.stage.evaluation.criteria", json.dumps(evaluation.get("criteria", []), ensure_ascii=False)),
                        self._kv("atom.stage.evaluation.feedback", json.dumps(evaluation.get("feedback", []), ensure_ascii=False)),
                    ])
                if isinstance(attempt_record, dict):
                    record_payload = attempt_record.get("payload")
                    if isinstance(record_payload, dict):
                        for command in record_payload.get("commands", []):
                            if isinstance(command, dict):
                                stdout = command.get("stdout")
                                stderr = command.get("stderr")
                                if isinstance(stdout, str) and stdout:
                                    attrs.append(self._kv("atom.skill.output.preview", stdout[:4096]))
                                if isinstance(stderr, str) and stderr:
                                    attrs.append(self._kv("atom.skill.error.preview", stderr[:4096]))
                        grouped_skills: dict[str, dict[str, Any]] = {}
                        for skill in record_payload.get("skill_attempts", []):
                            if not isinstance(skill, dict):
                                continue
                            skill_id = str(skill.get("atom_skill", "unknown"))
                            group = grouped_skills.setdefault(skill_id, {"atom_skill": skill_id, "factory_skills": [], "evidence": skill.get("evidence", {}), "status": skill.get("status", "unknown")})
                            mapped = skill.get("factory_skills")
                            if not isinstance(mapped, list) and isinstance(skill.get("evidence"), dict):
                                mapped = skill["evidence"].get("factory_skills")
                            mapped = mapped if isinstance(mapped, list) else [skill.get("factory_skill", "unknown")]
                            group["factory_skills"].extend(item for item in mapped if item not in group["factory_skills"])
                        for skill_id, skill in grouped_skills.items():
                            evidence = skill.get("evidence", {})
                            evidence = evidence if isinstance(evidence, dict) else {}
                            skill_started = int(evidence.get("start_time_unix_nano", started) or started)
                            skill_ended = int(evidence.get("end_time_unix_nano", ended) or ended)
                            skill_span_id = hashlib.sha256(
                                f"{run.id}:{stage_id}:{payload.get('attempt', 1)}:{skill_id}".encode("utf-8")
                            ).hexdigest()[:16]
                            skill_attrs = [
                                self._kv("atom.run.id", run.id),
                                self._kv("atom.factory.id", run.factory),
                                self._kv("atom.factory.line", self.line.id),
                                self._kv("atom.factory.stage", stage_id),
                                self._kv("atom.factory.stage.order", index),
                                self._kv("atom.factory.stage.name", self.definitions.stage(stage_id, self.line.factory).get("display_name", stage_id)),
                                self._kv("atom.skill.id", skill_id),
                                self._kv("atom.factory.skills", json.dumps(skill.get("factory_skills", []), ensure_ascii=False)),
                                self._kv("atom.factory.skill.descriptions", json.dumps(self._skill_descriptions(skill.get("factory_skills", [])), ensure_ascii=False)),
                                self._kv("atom.skill.command", skill_id),
                                self._kv("atom.skill.status", skill.get("status", "unknown")),
                                self._kv("atom.skill.input.artifact_types", json.dumps(payload.get("inputs", []), ensure_ascii=False)),
                                self._kv("atom.skill.output.artifact_types", json.dumps(payload.get("expected_outputs", []), ensure_ascii=False)),
                                self._kv("gen_ai.operation.name", "atom.skill.execute"),
                            ]
                            if legacy_executor_timing:
                                skill_attrs.append(self._kv("atom.skill.timing.source", "Enclosing Stage interval; this older Run did not record command start/end timestamps."))
                            elif evidence.get("start_time_unix_nano") and evidence.get("end_time_unix_nano"):
                                skill_attrs.append(self._kv("atom.skill.timing.source", "Atom command start/end timestamps"))
                            argv = evidence.get("argv")
                            if isinstance(argv, list):
                                skill_attrs.append(self._kv("atom.skill.command.argv", json.dumps(argv, ensure_ascii=False)))
                            if isinstance(evidence.get("returncode"), int):
                                skill_attrs.append(self._kv("atom.skill.command.exit_code", evidence["returncode"]))
                            stdout = evidence.get("stdout")
                            stderr = evidence.get("stderr")
                            if isinstance(stdout, str):
                                try:
                                    decoded = json.loads(stdout)
                                except json.JSONDecodeError:
                                    decoded = {}
                                if isinstance(decoded, dict):
                                    remote_execution = decoded.get("execution", {})
                                    remote_execution = remote_execution if isinstance(remote_execution, dict) else {}
                                    for key in ("provider", "server_version", "renderer_version", "browser_gpu", "browser_renderer", "gpu", "video_encoder", "gpu_encoding", "elapsed_ms", "transferred_bytes", "request_id"):
                                        value = decoded.get(key, remote_execution.get(key))
                                        if value is not None:
                                            skill_attrs.append(self._kv(f"atom.remote.{key}", value))
                            if isinstance(stdout, str) and stdout:
                                skill_attrs.append(self._kv("atom.skill.output.preview", stdout[:4096]))
                            if isinstance(stderr, str) and stderr:
                                skill_attrs.append(self._kv("atom.skill.error.preview", stderr[:4096]))
                            if record_payload.get("generation_attempts"):
                                skill_attrs.append(self._kv("atom.skill.generation_attempts", json.dumps(record_payload["generation_attempts"], ensure_ascii=False)))
                            if record_payload.get("diagnostics_path"):
                                skill_attrs.append(self._kv("atom.skill.diagnostics.path", record_payload["diagnostics_path"]))
                            starts.append(skill_started)
                            ends.append(skill_ended)
                            stage_spans.append({
                                "traceId": trace_id,
                                "spanId": skill_span_id,
                                "parentSpanId": span_id,
                                "name": f"{skill_id} execute",
                                "kind": "SPAN_KIND_INTERNAL",
                                "startTimeUnixNano": str(skill_started),
                                "endTimeUnixNano": str(max(skill_started, skill_ended)),
                                "attributes": skill_attrs,
                                "status": {"code": "STATUS_CODE_ERROR" if skill.get("status") == "failed" else "STATUS_CODE_OK"},
                            })
                stage_spans.append({
                    "traceId": trace_id,
                    "spanId": span_id,
                    "parentSpanId": run_span_id,
                    "name": f"{stage_id} attempt {payload.get('attempt', 1)}",
                    "kind": "SPAN_KIND_INTERNAL",
                    "startTimeUnixNano": str(started),
                    "endTimeUnixNano": str(max(started, ended)),
                    "attributes": attrs,
                    "status": {"code": "STATUS_CODE_ERROR" if payload.get("status") == "failed" else "STATUS_CODE_OK"},
                })
        now = str(time.time_ns())
        start_ns = min(starts) if starts else int(now)
        end_ns = max(ends) if ends else int(now)
        try:
            execution = json.loads((self.store.runtime_dir(run.id) / "evidence" / "execution.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            execution = {}
        execution = execution if isinstance(execution, dict) else {}
        channel = execution.get("channel", {})
        channel = channel if isinstance(channel, dict) else {}
        run_attributes = [
            self._kv("atom.run.id", run.id),
            self._kv("atom.factory.id", run.factory),
            self._kv("atom.factory.line", self.line.id),
            self._kv("atom.run.status", self.store.load(run.id).get("status", "running")),
            self._kv("atom.line.version", self.line.version),
        ]
        for key, attribute in (
            ("composition_profile", "atom.composition.profile.id"),
            ("format_profile", "atom.format.profile.id"),
            ("quality_profile", "atom.quality.profile.id"),
            ("target_duration_seconds", "atom.format.target_duration_seconds"),
        ):
            if execution.get(key) is not None:
                run_attributes.append(self._kv(attribute, execution[key]))
        for key, attribute in (("id", "atom.channel.id"), ("placement", "atom.channel.placement")):
            if channel.get(key) is not None:
                run_attributes.append(self._kv(attribute, channel[key]))
        run_span = {
            "traceId": trace_id,
            "spanId": run_span_id,
            "name": f"{run.factory}.{self.line.id}",
            "kind": "SPAN_KIND_INTERNAL",
            "startTimeUnixNano": str(start_ns),
            "endTimeUnixNano": str(max(start_ns, end_ns)),
            "attributes": run_attributes,
            "status": {"code": self._run_status_code(str(self.store.load(run.id).get("status", "running")))},
        }
        resource = [{"key": "service.name", "value": {"stringValue": "atom-media-factory"}}]
        resource_spans = {
            "resource": {"attributes": resource},
            "scopeSpans": [{
                "scope": {"name": "atom.factory.runtime", "version": self.line.version},
                "spans": [run_span, *stage_spans],
            }],
        }
        trace = {"resourceSpans": [resource_spans]}
        (root / "trace.json").write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        write_trace_html(root / "trace.html", trace)

    def _skill_descriptions(self, skill_ids: object) -> list[dict[str, str]]:
        """Read the concise Factory Skill responsibility for trace inspection."""
        if not isinstance(skill_ids, list):
            return []
        result: list[dict[str, str]] = []
        for skill_id in skill_ids:
            if not isinstance(skill_id, str):
                continue
            description = "Description is not documented in a local SKILL.md."
            for path in (self.definitions.root / "skills").glob(f"**/{skill_id}/SKILL.md"):
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except OSError:
                    continue
                paragraphs: list[str] = []
                in_body = False
                for line in lines:
                    if line.startswith("# "):
                        in_body = True
                        continue
                    if in_body and line.startswith("#"):
                        break
                    if in_body and line.strip():
                        paragraphs.append(line.strip())
                    elif paragraphs:
                        break
                if paragraphs:
                    description = " ".join(paragraphs)[:700]
                break
            result.append({"id": skill_id, "description": description})
        return result

    def refresh_trace(self, run: Run) -> None:
        self._write_trace(run)
        self.refresh_index(run)

    @staticmethod
    def _kv(key: str, value: Any) -> dict[str, Any]:
        if isinstance(value, bool):
            encoded = {"boolValue": value}
        elif isinstance(value, int):
            encoded = {"intValue": str(value)}
        elif isinstance(value, float):
            encoded = {"doubleValue": value}
        else:
            encoded = {"stringValue": str(value)}
        return {"key": key, "value": encoded}

    @staticmethod
    def _run_status_code(status: str) -> str:
        if status == "done":
            return "STATUS_CODE_OK"
        if status == "failed":
            return "STATUS_CODE_ERROR"
        return "STATUS_CODE_UNSET"
