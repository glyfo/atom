"""A production: the Runs of the Lines of a recipe, run in the order of their Artifacts, each handing its result to the next.

A Line is one Run. A production starts a Run for each Line of the plan when everything that Line receives exists, passes the
instances that one Run made to the Runs that need them, and stops where a person has to decide. It can be called again at any
time, in another process, and continues where the records say it stopped. Its only memory is one small record, written once, that
says which recipe, which choices and which inputs it began with. Everything else it reads from the Runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Callable, Mapping

from .artifacts import contract_problems
from .coordinator import Coordinator, Executors, RecoveryPolicy
from .definitions import Snapshot
from .ports import ArtifactRef, ArtifactStore, Clock
from .recipe import Plan, Recipe, infer_choices, plan as make_plan
from .records import RecordStore
from .safety import create_text_exclusive, read_json_object, validate_identifier


class ProductionError(RuntimeError):
    """A production cannot be started or continued."""


@dataclass(frozen=True)
class LineState:
    line: str
    run: str | None
    status: str
    waiting_at: str | None = None


@dataclass(frozen=True)
class ProductionStatus:
    id: str
    status: str
    lines: tuple[LineState, ...]
    outputs: Mapping[str, ArtifactRef] = field(default_factory=dict)

    def waiting(self) -> list[LineState]:
        return [state for state in self.lines if state.status == "waiting"]


class Production:
    def __init__(
        self, recipe: Recipe, snapshots: Mapping[str, Snapshot], records: RecordStore, artifacts: ArtifactStore, executors_for: Callable[[Snapshot], Executors],
        clock: Clock, workspace_root: Path, policy: RecoveryPolicy = RecoveryPolicy(), keep_workspaces: bool = True,
    ) -> None:
        self.recipe, self.snapshots, self.records, self.artifacts = recipe, snapshots, records, artifacts
        self.executors_for, self.clock, self.workspace_root, self.policy, self.keep_workspaces = executors_for, clock, workspace_root, policy, keep_workspaces

    # -- the record of how a production began ------------------------------------------------------------------------

    def _path(self, production_id: str) -> Path:
        return self.records.root / "productions" / f"{validate_identifier(production_id, 'production id')}.json"

    def _load(self, production_id: str) -> dict[str, object]:
        try:
            value = read_json_object(self._path(production_id), "Production record")
        except FileNotFoundError as error:
            raise ProductionError(f"Unknown production '{production_id}'") from error
        if value.get("recipe") != self.recipe.id:
            raise ProductionError(f"Production '{production_id}' was made with the recipe '{value.get('recipe')}'")
        return value

    # -- revisions: a Line that failed is made again as a new Run ---------------------------------------------------------

    def _revisions_directory(self, production_id: str) -> Path:
        return self.records.root / "productions" / f"{validate_identifier(production_id, 'production id')}.revisions"

    def revisions(self, production_id: str) -> list[dict[str, object]]:
        """The revisions of the production, oldest first. A Run that failed stays as it was; each revision is a new Run of the same Line."""
        directory = self._revisions_directory(production_id)
        found = [read_json_object(path, "Revision record") for path in sorted(directory.glob("*.json"))] if directory.is_dir() else []
        return sorted(found, key=lambda item: (str(item["line"]), int(item["revision"])))  # type: ignore[arg-type]

    def run_of(self, production_id: str, line: str) -> str:
        """The Run that counts for a Line: the last revision, or the first Run."""
        mine = [item for item in self.revisions(production_id) if item["line"] == line]
        return str(mine[-1]["run"]) if mine else f"{production_id}--{line}"

    def revise(self, production_id: str, line: str, reason: str, feedback: list[dict[str, object]] | None = None) -> str:
        """Make a Line that failed again. Core ends a Run that a person rejected (`failed` is final), so this does not reopen it: it opens a new Run of the same Line
        with the same inputs, and records why. The Run that failed keeps its records and its trace."""
        record = self._load(production_id)
        if line not in list(record["lines"]):  # type: ignore[arg-type]
            raise ProductionError(f"The production has no Line '{line}'")
        if not reason.strip():
            raise ProductionError("A revision needs the reason that the Line is made again")
        current = self.run_of(production_id, line)
        latest = self._latest(current)
        if latest is None or latest["status"] != "failed":
            raise ProductionError(f"Only a Line that failed can be revised; '{line}' is {'not started' if latest is None else latest['status']}")
        number = len([item for item in self.revisions(production_id) if item["line"] == line]) + 2
        body = {"line": line, "revision": number, "run": f"{production_id}--{line}--r{number}", "previous_run": current, "reason": reason, "feedback": feedback or [],
                "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        directory = self._revisions_directory(production_id)
        directory.mkdir(parents=True, exist_ok=True)
        try:
            create_text_exclusive(directory / f"{line}--{number:03d}.json", json.dumps(body, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise ProductionError(f"Revision {number} of '{line}' already exists") from error
        return str(body["run"])

    def _definition(self, artifact: str):  # type: ignore[no-untyped-def]
        for snapshot in self.snapshots.values():
            if artifact in snapshot.artifacts:
                return snapshot.artifacts[artifact]
        raise ProductionError(f"No Line knows the Artifact '{artifact}'")

    # -- starting ---------------------------------------------------------------------------------------------------------

    def start(self, production_id: str, inputs: Mapping[str, Path | ArtifactRef], choices: Mapping[str, str] | None = None) -> Plan:
        """Choose the options from what was brought, check that it is enough and that nothing is left over, and record the beginning."""
        validate_identifier(production_id, "production id")
        if self._path(production_id).exists():
            raise ProductionError(f"Production '{production_id}' already exists")
        chosen = dict(choices) if choices else infer_choices(self.recipe, self.snapshots, set(inputs))
        planned = make_plan(self.recipe, self.snapshots, chosen)
        missing = sorted(set(planned.externals) - set(inputs))
        extra = sorted(set(inputs) - set(planned.externals))
        if missing:
            raise ProductionError("This production needs " + ", ".join(missing) + " as well")
        if extra:
            raise ProductionError("This production does not use " + ", ".join(extra) + ", and nothing is ignored in silence")
        stored: dict[str, str] = {}
        for artifact in planned.externals:
            given = inputs[artifact]
            if isinstance(given, ArtifactRef):
                stored[artifact] = given.artifact_id
                continue
            problems = contract_problems(self._definition(artifact), given)
            if problems:
                raise ProductionError(f"'{artifact}' does not meet its contract: " + "; ".join(problems))
            definition = self._definition(artifact)
            stored[artifact] = self.artifacts.put(production_id, artifact, definition.version, given, {"kind": "imported", "source": str(given)}, "passed").artifact_id
        body = {"id": production_id, "recipe": self.recipe.id, "choices": planned.choices, "lines": list(planned.lines), "externals": stored}
        try:
            create_text_exclusive(self._path(production_id), json.dumps(body, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise ProductionError(f"Production '{production_id}' already exists") from error
        return planned

    # -- continuing -------------------------------------------------------------------------------------------------------

    def _coordinator(self, line: str) -> Coordinator:
        snapshot = self.snapshots[line]
        return Coordinator(snapshot, self.records, self.artifacts, self.executors_for(snapshot), self.clock, self.workspace_root, self.policy, self.keep_workspaces)

    def _delivered(self, line: str, run_id: str) -> dict[str, ArtifactRef]:
        """What a finished Run delivered: the accepted instance of each output of its Line."""
        snapshot, found = self.snapshots[line], {}
        for stage_id in snapshot.line.stages:
            for attempt in self.records.attempts(run_id, stage_id):
                if attempt["outcome"] != "accepted":
                    continue
                for instance_id in attempt["outputs"]:
                    ref = self.artifacts.get(run_id, instance_id)
                    if ref.type in snapshot.line.outputs:
                        found[ref.type] = ref
        return found

    def advance(self, production_id: str) -> ProductionStatus:
        """Start and continue the Runs that can go on. Stops at a decision of a person or at a failure, and can be called again."""
        record = self._load(production_id)
        pool: dict[str, ArtifactRef] = {artifact: self.artifacts.get(production_id, str(instance)) for artifact, instance in dict(record["externals"]).items()}  # type: ignore[arg-type]
        states: list[LineState] = []
        failed = False
        for line in record["lines"]:  # type: ignore[union-attr]
            run_id = self.run_of(production_id, line)
            snapshot = self.snapshots[line]
            existing = self._latest(run_id)
            if existing is None:
                if failed or not all(artifact in pool for artifact in snapshot.line.inputs):
                    states.append(LineState(line, None, "blocked"))
                    continue
                self._coordinator(line).start({artifact: pool[artifact] for artifact in snapshot.line.inputs}, run_id=run_id)
            run = self._coordinator(line).advance(run_id)
            if run["status"] == "done":
                pool.update(self._delivered(line, run_id))
                states.append(LineState(line, run_id, "done"))
            elif run["status"] == "failed":
                failed = True
                states.append(LineState(line, run_id, "failed"))
            else:
                states.append(LineState(line, run_id, "waiting", str(run.get("wait_reason"))))
        done = all(state.status == "done" for state in states)
        status = "done" if done else "failed" if failed else "waiting" if any(state.status == "waiting" for state in states) else "blocked"
        return ProductionStatus(production_id, status, tuple(states), {artifact: ref for artifact, ref in pool.items() if artifact not in dict(record["externals"])})  # type: ignore[arg-type]

    def _latest(self, run_id: str):  # type: ignore[no-untyped-def]
        try:
            return self.records.latest_run(run_id)
        except FileNotFoundError:
            return None

    def decisions_wanted(self, production_id: str) -> list[tuple[str, str, ArtifactRef]]:
        """The decisions that are waiting for a person: the Run, the Stage and the instance to decide on."""
        wanted = []
        for state in self.advance_free(production_id):
            if state.status == "waiting" and state.run and state.waiting_at:
                wanted.append((state.run, state.waiting_at, self._coordinator(state.line).gate_input(state.run, state.waiting_at)))
        return wanted

    def advance_free(self, production_id: str) -> tuple[LineState, ...]:
        """The state of every Line as the records say it, without starting or continuing anything."""
        record = self._load(production_id)
        states = []
        for line in record["lines"]:  # type: ignore[union-attr]
            run_id = self.run_of(production_id, line)
            run = self._latest(run_id)
            if run is None:
                states.append(LineState(line, None, "blocked"))
            elif run["status"] == "done":
                states.append(LineState(line, run_id, "done"))
            elif run["status"] == "failed":
                states.append(LineState(line, run_id, "failed"))
            elif "wait_reason" in run:
                states.append(LineState(line, run_id, "waiting", str(run["wait_reason"])))
            else:
                states.append(LineState(line, run_id, "running"))
        return tuple(states)
