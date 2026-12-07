"""Immutable, JSON-safe records owned by local Factory Operations."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re
from typing import Literal
from uuid import uuid4


RunStatus = Literal[
    "requested",
    "running",
    "awaiting_treatment_approval",
    "awaiting_storyboard_approval",
    "awaiting_asset_approval",
    "awaiting_scene_review",
    "awaiting_sequence_review",
    "awaiting_release_approval",
    "done",
    "failed",
]
AttemptStatus = Literal["pending", "running", "done", "failed", "blocked"]
ValidationStatus = Literal["passed", "failed", "pending"]

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Run:
    id: str
    factory: str
    line: str
    line_version: str
    status: RunStatus
    created_at: str

    @classmethod
    def create(cls, factory: str, line: str, line_version: str) -> "Run":
        return cls(
            id=f"run-{uuid4().hex}",
            factory=factory,
            line=line,
            line_version=line_version,
            status="requested",
            created_at=_timestamp(),
        )

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class StageAttempt:
    id: str
    run_id: str
    stage: str
    number: int
    status: AttemptStatus

    @classmethod
    def pending(cls, run_id: str, stage: str, number: int = 1) -> "StageAttempt":
        if number < 1:
            raise ValueError("Attempt number must be at least one")
        return cls(
            id=f"attempt-{uuid4().hex}",
            run_id=run_id,
            stage=stage,
            number=number,
            status="pending",
        )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class SkillAttempt:
    """Evidence for one Atom Skill invocation within a Stage attempt."""

    factory_skill: str
    atom_skill: str
    status: AttemptStatus
    evidence: dict[str, object]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ArtifactInstance:
    id: str
    type: str
    type_version: str
    location: str
    produced_by: dict[str, str]
    validation: dict[str, ValidationStatus]
    sha256: str

    @classmethod
    def create(
        cls,
        *,
        artifact_id: str,
        artifact_type: str,
        type_version: str,
        location: str,
        factory_version: str,
        line: str,
        stage: str,
        run: str,
        sha256: str,
        status: ValidationStatus = "passed",
    ) -> "ArtifactInstance":
        if not _SHA256.fullmatch(sha256):
            raise ValueError("Artifact SHA-256 must be 64 lowercase hexadecimal characters")
        return cls(
            id=artifact_id,
            type=artifact_type,
            type_version=type_version,
            location=location,
            produced_by={
                "factory_version": factory_version,
                "line": line,
                "stage": stage,
                "run": run,
            },
            validation={"status": status},
            sha256=sha256,
        )

    def to_dict(self) -> dict[str, object]:
        return asdict(self)
