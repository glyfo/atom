"""Runs a Line: it plans from the Artifacts, executes each Stage through the ports, records everything and decides.

Only this module decides whether a Run or a Stage execution continues, retries, waits, completes or fails (OPS-005).
Executors return results and never decide. The state of a Run is derived from its records, so a Run resumes after a restart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Mapping
import uuid

from . import scheduler
from .acceptance import input_problems
from .artifacts import contract_problems
from .definitions import Snapshot, StageDefinition
from .gates import filled_from_decision, gate_subject
from .ports import AgentExecutor, ArtifactRef, ArtifactStore, Clock, CriterionVerdict, GateDecision, HumanGate, SkillExecutor, SkillRequest, SkillResult
from .records import AttemptRecord, RecordStore, RunRecord
from .safety import validate_identifier

TERMINAL = ("done", "failed")


class DefinitionChangedError(RuntimeError):
    """The definitions differ from the ones the Run started with. A definition never changes during a Run (OPS-006)."""


class RunStateError(RuntimeError):
    """The requested action does not fit the state of the Run."""


@dataclass(frozen=True)
class RecoveryPolicy:
    """How many consecutive attempts a Stage may use before it fails, by default and for chosen Stages.

    Only an attempt that can end differently is tried again: a rejected result, an executor error or an unexpected failure.
    A refused input, a missing executor, an executor that does not cover the case and a person's rejection are not retried.
    """

    max_attempts: int = 1
    per_stage: Mapping[str, int] = field(default_factory=dict)

    def limit(self, stage_id: str) -> int:
        return self.per_stage.get(stage_id, self.max_attempts)


@dataclass(frozen=True)
class Executors:
    logic: SkillExecutor | None = None
    agent: AgentExecutor | None = None
    human: HumanGate | None = None


@dataclass
class _Outcome:
    entries: list[dict[str, object]] = field(default_factory=list)
    result: SkillResult | None = None
    decision: GateDecision | None = None
    waiting: bool = False
    failure: str | None = None
    retryable: bool = True
    cost: dict[str, object] | None = None
    tokens: dict[str, int] | None = None
    cost_unknown: bool = False

    def add(self, result: SkillResult) -> None:
        """Add what one Skill reported. A cost is only recorded when every Skill that ran reported one, in one currency."""
        if result.cost is None:
            self.cost_unknown = True
        elif self.cost is None:
            self.cost = dict(result.cost)
        elif self.cost["currency"] == result.cost["currency"]:
            self.cost = {"amount": float(self.cost["amount"]) + float(result.cost["amount"]), "currency": self.cost["currency"]}  # type: ignore[arg-type]
        else:
            self.cost_unknown = True
        if result.tokens is not None:
            self.tokens = {name: (self.tokens or {}).get(name, 0) + result.tokens[name] for name in ("input", "output")}


def iso(unix_nano: int) -> str:
    return datetime.fromtimestamp(unix_nano / 1e9, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Coordinator:
    def __init__(
        self, snapshot: Snapshot, records: RecordStore, artifacts: ArtifactStore, executors: Executors, clock: Clock,
        workspace_root: Path, policy: RecoveryPolicy = RecoveryPolicy(), keep_workspaces: bool = True,
    ) -> None:
        if policy.max_attempts < 1 or any(limit < 1 for limit in policy.per_stage.values()):
            raise ValueError("every attempt limit must be at least 1")
        unknown = set(policy.per_stage) - set(snapshot.stages)
        if unknown:
            raise ValueError(f"The recovery policy names Stages that the Line does not have: {sorted(unknown)}")
        self.snapshot, self.records, self.artifacts, self.executors = snapshot, records, artifacts, executors
        self.clock, self.workspace_root, self.policy = clock, workspace_root, policy
        self.keep_workspaces = keep_workspaces

    # -- starting and resuming -------------------------------------------------

    def start(self, inputs: Mapping[str, Path | ArtifactRef], run_id: str | None = None) -> str:
        """Create a Run and record it as requested. Nothing executes yet.

        An input that is a path is stored as an instance of imported origin. An input that is a reference to an instance that
        another Run made is used as it is, with its origin, after it has been checked like any input of a Stage.
        """
        line = self.snapshot.line
        if set(inputs) != set(line.inputs):
            raise RunStateError(f"The Line needs exactly these inputs: {sorted(line.inputs)}")
        run_id = validate_identifier(run_id or f"run-{uuid.uuid4()}", "Run id")
        try:
            self.records.latest_run(run_id)
        except FileNotFoundError:
            pass
        else:
            raise RunStateError(f"Run '{run_id}' already exists")
        refs = []
        for artifact_type in line.inputs:
            definition = self.snapshot.artifacts[artifact_type]
            given = inputs[artifact_type]
            if isinstance(given, ArtifactRef):
                problems = input_problems(given, definition, self.artifacts)
                if problems:
                    raise RunStateError(f"Input '{artifact_type}' cannot be used: " + "; ".join(problems))
                refs.append(given)
                continue
            problems = contract_problems(definition, given)
            if problems:
                raise RunStateError(f"Input '{artifact_type}' does not meet its contract: " + "; ".join(problems))
            refs.append(self.artifacts.put(run_id, artifact_type, definition.version, given, {"kind": "imported", "source": str(given)}, "passed"))
        self.records.append_run({
            "id": run_id, "factory": self.snapshot.factory_id, "factory_version": self.snapshot.factory_version, "line": line.id,
            "line_version": line.version, "status": "requested", "inputs": [ref.artifact_id for ref in refs],
            "started_at": iso(self.clock.now_unix_nano()), "definition_digest": self.snapshot.digest,
        })
        return run_id

    def advance(self, run_id: str) -> RunRecord:
        """Execute ready Stages until the Run is done, has failed or waits for a person. Safe to call again after a restart."""
        run = self.records.latest_run(run_id)
        if run["status"] in TERMINAL:
            return run
        if run.get("definition_digest") != self.snapshot.digest:
            raise DefinitionChangedError(f"The definitions changed since Run '{run_id}' started")
        if run["status"] == "requested":
            run = self._revision(run, status="running")
        budget = len(self.snapshot.line.stages) * (max([self.policy.max_attempts, *self.policy.per_stage.values()]) + 2)
        while True:
            budget -= 1
            if budget < 0:
                raise RunStateError(f"Run '{run_id}' did not make progress")
            done = self._done_stages(run_id)
            if len(done) == len(self.snapshot.line.stages):
                return self._revision(run, status="done", ended_at=iso(self.clock.now_unix_nano()))
            candidates = scheduler.ready(self.snapshot, done)
            if not candidates:
                raise RunStateError(f"No Stage of Run '{run_id}' can run")
            outcome = self._execute(run, candidates[0])
            if outcome == "waiting":
                return run if run.get("wait_reason") == candidates[0] else self._revision(run, status="running", wait_reason=candidates[0])
            if "wait_reason" in run:
                run = self._revision(run, drop=("wait_reason",))
            if outcome == "failed":
                return self._revision(run, status="failed", ended_at=iso(self.clock.now_unix_nano()))

    def gate_input(self, run_id: str, stage_id: str) -> ArtifactRef:
        """What a person is asked to decide on at a human Stage of a running Run: the reference that a decision is recorded against."""
        return gate_subject(self.gate_inputs(run_id, stage_id))

    def gate_inputs(self, run_id: str, stage_id: str) -> list[ArtifactRef]:
        """The instances that a person reads to decide at a human Stage of a running Run."""
        stage = self.snapshot.stages[stage_id]
        if stage.executor != "human":
            raise RunStateError(f"Stage '{stage_id}' is not a decision of a person")
        run = self.records.latest_run(run_id)
        done = self._done_stages(run_id)
        refs = [self._current_input(run_id, run, artifact, done) for artifact in stage.inputs]
        if any(ref is None for ref in refs):
            raise RunStateError(f"Stage '{stage_id}' has nothing to decide on yet")
        return refs  # type: ignore[return-value]

    def rerun_stage(self, run_id: str, stage_id: str, reason: str) -> None:
        """Ask for a Stage to run again. It adds a pending revision, and the Stages that depend on it run again only if their input changes."""
        run = self.records.latest_run(run_id)
        if run["status"] != "running":
            raise RunStateError(f"Run '{run_id}' is '{run['status']}', and only a running Run can rerun a Stage")
        if run.get("definition_digest") != self.snapshot.digest:
            raise DefinitionChangedError(f"The definitions changed since Run '{run_id}' started")
        if stage_id not in self.snapshot.stages or not reason.strip():
            raise RunStateError("A rerun needs a Stage of the Line and a reason")
        attempts = len(self.records.attempts(run_id, stage_id))
        self.records.append_stage_execution({"run": run_id, "stage": stage_id, "stage_version": self.snapshot.stages[stage_id].version, "status": "pending", "attempts": attempts})

    # -- state derived from the records ---------------------------------------

    def _revision(self, run: RunRecord, drop: tuple[str, ...] = (), **changes: object) -> RunRecord:
        updated: dict[str, object] = {key: value for key, value in run.items() if key not in drop}
        updated.update(changes)
        self.records.append_run(updated)  # type: ignore[arg-type]
        return updated  # type: ignore[return-value]

    def _accepted(self, run_id: str, stage_id: str) -> AttemptRecord | None:
        accepted = [record for record in self.records.attempts(run_id, stage_id) if record["outcome"] == "accepted"]
        return accepted[-1] if accepted else None

    def _current_input(self, run_id: str, run: RunRecord, artifact: str, done: set[str]) -> ArtifactRef | None:
        if artifact in self.snapshot.line.inputs:
            refs = [self.artifacts.get(run_id, item) for item in run["inputs"]]
            return next((ref for ref in refs if ref.type == artifact), None)
        provider = scheduler.provider_of(self.snapshot, artifact)
        accepted = self._accepted(run_id, provider) if provider in done and provider else None
        for item in accepted["outputs"] if accepted else []:
            ref = self.artifacts.get(run_id, item)
            if ref.type == artifact:
                return ref
        return None

    def _done_stages(self, run_id: str) -> set[str]:
        run = self.records.latest_run(run_id)
        done: set[str] = set()
        for _ in self.snapshot.line.stages:
            for stage_id in self.snapshot.line.stages:
                if stage_id in done:
                    continue
                execution = self.records.latest_stage_execution(run_id, stage_id)
                accepted = self._accepted(run_id, stage_id)
                if execution is None or execution["status"] != "done" or accepted is None:
                    continue
                refs = [self._current_input(run_id, run, artifact, done) for artifact in self.snapshot.stages[stage_id].inputs]
                if all(ref is not None for ref in refs) and [ref.artifact_id for ref in refs if ref] == accepted["inputs"]:
                    done.add(stage_id)
        return done

    # -- executing one Stage --------------------------------------------------

    def _stage_record(self, run_id: str, stage: StageDefinition, status: str, attempts: int, **times: str) -> None:
        self.records.append_stage_execution({"run": run_id, "stage": stage.id, "stage_version": stage.version, "status": status, "attempts": attempts, **times})  # type: ignore[typeddict-item]

    def _execute(self, run: RunRecord, stage_id: str) -> str:
        """Run one attempt of a Stage and return 'continue', 'waiting' or 'failed'."""
        run_id, stage = run["id"], self.snapshot.stages[stage_id]
        done = self._done_stages(run_id)
        refs = [self._current_input(run_id, run, artifact, done) for artifact in stage.inputs]
        attempts = self.records.attempts(run_id, stage_id)
        number = len(attempts) + 1
        started = iso(self.clock.now_unix_nano())
        latest = self.records.latest_stage_execution(run_id, stage_id)
        if latest is None or latest["status"] != "running":
            self._stage_record(run_id, stage, "running", len(attempts), started_at=started)
        outcome = self._attempt(run_id, stage, [ref for ref in refs if ref], number, len(refs) != sum(ref is not None for ref in refs))
        if outcome.waiting:
            return "waiting"
        record = self._conclude(run_id, stage, number, started, refs, outcome)
        if record["outcome"] == "accepted" and not self.keep_workspaces:
            shutil.rmtree(self.workspace_root / run_id / stage.id / f"{number:03d}", ignore_errors=True)
        streak = 0
        for item in reversed(self.records.attempts(run_id, stage_id)):
            if item["outcome"] == "accepted":
                break
            streak += 1
        ended = iso(self.clock.now_unix_nano())
        if record["outcome"] == "accepted":
            self._stage_record(run_id, stage, "done", number, started_at=started, ended_at=ended)
            return "continue"
        if not outcome.retryable or streak >= self.policy.limit(stage_id):
            self._stage_record(run_id, stage, "failed", number, started_at=started, ended_at=ended)
            return "failed"
        self._stage_record(run_id, stage, "running", number, started_at=started)
        return "continue"

    def _attempt(self, run_id: str, stage: StageDefinition, refs: list[ArtifactRef], number: int, missing_input: bool) -> _Outcome:
        outcome = _Outcome()
        if missing_input:
            outcome.entries.append({"executor": "logic", "result": "refused", "reason": "an input of the Stage is not available"})
            outcome.failure, outcome.retryable = "missing input", False
            return outcome
        definitions = {ref.type: self.snapshot.artifacts[ref.type] for ref in refs}
        problems = [f"{ref.type}: {problem}" for ref in refs for problem in input_problems(ref, definitions[ref.type], self.artifacts)]
        if problems:
            outcome.entries.append({"executor": "logic", "result": "refused", "reason": "; ".join(problems)})
            outcome.failure, outcome.retryable = "input refused", False
            return outcome
        workspace = self.workspace_root / run_id / stage.id / f"{number:03d}"
        workspace.mkdir(parents=True, exist_ok=True)
        try:
            if stage.executor == "human":
                self._human(run_id, stage, refs, outcome)
            elif stage.executor == "agent":
                self._agent(run_id, stage, refs, number, workspace, outcome)
            else:
                self._logic(run_id, stage, refs, number, workspace, outcome)
        except Exception as error:  # noqa: BLE001 - an executor must never leave the attempt open
            outcome.entries.append({"executor": stage.executor if stage.executor != "human" else "logic", "result": "failed", "reason": f"unexpected {type(error).__name__}: {error}"})
            outcome.failure = "unexpected error"
            outcome.result = None
        return outcome

    def _request(self, run_id: str, stage: StageDefinition, refs: list[ArtifactRef], number: int, workspace: Path, skill: str, produced: Mapping[str, Path] | None = None) -> SkillRequest:
        return SkillRequest(run_id, stage.id, number, skill, tuple(refs), workspace, stage.outputs, dict(stage.acceptance), dict(produced or {}), contracts=self._contracts(stage), resources=self._resources(stage))

    def _contracts(self, stage: StageDefinition) -> dict[str, dict[str, object]]:
        found: dict[str, dict[str, object]] = {}
        for name in stage.outputs:
            artifact = self.snapshot.artifacts[name]
            contract: dict[str, object] = {"format": artifact.format, "required_fields": list(artifact.required_fields)}
            if artifact.schema is not None:
                contract["schema"] = artifact.schema
            found[name] = contract
        return found

    def _resources(self, stage: StageDefinition) -> dict[str, Path]:
        """Where each example and reference file of the Stage's Skills is, by '<skill id>/<path in the Skill>'."""
        skills = (self.snapshot.skills[name] for name in stage.skills)
        return {f"{skill.id}/{path}": skill.directory / path for skill in skills for path, _ in skill.resources}

    def _logic(self, run_id: str, stage: StageDefinition, refs: list[ArtifactRef], number: int, workspace: Path, outcome: _Outcome) -> None:
        executor = self.executors.logic
        if executor is None or not stage.skills:
            outcome.entries.append({"executor": "logic", "result": "not_covered", "reason": "no logic executor or no Skill for this Stage"})
            outcome.failure, outcome.retryable = "not covered", False
            return
        outputs: dict[str, Path] = {}
        verdicts: list[CriterionVerdict] = []
        for skill in stage.skills:
            result = executor.execute(self._request(run_id, stage, refs, number, workspace, skill, outputs))
            if result.not_covered is not None:
                outcome.entries.append({"executor": "logic", "result": "not_covered", "reason": result.not_covered, "skills": [skill]})
                outcome.failure, outcome.retryable = "not covered", False
                return
            outputs.update(result.outputs)
            verdicts.extend(result.verdicts)
            outcome.add(result)
        outcome.entries.append({"executor": "logic", "result": "produced", "skills": list(stage.skills)})
        outcome.result = SkillResult(outputs, verdicts)

    def _agent(self, run_id: str, stage: StageDefinition, refs: list[ArtifactRef], number: int, workspace: Path, outcome: _Outcome) -> None:
        executor = self.executors.agent
        if executor is None:
            outcome.entries.append({"executor": "agent", "result": "not_covered", "reason": "no agent executor is configured"})
            outcome.failure, outcome.retryable = "no agent", False
            return
        instructions = "\n\n".join(self.snapshot.skills[name].instructions for name in stage.skills)
        result = executor.execute(self._request(run_id, stage, refs, number, workspace, stage.skills[0] if stage.skills else ""), instructions, stage.skills)
        if result.not_covered is not None:
            outcome.entries.append({"executor": "agent", "result": "not_covered", "reason": result.not_covered, "skills": list(stage.skills)})
            outcome.failure, outcome.retryable = "not covered", False
            return
        outcome.entries.append({"executor": "agent", "result": "produced", "skills": list(stage.skills)})
        outcome.add(result)
        outcome.result = result

    def _human(self, run_id: str, stage: StageDefinition, refs: list[ArtifactRef], outcome: _Outcome) -> None:
        gate = self.executors.human
        subject = gate_subject(refs)
        decision = gate.decision(run_id, stage.id, subject) if gate is not None else None
        if decision is not None and decision.artifact_sha256 is not None and decision.artifact_sha256 != subject.sha256:
            decision = None
        if decision is None:
            outcome.waiting = True
            return
        outcome.decision = decision
        verdict = "approve" if decision.approved else "reject"
        entry: dict[str, object] = {"executor": "human", "result": verdict, "role": decision.role}
        if decision.reason:
            entry["reason"] = decision.reason
        outcome.entries.append(entry)
        if not decision.approved:
            outcome.failure, outcome.retryable = "rejected by a person", False

    @staticmethod
    def _default_source(stage: StageDefinition) -> str:
        """A verdict an executor returns is deterministic when logic produced it and semantic when an agent did."""
        return {"logic": "deterministic", "agent": "semantic"}.get(stage.executor, "")

    def _outputs_of(self, stage: StageDefinition, refs: list[ArtifactRef], outcome: _Outcome) -> dict[str, Path]:
        if outcome.decision is not None and outcome.decision.approved:
            carried = {stage.outputs[0]: self.artifacts.resolve(refs[0])} if len(refs) == 1 and len(stage.outputs) == 1 else {}
            if outcome.decision.outputs:
                return dict(outcome.decision.outputs)
            return carried
        return dict(outcome.result.outputs) if outcome.result else {}

    def _fill_from_decision(self, run_id: str, stage: StageDefinition, number: int, outputs: dict[str, Path], outcome: _Outcome) -> bool:
        """When the approved input is carried forward, write into it the fields that the output takes from the decision."""
        decision = outcome.decision
        if decision is None or decision.outputs or len(outputs) != 1:
            return False
        name = stage.outputs[0]
        fields = self.snapshot.artifacts[name].from_decision
        text = filled_from_decision(outputs[name], fields, decision.approved, decision.role, decision.reason, decision.decided_at) if fields else None
        if text is None:
            return False
        target = self.workspace_root / run_id / stage.id / f"{number:03d}" / f"{name}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        outputs[name] = target
        return True

    def _conclude(self, run_id: str, stage: StageDefinition, number: int, started: str, refs: list[ArtifactRef], outcome: _Outcome) -> AttemptRecord:
        problems: list[str] = []
        outputs = self._outputs_of(stage, refs, outcome) if outcome.failure is None else {}
        filled = self._fill_from_decision(run_id, stage, number, outputs, outcome)
        verdicts = {item.criterion_id: item for item in (outcome.result.verdicts if outcome.result else ())}
        criteria: list[dict[str, object]] = []
        if outcome.failure is None:
            for artifact in stage.outputs:
                path = outputs.get(artifact)
                found = [f"{artifact}: the output was not produced"] if path is None else [f"{artifact}: {item}" for item in contract_problems(self.snapshot.artifacts[artifact], path)]
                problems.extend(found)
            if outcome.decision is None:
                for criterion in stage.acceptance:
                    verdict = verdicts.get(criterion)
                    passed = verdict is not None and verdict.passed
                    entry: dict[str, object] = {"id": criterion, "passed": passed}
                    source = verdict.source if verdict and verdict.source else self._default_source(stage)
                    if verdict is not None and source:
                        entry["source"] = source
                    criteria.append(entry)
                    if not passed:
                        problems.append(f"criterion '{criterion}' " + (f"failed: {verdict.reason}" if verdict else "has no verdict"))
        ids: list[str] = []
        accepted = outcome.failure is None and not problems
        if accepted:
            produced_by = {"factory_version": self.snapshot.factory_version, "line": self.snapshot.line.id, "stage": stage.id, "run": run_id}
            carried = outcome.decision is not None and outcome.decision.approved and not outcome.decision.outputs and not filled
            for artifact in stage.outputs:
                version = self.snapshot.artifacts[artifact].version
                made = self.artifacts.derive(refs[0], artifact, version, produced_by, "passed") if carried else self.artifacts.put(run_id, artifact, version, outputs[artifact], produced_by, "passed")
                ids.append(made.artifact_id)
        elif problems:
            outcome.entries[-1] = {**outcome.entries[-1], "reason": "; ".join(problems)}
        record: AttemptRecord = {
            "run": run_id, "stage": stage.id, "number": number, "executors": outcome.entries,
            "outcome": "accepted" if accepted else ("rejected" if problems or outcome.decision is not None else "failed"),
            "inputs": [ref.artifact_id for ref in refs], "outputs": ids, "started_at": started, "ended_at": iso(self.clock.now_unix_nano()),
        }
        if criteria:
            record["criteria"] = criteria
        if outcome.cost is not None and not outcome.cost_unknown:
            record["cost"] = outcome.cost  # type: ignore[typeddict-item]
        if outcome.tokens is not None:
            record["tokens"] = outcome.tokens
        self.records.write_attempt(record)
        return record
