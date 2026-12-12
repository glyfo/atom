"""The seams of the runtime core. Each one is a Protocol that an adapter or the composition root implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class ArtifactRef:
    """A reference to one immutable Artifact instance. Stages exchange references and never content (OPS-008)."""

    artifact_id: str
    type: str
    type_version: str
    location: str
    sha256: str


@dataclass(frozen=True)
class SkillRequest:
    run_id: str
    stage_id: str
    attempt: int
    skill_id: str
    inputs: Sequence[ArtifactRef]
    workspace: Path
    params: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class CriterionVerdict:
    criterion_id: str
    passed: bool
    reason: str = ""


@dataclass(frozen=True)
class SkillResult:
    """What an executor returns. Outputs are paths by Artifact id, because the Stage names its outputs."""

    outputs: Mapping[str, Path]
    verdicts: Sequence[CriterionVerdict] = ()
    notes: str = ""
    not_covered: str | None = None


class SkillExecutor(Protocol):
    """Runs a Skill that is code. It must honour a time limit and return or raise, and it never decides the Stage outcome."""

    def execute(self, request: SkillRequest) -> SkillResult: ...


class AgentExecutor(Protocol):
    """Runs a Skill that is instructions, through an agent. Its answer is untrusted data until the core validates it."""

    def execute(self, request: SkillRequest, instructions: str, allowed_skills: Sequence[str]) -> SkillResult: ...


class HumanGate(Protocol):
    """Records that a person decided, in a named role, about one Artifact instance."""

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> "GateDecision | None": ...


@dataclass(frozen=True)
class GateDecision:
    approved: bool
    role: str
    reason: str = ""


class ArtifactStore(Protocol):
    def put(self, run_id: str, artifact_type: str, type_version: str, source: Path) -> ArtifactRef: ...

    def resolve(self, ref: ArtifactRef) -> Path: ...


class Clock(Protocol):
    def now_unix_nano(self) -> int: ...
