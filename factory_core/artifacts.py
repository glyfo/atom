"""A filesystem store of immutable Artifact instances and the contract check of their content."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Mapping

from .definitions import ArtifactDefinition
from .ports import ArtifactRef
from .records import InvalidRecordError
from .safety import CorruptRecordError, _umask, create_text_exclusive, read_json_object, validate_identifier
from .schema import load_schema, validate


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_files(directory: Path) -> list[Path]:
    """The regular files of a directory, in path order. A link is never followed and never counted."""
    return sorted((path for path in directory.rglob("*") if path.is_file() and not path.is_symlink()), key=lambda path: path.relative_to(directory).as_posix().encode("utf-8"))


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file, or of a directory: the SHA-256 of its sorted lines `<sha256>  <relative path>`."""
    if path.is_dir():
        lines = "".join(f"{_file_digest(item)}  {item.relative_to(path).as_posix()}\n" for item in tree_files(path))
        return hashlib.sha256(lines.encode("utf-8")).hexdigest()
    return _file_digest(path)


def contract_problems(definition: ArtifactDefinition, content: Path) -> list[str]:
    """Check content against the contract of its Artifact.

    A JSON Artifact must be an object with its required fields, and a directory Artifact must hold the files its contract
    lists. Any other format must exist and not be empty.
    """
    if definition.format == "directory":
        if not content.is_dir() or not tree_files(content):
            return ["the directory is missing or empty"]
        return [f"missing required file '{name}'" for name in definition.required_fields if not (content / name).is_file()]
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


def _plain_name(name: str) -> str:
    """The name a stored file keeps: one path segment, so that a Skill that depends on a name or an extension still works."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise InvalidRecordError("Artifact content", [f"'{name}' is not a plain file name"])
    return name


class FileArtifactStore:
    """Layout: <root>/<run>/artifacts/<id>/{instance.json,data/<name>}. The id is the type and the start of the digest.

    The content keeps the name of the file or directory that was stored, because the Skills that use it may depend on it.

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
        name = _plain_name(source.name)
        wanted = {"type": artifact_type, "type_version": type_version, "produced_by": dict(produced_by), "validation": {"status": validation}}
        for number in range(1, 1000):
            artifact_id = f"{artifact_type}-{digest[:16]}" + ("" if number == 1 else f"-{number}")
            directory = self._directory(run_id, artifact_id)
            existing = self._existing(directory)
            if existing is None:
                try:
                    return self._create(run_id, artifact_id, directory, source, digest, wanted, name)
                except FileExistsError:
                    existing = self._existing(directory)  # another writer took this id between the check and the write
            if existing is not None and all(existing.get(key) == value for key, value in wanted.items()):
                return self.get(run_id, artifact_id)
        raise RuntimeError("too many instances of the same content")

    @staticmethod
    def _existing(directory: Path) -> dict[str, object] | None:
        try:
            return read_json_object(directory / "instance.json", "Artifact instance record")
        except FileNotFoundError:
            return None

    def _create(self, run_id: str, artifact_id: str, directory: Path, source: Path, digest: str, wanted: dict[str, object], name: str) -> ArtifactRef:
        (directory / "data").mkdir(parents=True, exist_ok=True)
        content = directory / "data" / name
        if not content.exists() or sha256_of(content) != digest:  # a leftover from an interrupted write is never adopted unchecked
            self._copy_durably(source, content)
        instance = {"id": artifact_id, "location": f"artifacts/{artifact_id}/data/{name}", "digest": {"algorithm": "sha256", "value": digest}, **wanted}
        problems = validate(instance, load_schema("artifact-instance"))
        if problems:
            raise InvalidRecordError("Artifact instance", problems)
        create_text_exclusive(directory / "instance.json", json.dumps(instance, indent=2, sort_keys=True) + "\n")
        return self.get(run_id, artifact_id)

    @staticmethod
    def _copy_durably(source: Path, target: Path) -> None:
        if source.is_dir():
            staging = Path(tempfile.mkdtemp(dir=target.parent, prefix=".content.", suffix=".tmp"))
            try:
                for item in tree_files(source):
                    destination = staging / item.relative_to(source)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(item, destination)
                if target.exists():
                    shutil.rmtree(target) if target.is_dir() else target.unlink()
                os.replace(staging, target)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            return
        descriptor, temporary = tempfile.mkstemp(dir=target.parent, prefix=".content.", suffix=".tmp")
        try:
            with os.fdopen(descriptor, "wb") as handle, source.open("rb") as origin:
                shutil.copyfileobj(origin, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o666 & ~_umask())
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def get(self, run_id: str, artifact_id: str) -> ArtifactRef:
        record = read_json_object(self._directory(run_id, artifact_id) / "instance.json", "Artifact instance record")
        problems = validate(record, load_schema("artifact-instance"))
        if problems:
            raise CorruptRecordError(f"Artifact instance '{artifact_id}' does not conform: " + "; ".join(problems))
        digest, validation = record["digest"], record["validation"]
        assert isinstance(digest, dict) and isinstance(validation, dict)
        return ArtifactRef(run_id, str(record["id"]), str(record["type"]), str(record["type_version"]), str(record["location"]), str(digest["value"]), str(validation["status"]))

    def resolve(self, ref: ArtifactRef) -> Path:
        parts = Path(ref.location).parts
        if len(parts) != 4 or parts[:2] != ("artifacts", ref.artifact_id) or parts[2] != "data":
            raise FileNotFoundError(f"Artifact instance '{ref.artifact_id}' has a location that is not in the store")
        content = self._directory(ref.run_id, ref.artifact_id) / "data" / _plain_name(parts[3])
        if not content.exists():
            raise FileNotFoundError(f"Artifact instance '{ref.artifact_id}' is not stored")
        return content

    def verify(self, ref: ArtifactRef) -> bool:
        try:
            return sha256_of(self.resolve(ref)) == ref.sha256
        except FileNotFoundError:
            return False
