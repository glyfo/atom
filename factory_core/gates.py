"""A human gate that keeps its decisions in files, each bound to the content it was given about.

A decision about a draft does not carry over to a changed draft: the next decision is a new file named by the digest.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from .ports import ArtifactRef, GateDecision
from .records import InvalidRecordError
from .safety import CorruptRecordError, create_text_exclusive, read_json_object, validate_identifier


class DecisionExistsError(RuntimeError):
    """A decision about this content was already recorded and a decision is never replaced."""


class FileHumanGate:
    """Layout: <root>/<run>/gates/<gate>/<sha256>.json. It implements the HumanGate port."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, run_id: str, gate_id: str, sha256: str) -> Path:
        validate_identifier(run_id, "Run id")
        validate_identifier(gate_id, "gate id")
        validate_identifier(sha256, "digest")
        return self.root / run_id / "gates" / gate_id / f"{sha256}.json"

    def record(self, run_id: str, gate_id: str, artifact: ArtifactRef, approved: bool, role: str, reason: str = "", findings: Sequence[Mapping[str, str]] = (), decided_at: str | None = None) -> Path:
        """Record the decision of a person, in a named role, about this content. It is written once."""
        if not role.strip():
            raise InvalidRecordError("gate decision", ["a decision needs the role that made it"])
        path = self._path(run_id, gate_id, artifact.sha256)
        moment = decided_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        body = {"approved": approved, "role": role, "reason": reason, "artifact": artifact.artifact_id, "artifact_sha256": artifact.sha256,
                "findings": [dict(item) for item in findings], "decided_at": moment}
        try:
            create_text_exclusive(path, json.dumps(body, indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise DecisionExistsError(f"A decision about this content of gate '{gate_id}' already exists") from error
        return path

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision | None:
        path = self._path(run_id, gate_id, artifact.sha256)
        try:
            value = read_json_object(path, "Gate decision")
        except FileNotFoundError:
            return None
        if value.get("artifact_sha256") != artifact.sha256 or not isinstance(value.get("approved"), bool) or not isinstance(value.get("role"), str):
            raise CorruptRecordError(f"Gate decision at {path} does not describe this content")
        return GateDecision(bool(value["approved"]), str(value["role"]), str(value.get("reason", "")), artifact_sha256=artifact.sha256,
                            findings=tuple(dict(item) for item in value.get("findings", []) if isinstance(item, dict)), decided_at=value.get("decided_at"))
