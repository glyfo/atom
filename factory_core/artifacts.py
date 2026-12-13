"""A store of immutable Artifact instances that all the Runs share, and the contract check of their content.

Layout under the root of the store:

  objects/<sha256>                       one read-only file for each distinct content of a file
  instances/<id>/instance.json           the record of one instance: type, version, origin, validation, digest
  instances/<id>/data/<name>             the content, as hard links to objects (a copy when the disk cannot link)

The same bytes are kept once, however many instances, Runs or directories hold them. An approved Artifact that carries a result
forward is a new record over the same objects, and a Run can start from the instances that another Run made.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Mapping
import uuid

from .definitions import ArtifactDefinition
from .ports import ArtifactRef
from .records import InvalidRecordError
from .safety import CorruptRecordError, _umask, read_json_object, validate_identifier
from .schema import load_schema, validate

CHUNK = 1024 * 1024
STALE_STAGING_SECONDS = 3600


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tree_files(directory: Path) -> list[Path]:
    """The regular files of a directory, in path order. A link is never followed and never counted."""
    return sorted((path for path in directory.rglob("*") if path.is_file() and not path.is_symlink()), key=lambda path: path.relative_to(directory).as_posix().encode("utf-8"))


def tree_digest(entries: list[tuple[str, str]]) -> str:
    """The digest of a directory: the SHA-256 of its sorted lines `<sha256>  <relative path>`."""
    lines = "".join(f"{digest}  {relative}\n" for relative, digest in sorted(entries, key=lambda item: item[0].encode("utf-8")))
    return hashlib.sha256(lines.encode("utf-8")).hexdigest()


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file, or of a directory by `tree_digest`."""
    if path.is_dir():
        return tree_digest([(item.relative_to(path).as_posix(), _file_digest(item)) for item in tree_files(path)])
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
    """The shared store. `verification` is 'remembered' to trust a file whose size, time and inode have not changed since this
    store hashed or stored it, and 'always' to hash every file at every check."""

    def __init__(self, root: Path, *, verification: str = "remembered") -> None:
        if verification not in ("remembered", "always"):
            raise ValueError("verification must be 'remembered' or 'always'")
        self.root, self.verification = root, verification
        self._known: dict[str, tuple[int, int, int, str]] = {}
        self._lock = threading.Lock()
        self._clean_staging()

    # -- paths -------------------------------------------------------------------------------------------------------

    @property
    def _objects(self) -> Path:
        return self.root / "objects"

    @property
    def _instances(self) -> Path:
        return self.root / "instances"

    def _instance_directory(self, artifact_id: str) -> Path:
        return self._instances / validate_identifier(artifact_id, "Artifact id")

    def _clean_staging(self) -> None:
        now = time.time()
        for directory in (self._objects, self._instances):
            if directory.is_dir():
                for path in directory.glob(".staging-*"):
                    if now - path.stat().st_mtime > STALE_STAGING_SECONDS:
                        shutil.rmtree(path, ignore_errors=True) if path.is_dir() else path.unlink(missing_ok=True)

    # -- remembering what was checked -----------------------------------------------------------------------------

    def _remember(self, path: Path, digest: str) -> None:
        stat = path.stat()
        with self._lock:
            self._known[str(path)] = (stat.st_size, stat.st_mtime_ns, stat.st_ino, digest)

    def _digest_of_file(self, path: Path) -> str:
        if self.verification == "remembered":
            stat = path.stat()
            with self._lock:
                known = self._known.get(str(path))
            if known is not None and known[:3] == (stat.st_size, stat.st_mtime_ns, stat.st_ino):
                return known[3]
        digest = _file_digest(path)
        self._remember(path, digest)
        return digest

    # -- storing content --------------------------------------------------------------------------------------------

    def _ingest_file(self, source: Path) -> str:
        """Copy a file into the objects while hashing it in the same pass, and return its digest. Content that is held already is kept once."""
        self._objects.mkdir(parents=True, exist_ok=True)
        temporary = self._objects / f".staging-{uuid.uuid4().hex}"
        digest = hashlib.sha256()
        try:
            with source.open("rb") as origin, temporary.open("wb") as target:
                for chunk in iter(lambda: origin.read(CHUNK), b""):
                    digest.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            value = digest.hexdigest()
            final = self._objects / value
            if final.exists():
                temporary.unlink()
            else:
                os.chmod(temporary, 0o444)
                os.replace(temporary, final)
            self._remember(final, value)
            return value
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    def _link(self, digest: str, target: Path) -> None:
        """Make `target` the same file as the object. When the disk cannot link, it is a copy that is read-only like the object."""
        target.parent.mkdir(parents=True, exist_ok=True)
        blob = self._objects / digest
        try:
            os.link(blob, target)
        except OSError:
            shutil.copyfile(blob, target)
            os.chmod(target, 0o444)
        self._remember(target, digest)

    def _publish(self, run_id: str, artifact_type: str, type_version: str, name: str, entries: list[tuple[str, str]] | str, digest: str,
                 wanted: dict[str, object]) -> ArtifactRef:
        """Build an instance in a staging directory and publish it with one rename, so that it exists whole or not at all.

        `entries` is a list of (relative path, object digest) for a directory, and an object digest for a file.
        """
        self._instances.mkdir(parents=True, exist_ok=True)
        for number in range(1, 1000):
            artifact_id = f"{artifact_type}-{digest[:16]}" + ("" if number == 1 else f"-{number}")
            directory = self._instance_directory(artifact_id)
            existing = self._record(artifact_id)
            if existing is not None:
                if all(existing.get(key) == value for key, value in wanted.items()):
                    return self.get(run_id, artifact_id)
                continue
            staging = self._instances / f".staging-{uuid.uuid4().hex}"
            try:
                data = staging / "data" / name
                if isinstance(entries, str):
                    self._link(entries, data)
                else:
                    for relative, object_digest in entries:
                        self._link(object_digest, data / relative)
                record = {"id": artifact_id, "location": f"instances/{artifact_id}/data/{name}", "digest": {"algorithm": "sha256", "value": digest}, **wanted}
                problems = validate(record, load_schema("artifact-instance"))
                if problems:
                    raise InvalidRecordError("Artifact instance", problems)
                (staging / "instance.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                try:
                    os.rename(staging, directory)
                    self._remember_published(directory / "data" / name, entries, digest)
                except OSError:
                    shutil.rmtree(staging, ignore_errors=True)
                    existing = self._record(artifact_id)
                    if existing is not None and all(existing.get(key) == value for key, value in wanted.items()):
                        return self.get(run_id, artifact_id)
                    continue
                return self.get(run_id, artifact_id)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("too many instances of the same content")

    def _remember_published(self, data: Path, entries: list[tuple[str, str]] | str, digest: str) -> None:
        """Remember the digests of the files of a published instance under their final paths, which the staging paths are not."""
        if isinstance(entries, str):
            self._remember(data, digest)
        else:
            for relative, object_digest in entries:
                self._remember(data / relative, object_digest)

    def put(self, run_id: str, artifact_type: str, type_version: str, source: Path, produced_by: Mapping[str, str], validation: str) -> ArtifactRef:
        validate_identifier(artifact_type, "Artifact type")
        name = _plain_name(source.name)
        wanted = {"type": artifact_type, "type_version": type_version, "produced_by": dict(produced_by), "validation": {"status": validation}}
        if source.is_dir():
            entries = [(item.relative_to(source).as_posix(), self._ingest_file(item)) for item in tree_files(source)]
            return self._publish(run_id, artifact_type, type_version, name, entries, tree_digest(entries), wanted)
        digest = self._ingest_file(source)
        return self._publish(run_id, artifact_type, type_version, name, digest, digest, wanted)

    def derive(self, ref: ArtifactRef, artifact_type: str, type_version: str, produced_by: Mapping[str, str], validation: str) -> ArtifactRef:
        """A new instance of other type and origin over the content of an existing one. No bytes are read or copied."""
        validate_identifier(artifact_type, "Artifact type")
        source = self.resolve(ref)
        wanted = {"type": artifact_type, "type_version": type_version, "produced_by": dict(produced_by), "validation": {"status": validation}}
        if source.is_dir():
            entries = [(item.relative_to(source).as_posix(), self._digest_of_file(item)) for item in tree_files(source)]
            return self._publish(ref.run_id, artifact_type, type_version, source.name, entries, ref.sha256, wanted)
        return self._publish(ref.run_id, artifact_type, type_version, source.name, ref.sha256, ref.sha256, wanted)

    # -- reading ----------------------------------------------------------------------------------------------------------

    def _record(self, artifact_id: str) -> dict[str, object] | None:
        try:
            return read_json_object(self._instance_directory(artifact_id) / "instance.json", "Artifact instance record")
        except FileNotFoundError:
            return None

    def record(self, artifact_id: str) -> dict[str, object]:
        """The record of an instance, as it is stored."""
        found = self._record(artifact_id)
        if found is None:
            raise FileNotFoundError(f"Unknown Artifact instance '{artifact_id}'")
        return found

    def get(self, run_id: str, artifact_id: str) -> ArtifactRef:
        validate_identifier(run_id, "Run id")
        record = self.record(artifact_id)
        problems = validate(record, load_schema("artifact-instance"))
        if problems:
            raise CorruptRecordError(f"Artifact instance '{artifact_id}' does not conform: " + "; ".join(problems))
        digest, validation, origin = record["digest"], record["validation"], record["produced_by"]
        assert isinstance(digest, dict) and isinstance(validation, dict) and isinstance(origin, dict)
        producer = str(origin.get("run", run_id))
        return ArtifactRef(producer, str(record["id"]), str(record["type"]), str(record["type_version"]), str(record["location"]), str(digest["value"]), str(validation["status"]))

    def resolve(self, ref: ArtifactRef) -> Path:
        parts = Path(ref.location).parts
        if len(parts) != 4 or parts[:2] != ("instances", ref.artifact_id) or parts[2] != "data":
            raise FileNotFoundError(f"Artifact instance '{ref.artifact_id}' has a location that is not in the store")
        content = self._instance_directory(ref.artifact_id) / "data" / _plain_name(parts[3])
        if not content.exists():
            raise FileNotFoundError(f"Artifact instance '{ref.artifact_id}' is not stored")
        return content

    def verify(self, ref: ArtifactRef) -> bool:
        try:
            content = self.resolve(ref)
            if content.is_dir():
                return tree_digest([(item.relative_to(content).as_posix(), self._digest_of_file(item)) for item in tree_files(content)]) == ref.sha256
            return self._digest_of_file(content) == ref.sha256
        except (FileNotFoundError, OSError):
            return False
