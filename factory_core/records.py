"""Operations records and their append-only store.

A record is a document that conforms to a Core schema. It is validated when it is written and when it is read,
and it is never rewritten: a change of state is a new revision, and an Attempt is written once.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict

from .safety import CorruptRecordError, create_text_exclusive, read_json_object, validate_identifier
from .schema import load_schema, validate


class Cost(TypedDict):
    amount: float
    currency: str


class _RunRequired(TypedDict):
    id: str
    factory: str
    factory_version: str
    line: str
    line_version: str
    status: str
    inputs: list[str]
    started_at: str


class RunRecord(_RunRequired, total=False):
    wait_reason: str
    definition_digest: str
    ended_at: str
    cost: Cost


class _StageRequired(TypedDict):
    run: str
    stage: str
    stage_version: str
    status: str
    attempts: int


class StageExecutionRecord(_StageRequired, total=False):
    started_at: str
    ended_at: str


class _AttemptRequired(TypedDict):
    run: str
    stage: str
    number: int
    executors: list[dict[str, object]]
    outcome: str
    inputs: list[str]
    outputs: list[str]
    started_at: str


class AttemptRecord(_AttemptRequired, total=False):
    criteria: list[dict[str, object]]
    ended_at: str
    cost: Cost
    tokens: dict[str, int]


class InvalidRecordError(ValueError):
    """A record does not conform to its schema."""

    def __init__(self, kind: str, problems: list[str]) -> None:
        super().__init__(f"Invalid {kind} record: " + "; ".join(problems))
        self.problems = problems


class RevisionConflictError(RuntimeError):
    """Another writer created this revision first. Read the latest record and decide again."""


class AttemptExistsError(RuntimeError):
    """An Attempt record is written once and never replaced."""


def _checked(kind: str, schema_name: str, record: object) -> None:
    problems = validate(record, load_schema(schema_name))
    if problems:
        raise InvalidRecordError(kind, problems)


class RecordStore:
    """Layout: <root>/<run>/records/run/<revision>.json, .../stage/<stage>/<revision>.json, .../attempt/<stage>/<number>.json."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _directory(self, run_id: str, *parts: str) -> Path:
        validate_identifier(run_id, "Run id")
        for part in parts:
            validate_identifier(part, "record name")
        return self.root.joinpath(run_id, "records", *parts)

    @staticmethod
    def _revisions(directory: Path) -> list[Path]:
        return sorted(directory.glob("[0-9]*.json")) if directory.is_dir() else []

    def _append(self, directory: Path, kind: str, schema: str, record: object) -> int:
        _checked(kind, schema, record)
        revision = len(self._revisions(directory)) + 1
        try:
            create_text_exclusive(directory / f"{revision:06d}.json", json.dumps(record, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise RevisionConflictError(f"{kind} revision {revision} already exists") from error
        return revision

    def _load(self, path: Path, kind: str, schema: str) -> dict[str, object]:
        value = read_json_object(path, f"{kind} record")
        problems = validate(value, load_schema(schema))
        if problems:
            raise CorruptRecordError(f"{kind} record at {path} does not conform: " + "; ".join(problems))
        return value

    def append_run(self, record: RunRecord) -> int:
        """Add a revision of the Run record and return its number, starting at 1."""
        return self._append(self._directory(record["id"], "run"), "Run", "run", record)

    def run_history(self, run_id: str) -> list[RunRecord]:
        return [self._load(path, "Run", "run") for path in self._revisions(self._directory(run_id, "run"))]  # type: ignore[misc]

    def latest_run(self, run_id: str) -> RunRecord:
        history = self.run_history(run_id)
        if not history:
            raise FileNotFoundError(f"Unknown Run '{run_id}'")
        return history[-1]

    def append_stage_execution(self, record: StageExecutionRecord) -> int:
        return self._append(self._directory(record["run"], "stage", record["stage"]), "Stage execution", "stage-execution", record)

    def stage_history(self, run_id: str, stage_id: str) -> list[StageExecutionRecord]:
        directory = self._directory(run_id, "stage", stage_id)
        return [self._load(path, "Stage execution", "stage-execution") for path in self._revisions(directory)]  # type: ignore[misc]

    def latest_stage_execution(self, run_id: str, stage_id: str) -> StageExecutionRecord | None:
        history = self.stage_history(run_id, stage_id)
        return history[-1] if history else None

    def write_attempt(self, record: AttemptRecord) -> Path:
        _checked("Attempt", "attempt", record)
        path = self._directory(record["run"], "attempt", record["stage"]) / f"{record['number']:06d}.json"
        try:
            create_text_exclusive(path, json.dumps(record, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise AttemptExistsError(f"Attempt {record['number']} of Stage '{record['stage']}' already exists") from error
        return path

    def attempts(self, run_id: str, stage_id: str) -> list[AttemptRecord]:
        directory = self._directory(run_id, "attempt", stage_id)
        return [self._load(path, "Attempt", "attempt") for path in self._revisions(directory)]  # type: ignore[misc]
