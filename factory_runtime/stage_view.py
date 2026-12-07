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
        self.refresh_index(run)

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
            self.refresh_index(run)

    def stage_dir(self, run_id: str, stage_id: str) -> Path:
        index = self.line.stages.index(stage_id) + 1
        stage = self.definitions.stage(stage_id, self.line.factory)
        phase = str(stage.get("production_phase", f"{index:02d}-production"))
        phase_number, _, phase_slug = phase.partition("-")
        slug = str(stage.get("folder_name", stage_id.replace(".", "-")))
        return self.store.run_dir(run_id) / self.line.id / f"{phase_number}-{phase_slug}--{slug}--{stage_id.replace('.', '-')}"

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
        run_id = run.id
        root = self.store.run_dir(run_id) / self.line.id
        root.mkdir(parents=True, exist_ok=True)
        run_record = self.store.load(run_id)
        stage_rows: list[dict[str, Any]] = []
        for index, stage_id in enumerate(self.line.stages, 1):
            stage = self.definitions.stage(stage_id, self.line.factory)
            folder = self.stage_dir(run_id, stage_id)
            attempts = sorted((self.store.run_dir(run_id) / "attempts").glob(f"*-{stage_id}.json"))
            latest = json.loads(attempts[-1].read_text(encoding="utf-8")) if attempts else {}
            raw_attempt = latest.get("attempt", {}) if isinstance(latest, dict) else {}
            status = str(raw_attempt.get("status", "not started")) if isinstance(raw_attempt, dict) else "not started"
            if status == "done":
                status = "passed"
            elif status == "blocked":
                status = "revised"
            gate = stage.get("gate", {})
            gate = gate if isinstance(gate, dict) else {}
            gate_status = {
                "treatment-approval": "awaiting_treatment_approval",
                "storyboard-approval": "awaiting_storyboard_approval",
                "asset-approval": "awaiting_asset_approval",
                "scene-review-submission": "awaiting_scene_review",
                "sequence-review-submission": "awaiting_sequence_review",
                "release-approval": "awaiting_release_approval",
            }.get(str(gate.get("evidence")))
            if run_record.get("status") == gate_status:
                status = "awaiting approval"
            outputs = stage.get("outputs", [])
            phase = str(stage.get("production_phase", f"{index:02d}-production"))
            phase_id, _, phase_slug = phase.partition("-")
            stage_rows.append({
                "id": stage_id,
                "name": str(stage.get("display_name", stage_id)),
                "phase": phase,
                "phase_number": phase_id,
                "phase_name": phase_slug.replace("-", " ").title(),
                "purpose": str(stage.get("purpose", stage.get("objective", ""))),
                "owner": str(stage.get("owner", "Production")),
                "action": str(stage.get("producer_action", "Review the output and continue.")),
                "review_output": str(stage.get("review_output", "")),
                "status": status,
                "outputs": outputs if isinstance(outputs, list) else [],
                "folder": folder.relative_to(root).as_posix(),
                "gate": gate,
            })
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in stage_rows:
            groups.setdefault(row["phase"], []).append(row)
        current = next((row for row in stage_rows if row["status"] in {"running", "not started", "awaiting approval"}), None)
        gate_actions = {
            "awaiting_treatment_approval": "Review the Director treatment and run `atom factory approve-treatment <run-id>`.",
            "awaiting_storyboard_approval": "Review the storyboard and run `atom factory approve-storyboard <run-id>`.",
            "awaiting_asset_approval": "Review the image board and run `atom factory approve-assets <run-id>`.",
            "awaiting_scene_review": "Complete the scene review template in the scene preview folder.",
            "awaiting_sequence_review": "Complete the first cut review template in the sequence preview folder.",
            "awaiting_release_approval": "Review the delivery contents and run `atom factory approve-release <run-id>`.",
        }
        next_action = gate_actions.get(str(run_record.get("status")), current["action"] if current else "Open the delivery folder and review the final package.")
        next_action = next_action.replace("<run-id>", run_id)
        usage_path = self.store.run_dir(run_id) / "evidence" / "remote-usage.json"
        self._write_json(usage_path, self._remote_usage_summary(run_id))
        phase_lines = []
        for phase, rows in sorted(groups.items(), key=lambda item: int(item[0].split("-", 1)[0])):
            phase_id, _, phase_slug = phase.partition("-")
            phase_name = phase_slug.replace("-", " ").title()
            phase_lines.extend([f"## {phase_id}. {phase_name}", ""])
            for row in rows:
                outputs = ", ".join(f"`{item}`" for item in row["outputs"]) or "No file output"
                gate = row["gate"] if isinstance(row["gate"], dict) else {}
                gate_text = f". Approval: `{gate.get('evidence')}`" if gate else ""
                phase_lines.append(f"- **{row['name']}** · {row['status']} · [Open stage]({row['folder']}/) · Output: {outputs}{gate_text}")
            phase_lines.append("")
        board = [
            f"# {self.line.id} production board", "",
            f"Run: `{run_id}`  ", f"Status: **{run_record.get('status', 'unknown')}**  ",
            f"Line version: `{self.line.version}`", "",
            f"**Next action:** {next_action}", "",
            "Each folder contains `input/`, `output/`, and `evidence/`. Artifact files link to the Run's canonical copies.", "",
            *phase_lines,
            "## Execution record", "",
            "- Open [`trace.json`](trace.json) for the OTLP/JSON trace.",
            "- Open [`remote-usage.json`](../evidence/remote-usage.json) for server, renderer, GPU, and timing evidence.",
            "- Open `evidence/` and `attempts/` in the Run root for approvals and execution records.",
            "",
        ]
        (root / "production-board.md").write_text("\n".join(board), encoding="utf-8")
        folder_tree = [f"# {self.line.id}", "", "Open [production-board.md](production-board.md) for stage status, review links, and the next action.", "", "## Stage folders", ""]
        folder_tree.extend(
            f"- [{row['phase_number']}. {row['phase_name']} · {row['name']}]({row['folder']}/)"
            for row in sorted(stage_rows, key=lambda item: int(item["phase_number"]))
        )
        folder_tree.extend(["", "`trace.json` uses OTLP/JSON. `evidence/` and `attempts/` preserve decisions and previous work.", ""])
        (root / "README.md").write_text("\n".join(folder_tree), encoding="utf-8")
        run_readme = self.store.run_dir(run_id) / "README.md"
        run_readme.write_text(
            f"# Newsletter video Run\n\nStatus: **{run_record.get('status', 'unknown')}**  \n"
            f"Line: `{self.line.id}` v`{self.line.version}`  \nRun ID: `{run_id}`\n\n"
            f"**Next action:** {next_action}\n\n"
            f"- [Production board]({self.line.id}/production-board.md)\n"
            f"- [Delivery](delivery/)\n- [Execution trace]({self.line.id}/trace.json)\n"
            "- `artifacts/` contains canonical output files.\n- `evidence/` and `attempts/` retain reviews and execution history.\n",
            encoding="utf-8",
        )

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
        for path in sorted((self.store.run_dir(run_id) / "attempts").glob("*.json")):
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
                    self._kv("atom.production.phase", self.definitions.stage(stage_id, self.line.factory).get("production_phase", "")),
                    self._kv("atom.production.stage.name", self.definitions.stage(stage_id, self.line.factory).get("display_name", stage_id)),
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
                                self._kv("atom.production.phase", self.definitions.stage(stage_id, self.line.factory).get("production_phase", "")),
                                self._kv("atom.production.stage.name", self.definitions.stage(stage_id, self.line.factory).get("display_name", stage_id)),
                                self._kv("atom.skill.id", skill_id),
                                self._kv("atom.factory.skill", skill.get("factory_skill", "unknown")),
                                self._kv("atom.skill.status", skill.get("status", "unknown")),
                                self._kv("gen_ai.operation.name", "atom.skill.execute"),
                            ]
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
