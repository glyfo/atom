"""Atomic filesystem persistence for local Factory Operations Runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contracts import Run, StageAttempt
from .safety import read_json_object, validate_identifier, write_text_atomic


class RunStore:
    """Runs live at <root>/<line>/<run id>/, and their operational state in .runtime/ inside it."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def run_dir(self, run_id: str) -> Path:
        validate_identifier(run_id, "Run id")
        if self.root.is_dir():
            for line_directory in sorted(self.root.iterdir()):
                candidate = line_directory / run_id
                if line_directory.is_dir() and candidate.is_dir():
                    return candidate
        return self.root / run_id

    def runtime_dir(self, run_id: str) -> Path:
        """Return Atom's hidden operational state for a Run.

        User-facing Run contents live only in the Line's Stage tree and its
        single OTLP trace. Mutable checkpoints and canonical artifact storage
        stay under .runtime so they do not obscure that view in Finder.
        """
        run_directory = self.run_dir(run_id)
        runtime = run_directory / ".runtime"
        if run_directory.is_dir():
            runtime.mkdir(exist_ok=True)
        return runtime

    def create(self, run: Run) -> Run:
        validate_identifier(run.id, "Run id")
        validate_identifier(run.line, "Line id")
        directory = self.root / run.line / run.id
        if directory.exists() or (self.root.is_dir() and any((parent / run.id).exists() for parent in self.root.iterdir() if parent.is_dir())):
            raise FileExistsError(f"Run already exists: {run.id}")
        runtime = directory / ".runtime"
        runtime.mkdir(parents=True, exist_ok=False)
        for name in ("artifacts", "attempts", "evidence", "workspace"):
            (runtime / name).mkdir(parents=True, exist_ok=True)
        self._write_json(runtime / "run.json", run.to_dict())
        return run

    def load(self, run_id: str) -> dict[str, object]:
        try:
            return read_json_object(self.runtime_dir(run_id) / "run.json", f"Run record '{run_id}'")
        except FileNotFoundError as error:
            raise FileNotFoundError(f"Cannot load Run '{run_id}'") from error

    def set_status(self, run_id: str, status: str) -> None:
        run = self.load(run_id)
        run["status"] = status
        self._write_json(self.runtime_dir(run_id) / "run.json", run)

    def write_attempt(self, attempt: StageAttempt, payload: dict[str, object]) -> Path:
        validate_identifier(attempt.stage, "Stage id")
        if not self.run_dir(attempt.run_id).is_dir():
            raise FileNotFoundError(f"Unknown Run '{attempt.run_id}'")
        body: dict[str, object] = {"attempt": attempt.to_dict(), "payload": payload}
        path = self.runtime_dir(attempt.run_id) / "attempts" / f"{attempt.number:03d}-{attempt.stage}.json"
        self._write_json(path, body)
        return path

    def supersede_stage_attempt(self, run_id: str, stage_id: str, reason: str) -> None:
        """Keep prior evidence while making the latest attempt runnable again."""
        validate_identifier(stage_id, "Stage id")
        matches = sorted((self.runtime_dir(run_id) / "attempts").glob(f"*-{stage_id}.json"))
        if not matches:
            return
        path = matches[-1]
        value = read_json_object(path, "Attempt record")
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
        path = self.runtime_dir(run_id) / "evidence" / name
        self._write_json(path, payload)
        return path

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        write_text_atomic(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")
