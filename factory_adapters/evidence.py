"""Evidence records of Atom Operations: append-only references to what was judged or measured, one file each, under the Run (`records/<run>/evidence/<id>.json`).

A record conforms to the Evidence schema of AI Factory and has no other field. The Run is the folder that holds it. What a person said lives in a file named by its content
(`records/<run>/evidence-detail/<sha256>.json`), and the record points to it."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from factory_core.safety import create_text_exclusive, read_json_object, validate_identifier
from factory_core.schema import load_schema, validate

# The validator of Core accepts `format` and does not check it, so the time is checked here.
_DATE_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})")


class EvidenceError(ValueError):
    """An Evidence record is not valid, or one with its id already exists."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def problems_of(record: object) -> list[str]:
    problems = validate(record, load_schema("evidence"))
    if problems:
        return problems
    at = str(record["recorded_at"])  # type: ignore[index]
    try:
        if not _DATE_TIME.fullmatch(at):
            raise ValueError(at)
        datetime.fromisoformat(at[:19])
    except ValueError:
        return ["$.recorded_at: is not a date-time"]
    return []


class EvidenceStore:
    def __init__(self, records_root: Path) -> None:
        self.root = records_root

    def _directory(self, run_id: str, name: str = "evidence") -> Path:
        return self.root / validate_identifier(run_id, "Run id") / name

    def append(self, run_id: str, record: Mapping[str, object]) -> Path:
        problems = problems_of(dict(record))
        if problems:
            raise EvidenceError("Invalid Evidence record: " + "; ".join(problems))
        path = self._directory(run_id) / f"{validate_identifier(record['id'], 'Evidence id')}.json"
        try:
            create_text_exclusive(path, json.dumps(dict(record), indent=2, sort_keys=True) + "\n")
        except FileExistsError as error:
            raise EvidenceError(f"Evidence '{record['id']}' of Run '{run_id}' already exists and is never replaced") from error
        return path

    def exists(self, run_id: str, evidence_id: str) -> bool:
        return (self._directory(run_id) / f"{validate_identifier(evidence_id, 'Evidence id')}.json").is_file()

    def keep_detail(self, run_id: str, detail: Mapping[str, Any]) -> tuple[str, str]:
        """Write what a record points to, and return (its SHA-256, its path from the records root)."""
        text = json.dumps(detail, indent=2, sort_keys=True) + "\n"
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        path = self._directory(run_id, "evidence-detail") / f"{digest}.json"
        try:
            create_text_exclusive(path, text)
        except FileExistsError:
            pass  # the name is the content: it is already there
        return digest, path.relative_to(self.root).as_posix()

    def for_run(self, run_id: str) -> list[dict[str, Any]]:
        found = []
        for path in sorted(self._directory(run_id).glob("*.json")):
            record = read_json_object(path, "Evidence record")
            problems = problems_of(record)
            if problems:
                raise EvidenceError(f"Evidence record at {path} does not conform: " + "; ".join(problems))
            found.append(record)
        return sorted(found, key=lambda item: (str(item["recorded_at"]), str(item["id"])))

    def for_artifact(self, artifact_id: str) -> list[dict[str, Any]]:
        runs = sorted(path.parent.name for path in self.root.glob("*/evidence") if path.is_dir())
        return [record for run in runs for record in self.for_run(run) if record.get("artifact") == artifact_id]
