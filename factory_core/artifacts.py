"""A filesystem store of immutable Artifact instances and the contract check of their content."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
from typing import Mapping

from .definitions import ArtifactDefinition
from .ports import ArtifactRef
from .records import InvalidRecordError
from .safety import CorruptRecordError, create_text_exclusive, read_json_object, validate_identifier
from .schema import load_schema, validate


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def contract_problems(definition: ArtifactDefinition, content: Path) -> list[str]:
    """Check content against the contract of its Artifact: it must exist, and a JSON Artifact must hold its required fields."""
    if not content.is_file() or content.stat().st_size == 0:
        return ["the content is missing or empty"]
    if definition.format != "json":
        return []
    try:
        value = json.loads(content.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return [f"the content is not valid JSON: {error}"]
    if not isinstance(value, dict):
        return ["a JSON Artifact must be an object"]
    return [f"missing required field '{field}'" for field in definition.required_fields if field not in value]


class FileArtifactStore:
    """Layout: <root>/<run>/artifacts/<id>/{content,instance.json}. The id is the type and the start of the digest.

    Storing the same content again with the same type, origin and validation returns the instance that exists.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def _directory(self, run_id: str, artifact_id: str) -> Path:
        validate_identifier(run_id, "Run id")
        validate_identifier(artifact_id, "Artifact id")
        return self.root / run_id / "artifacts" / artifact_id

    def put(self, run_id: str, artifact_type: str, type_version: str, source: Path, produced_by: Mapping[str, str], validation: str) -> ArtifactRef:
        validate_identifier(artifact_type, "Artifact type")
        digest = sha256_of(source)
        wanted = {"type": artifact_type, "type_version": type_version, "produced_by": dict(produced_by), "validation": {"status": validation}}
        for number in range(1, 1000):
            artifact_id = f"{artifact_type}-{digest[:16]}" + ("" if number == 1 else f"-{number}")
            directory = self._directory(run_id, artifact_id)
            if (directory / "instance.json").is_file():
                existing = read_json_object(directory / "instance.json", "Artifact instance record")
                if all(existing.get(key) == value for key, value in wanted.items()):
                    return self.get(run_id, artifact_id)
                continue
            return self._create(run_id, artifact_id, directory, source, digest, wanted)
        raise RuntimeError("too many instances of the same content")

    def _create(self, run_id: str, artifact_id: str, directory: Path, source: Path, digest: str, wanted: dict[str, object]) -> ArtifactRef:
        directory.mkdir(parents=True, exist_ok=True)
        content = directory / "content"
        if not content.exists():
            temporary = directory / ".content.tmp"
            shutil.copyfile(source, temporary)
            temporary.replace(content)
        instance = {"id": artifact_id, "location": f"artifacts/{artifact_id}/content", "digest": {"algorithm": "sha256", "value": digest}, **wanted}
        problems = validate(instance, load_schema("artifact-instance"))
        if problems:
            raise InvalidRecordError("Artifact instance", problems)
        create_text_exclusive(directory / "instance.json", json.dumps(instance, indent=2, sort_keys=True) + "\n")
        return self.get(run_id, artifact_id)

    def get(self, run_id: str, artifact_id: str) -> ArtifactRef:
        record = read_json_object(self._directory(run_id, artifact_id) / "instance.json", "Artifact instance record")
        problems = validate(record, load_schema("artifact-instance"))
        if problems:
            raise CorruptRecordError(f"Artifact instance '{artifact_id}' does not conform: " + "; ".join(problems))
        digest, validation = record["digest"], record["validation"]
        assert isinstance(digest, dict) and isinstance(validation, dict)
        return ArtifactRef(run_id, str(record["id"]), str(record["type"]), str(record["type_version"]), str(record["location"]), str(digest["value"]), str(validation["status"]))

    def resolve(self, ref: ArtifactRef) -> Path:
        content = self._directory(ref.run_id, ref.artifact_id) / "content"
        if not content.is_file():
            raise FileNotFoundError(f"Artifact instance '{ref.artifact_id}' is not stored")
        return content

    def verify(self, ref: ArtifactRef) -> bool:
        try:
            return sha256_of(self.resolve(ref)) == ref.sha256
        except FileNotFoundError:
            return False
