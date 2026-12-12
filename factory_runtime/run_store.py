"""Atomic filesystem persistence for local Factory Operations Runs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from typing import Any

from .contracts import Run, StageAttempt


class RunStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def run_dir(self, run_id: str) -> Path:
        legacy = self.root / run_id
        if legacy.is_dir():
            record = legacy / ".runtime" / "run.json"
            if not record.is_file():
                record = legacy / "run.json"
            try:
                value = json.loads(record.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                value = {}
            line = value.get("line") if isinstance(value, dict) else None
            if isinstance(line, str) and line:
                target = self.root / line / run_id
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(legacy), str(target))
                    self._rewrite_moved_run_paths(target, legacy, target)
                return target
            return legacy
        if self.root.is_dir():
            for line_directory in self.root.iterdir():
                candidate = line_directory / run_id
                if line_directory.is_dir() and candidate.is_dir():
                    return candidate
        return legacy

    @staticmethod
    def _rewrite_moved_run_paths(run_directory: Path, old: Path, new: Path) -> None:
        old_prefix, new_prefix = str(old) + "/", str(new) + "/"
        for path in run_directory.rglob("*.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            changed = RunStore._rewrite_artifact_paths(value, old_prefix, new_prefix)
            if changed != value:
                RunStore._write_json(path, changed)
        for path in run_directory.rglob("*"):
            if not path.is_symlink():
                continue
            try:
                target = Path(os.readlink(path))
            except OSError:
                continue
            target_text = str(target)
            if target_text.startswith(old_prefix):
                path.unlink(missing_ok=True)
                path.symlink_to(new_prefix + target_text[len(old_prefix):])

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
            self._migrate_legacy_layout(run_directory, runtime)
        return runtime

    @staticmethod
    def _migrate_legacy_layout(run_directory: Path, runtime: Path) -> None:
        """Move pre-.runtime operational folders without losing Run evidence."""
        marker = runtime / ".layout-v1"
        line_record = runtime / "run.json"
        try:
            run_value = json.loads(line_record.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            run_value = {}
        line_id = run_value.get("line") if isinstance(run_value, dict) else None
        if isinstance(line_id, str) and line_id:
            nested_line = run_directory / line_id
            if nested_line.is_dir():
                for name in ("stages", "trace.json"):
                    source, target = nested_line / name, run_directory / name
                    if source.exists() and not target.exists():
                        shutil.move(str(source), str(target))
                try:
                    nested_line.rmdir()
                except OSError:
                    pass
        if marker.exists():
            return
        names = ("artifacts", "attempts", "evidence", "delivery", "workspace", "run.json", "README.md")
        for name in names:
            source, target = run_directory / name, runtime / name
            if source.exists() and not target.exists():
                shutil.move(str(source), str(target))

        # Some earliest Runs stored their line identifier only in the visible
        # root run.json. Read it again after moving that record, then lift the
        # old nested Line view in this same migration pass.
        try:
            run_value = json.loads((runtime / "run.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            run_value = {}
        line_id = run_value.get("line") if isinstance(run_value, dict) else None
        if isinstance(line_id, str) and line_id:
            nested_line = run_directory / line_id
            if nested_line.is_dir():
                for name in ("stages", "trace.json"):
                    source, target = nested_line / name, run_directory / name
                    if source.exists() and not target.exists():
                        shutil.move(str(source), str(target))
                try:
                    nested_line.rmdir()
                except OSError:
                    pass

        notes = runtime / "notes"
        line_folder = run_directory / (line_id if isinstance(line_id, str) else "newsletter-to-video")
        for line_name in ("README.md", "production-board.md"):
            source = line_folder / line_name
            if source.exists():
                notes.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(notes / line_name))

        old_artifacts = str(run_directory / "artifacts") + "/"
        new_artifacts = str(runtime / "artifacts") + "/"
        for path in run_directory.rglob("*.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            changed = RunStore._rewrite_artifact_paths(value, old_artifacts, new_artifacts)
            if changed != value:
                RunStore._write_json(path, changed)

        # Stage views previously used absolute symlinks into artifacts/. Keep
        # them readable after the canonical store moves under .runtime/.
        for path in run_directory.rglob("*"):
            if not path.is_symlink():
                continue
            try:
                target = Path(os.readlink(path))
            except OSError:
                continue
            target_text = str(target)
            if target_text.startswith(old_artifacts):
                path.unlink(missing_ok=True)
                path.symlink_to(new_artifacts + target_text[len(old_artifacts):])
        marker.write_text("stage-organized-run-layout-v1\n", encoding="utf-8")

    @staticmethod
    def _rewrite_artifact_paths(value: Any, old: str, new: str) -> Any:
        if isinstance(value, str):
            if value.startswith("artifacts/"):
                return ".runtime/" + value
            return value.replace(old, new)
        if isinstance(value, list):
            return [RunStore._rewrite_artifact_paths(item, old, new) for item in value]
        if isinstance(value, dict):
            return {key: RunStore._rewrite_artifact_paths(item, old, new) for key, item in value.items()}
        return value

    def create(self, run: Run) -> Run:
        directory = self.root / run.line / run.id
        if directory.exists() or (self.root / run.id).exists():
            raise FileExistsError(f"Run already exists: {run.id}")
        if self.root.is_dir() and any((parent / run.id).exists() for parent in self.root.iterdir() if parent.is_dir()):
            raise FileExistsError(f"Run already exists: {run.id}")
        directory.parent.mkdir(parents=True, exist_ok=True)
        runtime = directory / ".runtime"
        runtime.mkdir(parents=True, exist_ok=False)
        for name in ("artifacts", "attempts", "evidence", "workspace"):
            (runtime / name).mkdir(parents=True, exist_ok=True)
        (runtime / ".layout-v1").write_text("stage-organized-run-layout-v1\n", encoding="utf-8")
        self._write_json(runtime / "run.json", run.to_dict())
        return run

    def load(self, run_id: str) -> dict[str, object]:
        path = self.runtime_dir(run_id) / "run.json"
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
        self._write_json(self.runtime_dir(run_id) / "run.json", run)

    def write_attempt(self, attempt: StageAttempt, payload: dict[str, object]) -> Path:
        if not self.run_dir(attempt.run_id).is_dir():
            raise FileNotFoundError(f"Unknown Run '{attempt.run_id}'")
        body: dict[str, object] = {"attempt": attempt.to_dict(), "payload": payload}
        path = self.runtime_dir(attempt.run_id) / "attempts" / f"{attempt.number:03d}-{attempt.stage}.json"
        self._write_json(path, body)
        return path

    def supersede_stage_attempt(self, run_id: str, stage_id: str, reason: str) -> None:
        """Keep prior evidence while making the latest attempt runnable again."""
        matches = sorted((self.runtime_dir(run_id) / "attempts").glob(f"*-{stage_id}.json"))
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
        path = self.runtime_dir(run_id) / "evidence" / name
        self._write_json(path, payload)
        return path

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(path)
