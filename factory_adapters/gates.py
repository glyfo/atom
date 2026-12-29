"""The human gate of Atom: the gate of Core, with what a person found and when they decided.

`FileHumanGate` keeps the decision (approved, role, reason) bound to the content. Here the same file also holds the findings ({target, defect, note}), so that defects can be counted
across productions, and the time of the decision, so that the wait of the production for the person can be measured. Core does not know about either."""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from factory_core.gates import FileHumanGate
from factory_core.ports import ArtifactRef


class AtomHumanGate(FileHumanGate):
    def record(self, run_id: str, gate_id: str, artifact: ArtifactRef, approved: bool, role: str, reason: str = "", findings: Sequence[Mapping[str, str]] = (), outputs: Mapping[str, Path] | None = None) -> Path:  # type: ignore[override]
        path = super().record(run_id, gate_id, artifact, approved, role, reason, outputs)
        body = json.loads(path.read_text(encoding="utf-8"))
        body.update({"findings": [dict(item) for item in findings], "decided_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
        path.write_text(json.dumps(body, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def extras(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> dict[str, Any]:
        """The findings and the time of the decision about this content, or nothing if there is none."""
        try:
            body = json.loads(self._path(run_id, gate_id, artifact.sha256).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {"findings": [item for item in body.get("findings", []) if isinstance(item, dict)], "decided_at": body.get("decided_at")}
