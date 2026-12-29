"""The seams of the runtime core. Each one is a Protocol that an adapter or the composition root implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class ArtifactRef:
    """A reference to one immutable Artifact instance. Stages exchange references and never content (OPS-008)."""

    run_id: str
    artifact_id: str
    type: str
    type_version: str
    location: str
    sha256: str
    validation: str = "passed"


@dataclass(frozen=True)
class SkillRequest:
    run_id: str
    stage_id: str
    attempt: int
    skill_id: str
    inputs: Sequence[ArtifactRef]
    workspace: Path
    outputs: tuple[str, ...] = ()
    criteria: Mapping[str, str] = field(default_factory=dict)
    produced: Mapping[str, Path] = field(default_factory=dict)
    params: Mapping[str, object] = field(default_factory=dict)
    contracts: Mapping[str, Mapping[str, object]] = field(default_factory=dict)  # by output: format, required_fields, schema
    resources: Mapping[str, Path] = field(default_factory=dict)  # by '<skill id>/<path>': the examples and references of the Skills


@dataclass(frozen=True)
class CriterionVerdict:
    criterion_id: str
    passed: bool
    reason: str = ""
    source: str = ""


@dataclass(frozen=True)
class SkillResult:
    """What an executor returns. Outputs are paths by Artifact id, because the Stage names its outputs."""

    outputs: Mapping[str, Path]
    verdicts: Sequence[CriterionVerdict] = ()
    notes: str = ""
    not_covered: str | None = None
    cost: Mapping[str, object] | None = None  # {"amount": number, "currency": "USD"}, absent when not known
    tokens: Mapping[str, int] | None = None  # {"input": n, "output": n}, absent when not known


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
    """A decision of a person. When it approves and gives no outputs, the approved input is carried forward as the output.
    That is possible only at a Stage with one input and one output: any other approval gives every output.

    When `artifact_sha256` is given, the decision applies to that content only. A decision about content that has since
    changed is stale and does not count.
    """

    approved: bool
    role: str
    reason: str = ""
    outputs: Mapping[str, Path] = field(default_factory=dict)
    artifact_sha256: str | None = None
    decided_at: str = ""


class ArtifactStore(Protocol):
    """Immutable Artifact instances. A reference never points to a changed result: a change is a new instance."""

    def put(self, run_id: str, artifact_type: str, type_version: str, source: Path, produced_by: Mapping[str, str], validation: str) -> ArtifactRef: ...

    def derive(self, ref: ArtifactRef, artifact_type: str, type_version: str, produced_by: Mapping[str, str], validation: str) -> ArtifactRef:
        """A new instance over the content of an existing one, without reading or copying it."""
        ...

    def get(self, run_id: str, artifact_id: str) -> ArtifactRef: ...

    def resolve(self, ref: ArtifactRef) -> Path: ...

    def verify(self, ref: ArtifactRef) -> bool:
        """True when the stored content still has the digest of the reference."""
        ...


class Clock(Protocol):
    def now_unix_nano(self) -> int: ...
