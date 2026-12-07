"""Atomic filesystem persistence for local Factory Operations Runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts import Run, StageAttempt


class RunStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def run_dir(self, run_id: str) -> Path:
        return self.root / run_id

    def create(self, run: Run) -> Run:
        directory = self.run_dir(run.id)
        if directory.exists():
            raise FileExistsError(f"Run already exists: {run.id}")
        for name in ("artifacts", "attempts", "evidence", "delivery", "workspace"):
            (directory / name).mkdir(parents=True, exist_ok=False)
        self._write_json(directory / "run.json", run.to_dict())
        return run

    def load(self, run_id: str) -> dict[str, object]:
        path = self.run_dir(run_id) / "run.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise FileNotFoundError(f"Cannot load Run '{run_id}'") from error
        if not isinstance(value, dict):
            raise ValueError(f"Run record is not an object: {run_id}")
        return value

    def set_status(self, run_id: str, status: str) -> None:
        run = self.load(run_id)
        run["status"] = status
        self._write_json(self.run_dir(run_id) / "run.json", run)

    def write_attempt(self, attempt: StageAttempt, payload: dict[str, object]) -> Path:
        if not self.run_dir(attempt.run_id).is_dir():
            raise FileNotFoundError(f"Unknown Run '{attempt.run_id}'")
        body: dict[str, object] = {"attempt": attempt.to_dict(), "payload": payload}
        path = self.run_dir(attempt.run_id) / "attempts" / f"{attempt.number:03d}-{attempt.stage}.json"
        self._write_json(path, body)
        return path

    def supersede_stage_attempt(self, run_id: str, stage_id: str, reason: str) -> None:
        """Keep prior evidence while making the latest attempt runnable again."""
        matches = sorted((self.run_dir(run_id) / "attempts").glob(f"*-{stage_id}.json"))
        if not matches:
            return
        path = matches[-1]
        value = json.loads(path.read_text(encoding="utf-8"))
        attempt = value.get("attempt", {})
        if not isinstance(attempt, dict) or attempt.get("status") != "done":
            return
        attempt["status"] = "blocked"
        payload = value.get("payload", {})
        if not isinstance(payload, dict):
            payload = {}
        payload["superseded"] = True
        payload["superseded_reason"] = reason
        value["attempt"], value["payload"] = attempt, payload
        self._write_json(path, value)

    def write_evidence(self, run_id: str, name: str, payload: dict[str, object]) -> Path:
        if Path(name).name != name or not name.endswith(".json"):
            raise ValueError("Evidence name must be a JSON filename without path separators")
        if not self.run_dir(run_id).is_dir():
            raise FileNotFoundError(f"Unknown Run '{run_id}'")
        path = self.run_dir(run_id) / "evidence" / name
        self._write_json(path, payload)
        return path

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(path)
