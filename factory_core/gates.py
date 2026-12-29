"""A human gate that keeps its decisions in files, each bound to the content it was given about.

A decision about a draft does not carry over to a changed draft: the next decision is a new file named by the digest.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from typing import Mapping, Sequence

from .ports import ArtifactRef, GateDecision
from .records import InvalidRecordError
from .safety import CorruptRecordError, create_text_exclusive, read_json_object, validate_identifier


class DecisionExistsError(RuntimeError):
    """A decision about this content was already recorded and a decision is never replaced."""


def gate_subject(refs: Sequence[ArtifactRef]) -> ArtifactRef:
    """What a decision is about. With several inputs it is bound to all of them: a change in any one asks again."""
    if len(refs) == 1:
        return refs[0]
    bound = "\n".join(f"{ref.type} {ref.sha256}" for ref in refs)
    return dataclasses.replace(refs[0], sha256=hashlib.sha256(bound.encode("utf-8")).hexdigest())


def filled_from_decision(content: Path, fields: Mapping[str, str], approved: bool, role: str, reason: str, decided_at: str) -> str | None:
    """The JSON content with the fields that the decision fills, or None when it is not a JSON object."""
    values = {"decision": "approved" if approved else "rejected", "role": role, "reason": reason, "decided_at": decided_at}
    try:
        value = json.loads(content.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, dict):
        return None
    value.update({name: values[source] for name, source in fields.items()})
    return json.dumps(value, ensure_ascii=False, indent=2)


class FileHumanGate:
    """Layout: <root>/<run>/gates/<gate>/<sha256>.json, and the documents that a decision gave in <root>/<run>/gate-outputs/.
    It implements the HumanGate port."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, run_id: str, gate_id: str, sha256: str) -> Path:
        validate_identifier(run_id, "Run id")
        validate_identifier(gate_id, "gate id")
        validate_identifier(sha256, "digest")
        return self.root / run_id / "gates" / gate_id / f"{sha256}.json"

    def _keep(self, run_id: str, gate_id: str, outputs: Mapping[str, Path]) -> dict[str, dict[str, str]]:
        """Copy each document of a decision, under the digest of its content, so that what was approved cannot change."""
        kept: dict[str, dict[str, str]] = {}
        for name, source in sorted(outputs.items()):
            validate_identifier(name, "Artifact id")
            if not Path(source).is_file():
                raise InvalidRecordError("gate decision", [f"the output '{name}' is not a file"])
            digest = hashlib.sha256(Path(source).read_bytes()).hexdigest()
            relative = Path(run_id) / "gate-outputs" / gate_id / digest / Path(source).name
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, self.root / relative)
            kept[name] = {"path": relative.as_posix(), "sha256": digest}
        return kept

    def record(self, run_id: str, gate_id: str, artifact: ArtifactRef, approved: bool, role: str, reason: str = "", outputs: Mapping[str, Path] | None = None) -> Path:
        """Record the decision of a person, in a named role, about this content. It is written once."""
        if not role.strip():
            raise InvalidRecordError("gate decision", ["a decision needs the role that made it"])
        path = self._path(run_id, gate_id, artifact.sha256)
        body = {"approved": approved, "role": role, "reason": reason, "artifact": artifact.artifact_id, "artifact_sha256": artifact.sha256,
                "decided_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        if outputs:
            body["outputs"] = self._keep(run_id, gate_id, outputs)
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
        outputs: dict[str, Path] = {}
        for name, item in dict(value.get("outputs") or {}).items():
            content = self.root / str(item["path"])
            if not content.is_file() or hashlib.sha256(content.read_bytes()).hexdigest() != item["sha256"]:
                raise CorruptRecordError(f"The output '{name}' of the decision at {path} is not the document that was given")
            outputs[name] = content
        return GateDecision(bool(value["approved"]), str(value["role"]), str(value.get("reason", "")), outputs, artifact_sha256=artifact.sha256, decided_at=str(value.get("decided_at", "")))
