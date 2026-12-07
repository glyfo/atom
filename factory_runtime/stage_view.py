"""Build a human-readable, stage-by-stage view of a Factory Line Run.

The canonical Artifact registry remains immutable under ``artifacts/``. This
view links each Stage's declared inputs and outputs into a Finder-friendly
folder tree so operators can follow how each Artifact changes through a Line.
"""

from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import shutil
import time
from typing import Any

from .artifacts import ArtifactRegistry
from .contracts import ArtifactInstance, Run
from .definitions import DefinitionRepository, LineDefinition
from .run_store import RunStore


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
            "objective": stage.get("objective", ""),
            "attempt": attempt_number,
            "inputs": list(inputs) if isinstance(inputs, list) else [],
            "outputs": stage.get("outputs", []),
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
        self._write_line_guide(run.id)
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
        self._write_json(target / "evidence" / "stage.json", {
            "stage": stage_id,
            "attempt": attempt_number,
            "status": "passed",
            "inputs": [item.name for item in (target / "input").iterdir()] if (target / "input").exists() else [],
            "outputs": [item.type for item in instances],
            "input_artifacts": previous.get("input_artifacts", []),
            "output_artifacts": [self._artifact_ref(run.id, item) for item in instances],
            "start_time_unix_nano": previous.get("start_time_unix_nano", str(time.time_ns())),
            "end_time_unix_nano": str(time.time_ns()),
            "attempt_record": attempt_record,
        })
        self._write_trace(run)
        self._write_line_guide(run.id)

    def fail(self, run: Run, stage_id: str, attempt_number: int, message: str) -> None:
        target = self.stage_dir(run.id, stage_id)
        if attempt_number > 1:
            target = target / "attempts" / f"attempt-{attempt_number:03d}"
        evidence = target / "evidence" / "stage.json"
        if evidence.is_file():
            payload = json.loads(evidence.read_text(encoding="utf-8"))
            payload.update({"status": "failed", "error": message, "end_time_unix_nano": str(time.time_ns())})
            self._write_json(evidence, payload)
            self._write_trace(run)

    def stage_dir(self, run_id: str, stage_id: str) -> Path:
        index = self.line.stages.index(stage_id) + 1
        return self.store.run_dir(run_id) / self.line.id / f"{index:02d}-{stage_id}"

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

    def _write_line_guide(self, run_id: str) -> None:
        root = self.store.run_dir(run_id) / self.line.id
        root.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# {self.line.id}",
            "",
            "Follow the production in order. Each Stage shows the Artifacts it consumed, produced, and its execution evidence.",
            "",
            "```text",
            f"{self.line.id}/",
        ]
        for index, stage_id in enumerate(self.line.stages, 1):
            lines.extend([
                f"  {index:02d}-{stage_id}/",
                "    input/       Artifacts consumed by this Stage",
                "    output/      Artifacts produced by this Stage",
                "    evidence/    Stage status, attempt, and validation details",
            ])
        lines.extend(["```", "", "`trace.json` is an OTLP/JSON OpenTelemetry trace. Files inside Stage folders point to canonical Artifact records in the Run, so large media files are not duplicated. Each `artifact.json` records its checksum and producing Stage.", ""])
        (root / "README.md").write_text("\n".join(lines), encoding="utf-8")

    def _artifact_ref(self, run_id: str, instance: ArtifactInstance) -> dict[str, str]:
        path = (self.store.run_dir(run_id) / instance.location).resolve()
        return {
            "type": instance.type,
            "uri": path.as_uri(),
            "path": str(path),
            "sha256": instance.sha256,
            "status": str(instance.validation.get("status", "unknown")),
        }

    def _write_trace(self, run: Run) -> None:
        """Write an OTLP/JSON trace with one run span and one span per Stage."""
        root = self.store.run_dir(run.id) / self.line.id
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
                started = int(payload.get("start_time_unix_nano", time.time_ns()))
                ended = int(payload.get("end_time_unix_nano", started))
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
                    self._kv("gen_ai.operation.name", "factory.stage.execute"),
                    self._kv("atom.stage.attempt", int(payload.get("attempt", 1))),
                    self._kv("atom.stage.status", payload.get("status", "unknown")),
                    self._kv("atom.input.artifacts", json.dumps(payload.get("input_artifacts", []), ensure_ascii=False)),
                    self._kv("atom.output.artifacts", json.dumps(payload.get("output_artifacts", []), ensure_ascii=False)),
                ]
                attempt_record = payload.get("attempt_record")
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
                        for skill in record_payload.get("skill_attempts", []):
                            if not isinstance(skill, dict):
                                continue
                            evidence = skill.get("evidence", {})
                            evidence = evidence if isinstance(evidence, dict) else {}
                            skill_started = int(evidence.get("start_time_unix_nano", started) or started)
                            skill_ended = int(evidence.get("end_time_unix_nano", ended) or ended)
                            skill_id = str(skill.get("atom_skill", "unknown"))
                            skill_span_id = hashlib.sha256(
                                f"{run.id}:{stage_id}:{payload.get('attempt', 1)}:{skill_id}".encode("utf-8")
                            ).hexdigest()[:16]
                            skill_attrs = [
                                self._kv("atom.run.id", run.id),
                                self._kv("atom.factory.id", run.factory),
                                self._kv("atom.factory.line", self.line.id),
                                self._kv("atom.factory.stage", stage_id),
                                self._kv("atom.skill.id", skill_id),
                                self._kv("atom.factory.skill", skill.get("factory_skill", "unknown")),
                                self._kv("atom.skill.status", skill.get("status", "unknown")),
                                self._kv("gen_ai.operation.name", "atom.skill.execute"),
                            ]
                            stdout = evidence.get("stdout")
                            stderr = evidence.get("stderr")
                            if isinstance(stdout, str) and stdout:
                                skill_attrs.append(self._kv("atom.skill.output.preview", stdout[:4096]))
                            if isinstance(stderr, str) and stderr:
                                skill_attrs.append(self._kv("atom.skill.error.preview", stderr[:4096]))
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
        run_span = {
            "traceId": trace_id,
            "spanId": run_span_id,
            "name": f"{run.factory}.{self.line.id}",
            "kind": "SPAN_KIND_INTERNAL",
            "startTimeUnixNano": str(start_ns),
            "endTimeUnixNano": str(max(start_ns, end_ns)),
            "attributes": [
                self._kv("atom.run.id", run.id),
                self._kv("atom.factory.id", run.factory),
                self._kv("atom.factory.line", self.line.id),
                self._kv("atom.run.status", self.store.load(run.id).get("status", "running")),
                self._kv("atom.line.version", self.line.version),
            ],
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
        (root / "trace.json").write_text(json.dumps({"resourceSpans": [resource_spans]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def refresh_trace(self, run: Run) -> None:
        self._write_trace(run)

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
