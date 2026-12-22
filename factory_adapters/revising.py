"""A production in which a Line that a person rejected can be made again.

In Core a Run that failed is final, and so the rejected Line is not reopened: `revise` opens a new Run of the same Line with the same inputs (`<production>--<line>--r2`), and
writes why. The Run that failed keeps its records. `Production` of Core is not changed: this one only decides which Run counts for a Line."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from factory_core.coordinator import Coordinator  # noqa: F401 - the Runs are made by Core
from factory_core.ports import ArtifactRef
from factory_core.production import LineState, Production, ProductionError, ProductionStatus
from factory_core.safety import create_text_exclusive, read_json_object, validate_identifier


class RevisingProduction(Production):
    guard: Callable[[str, str, str], None] | None = None  # (line, run, status), asked before a Run that is not finished executes anything

    def _revisions_directory(self, production_id: str) -> Path:
        return self.records.root / "productions" / f"{validate_identifier(production_id, 'production id')}.revisions"

    def revisions(self, production_id: str) -> list[dict[str, object]]:
        directory = self._revisions_directory(production_id)
        found = [read_json_object(path, "Revision record") for path in sorted(directory.glob("*.json"))] if directory.is_dir() else []
        return sorted(found, key=lambda item: (str(item["line"]), int(item["revision"])))  # type: ignore[arg-type]

    def run_of(self, production_id: str, line: str) -> str:
        """The Run that counts for a Line: the last revision, or the first Run."""
        mine = [item for item in self.revisions(production_id) if item["line"] == line]
        return str(mine[-1]["run"]) if mine else f"{production_id}--{line}"

    def revise(self, production_id: str, line: str, reason: str, feedback: list[dict[str, object]] | None = None) -> str:
        record = self._load(production_id)
        if line not in list(record["lines"]):  # type: ignore[arg-type]
            raise ProductionError(f"The production has no Line '{line}'")
        if not reason.strip():
            raise ProductionError("A revision needs the reason that the Line is made again")
        current = self.run_of(production_id, line)
        latest = self._latest(current)
        if latest is None or latest["status"] != "failed":
            raise ProductionError(f"Only a Line that failed can be revised; '{line}' is {'not started' if latest is None else latest['status']}")
        return self._new_revision(production_id, line, reason, feedback or [])

    def reopen(self, production_id: str, line: str, reason: str, feedback: list[dict[str, object]]) -> list[str]:
        """Make again a Line that had already finished, because a person found a defect in what came out at the end, and with it every Line that used
        what it delivered. Each gets a new Run; the Runs before keep their records. Returns the Lines, in the order of the production."""
        lines = [str(item) for item in self._load(production_id)["lines"]]  # type: ignore[union-attr]
        if line not in lines:
            raise ProductionError(f"The production has no Line '{line}'")
        if not reason.strip():
            raise ProductionError("A revision needs the reason that the Line is made again")
        latest = self._latest(self.run_of(production_id, line))
        if latest is None or latest["status"] not in ("done", "failed"):
            raise ProductionError(f"'{line}' has not finished, so there is nothing of it to correct yet")
        changed, after = set(self.snapshots[line].line.outputs), []
        for other in lines[lines.index(line) + 1:]:
            if changed & set(self.snapshots[other].line.inputs) and self._latest(self.run_of(production_id, other)) is not None:
                after.append(other)
                changed |= set(self.snapshots[other].line.outputs)
        # The Lines that follow are written first: stopped half way, a Line is made once too often and none is left with an input that was replaced.
        for other in after:
            self._new_revision(production_id, other, f"Made again because '{line}' was corrected", [{"gate": "downstream"}])
        self._new_revision(production_id, line, reason, feedback)
        return [line, *after]

    def _new_revision(self, production_id: str, line: str, reason: str, feedback: list[dict[str, object]]) -> str:
        current = self.run_of(production_id, line)
        number = len([item for item in self.revisions(production_id) if item["line"] == line]) + 2
        body = {"line": line, "revision": number, "run": f"{production_id}--{line}--r{number}", "previous_run": current, "reason": reason, "feedback": feedback,
                "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        directory = self._revisions_directory(production_id)
        directory.mkdir(parents=True, exist_ok=True)
        try:
            create_text_exclusive(directory / f"{line}--{number:03d}.json", json.dumps(body, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise ProductionError(f"Revision {number} of '{line}' already exists") from error
        return str(body["run"])

    # The two methods of Core that name the Run of a Line, the same but for `run_of`.
    def advance(self, production_id: str) -> ProductionStatus:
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
            current = self._latest(run_id)
            if self.guard is not None and current is not None and current["status"] not in ("done", "failed"):
                self.guard(line, run_id, str(current["status"]))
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

    def advance_free(self, production_id: str) -> tuple[LineState, ...]:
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
