"""Artifact copies, provenance records, and content digests for local Runs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from .contracts import ArtifactInstance, Run, ValidationStatus
from .definitions import DefinitionRepository
from .run_store import RunStore


class ArtifactContractError(ValueError):
    """An Artifact does not satisfy the contract declared by its definition."""


class ArtifactRegistry:
    def __init__(
        self,
        store: RunStore,
        factory_version: str = "0.1.0",
        *,
        definitions: DefinitionRepository | None = None,
    ) -> None:
        self.store = store
        self.factory_version = factory_version
        self.definitions = definitions

    def register_file(
        self,
        run: Run,
        artifact_type: str,
        type_version: str,
        stage: str,
        source: Path,
        *,
        validation_status: ValidationStatus = "passed",
    ) -> ArtifactInstance:
        if not source.is_file():
            raise FileNotFoundError(f"Artifact source is not a file: {source}")
        self._validate_file(artifact_type, source)
        artifact_id = f"{artifact_type}-{hashlib.sha256(source.read_bytes()).hexdigest()[:12]}"
        registry_stage = self._stage_folder(run, stage)
        stage_registry = self.store.runtime_dir(run.id) / "artifacts" / registry_stage
        destination_dir = stage_registry / artifact_id
        destination = destination_dir / source.name
        if destination_dir.exists():
            if not destination.is_file() or self._digest_file(destination) != self._digest_file(source):
                raise ArtifactContractError(f"Artifact ID collision for '{artifact_id}'")
        else:
            destination_dir.mkdir(parents=True)
            shutil.copy2(source, destination)
        return self._record(
            run, artifact_id, artifact_type, type_version, stage,
            destination.relative_to(self.store.run_dir(run.id)), self._digest_file(destination), validation_status,
            instance_path=stage_registry / f"{artifact_id}.instance.json",
        )

    def register_directory(
        self,
        run: Run,
        artifact_type: str,
        type_version: str,
        stage: str,
        source: Path,
        *,
        validation_status: ValidationStatus = "passed",
    ) -> ArtifactInstance:
        if not source.is_dir():
            raise FileNotFoundError(f"Artifact source is not a directory: {source}")
        self._validate_directory(artifact_type, source)
        artifact_id = f"{artifact_type}-{self._digest_directory(source)[:12]}"
        registry_stage = self._stage_folder(run, stage)
        stage_registry = self.store.runtime_dir(run.id) / "artifacts" / registry_stage
        destination = stage_registry / artifact_id
        if destination.exists():
            if not destination.is_dir() or self._digest_directory(destination) != self._digest_directory(source):
                raise ArtifactContractError(f"Artifact ID collision for '{artifact_id}'")
        else:
            shutil.copytree(source, destination)
        return self._record(
            run, artifact_id, artifact_type, type_version, stage,
            destination.relative_to(self.store.run_dir(run.id)), self._digest_directory(destination), validation_status,
            instance_path=stage_registry / f"{artifact_id}.instance.json",
        )

    def resolve(self, run_id: str, artifact_type: str) -> ArtifactInstance:
        instances = self._instances(run_id)
        matches = [item for item in instances if item.get("type") == artifact_type]
        if not matches:
            raise FileNotFoundError(f"No '{artifact_type}' Artifact for Run '{run_id}'")
        return self._from_dict(matches[-1])

    def _record(
        self,
        run: Run,
        artifact_id: str,
        artifact_type: str,
        type_version: str,
        stage: str,
        location: Path,
        digest: str,
        validation_status: ValidationStatus,
        *,
        instance_path: Path,
    ) -> ArtifactInstance:
        instance = ArtifactInstance.create(
            artifact_id=artifact_id,
            artifact_type=artifact_type,
            type_version=type_version,
            location=location.as_posix(),
            factory_version=self.factory_version,
            line=run.line,
            stage=stage,
            run=run.id,
            sha256=digest,
            status=validation_status,
        )
        self.store._write_json(instance_path, instance.to_dict())
        self._write_registry_guide(run)
        return instance

    def _stage_folder(self, run: Run, stage: str) -> str:
        """Group canonical Artifact bytes under their producing Stage in Finder."""
        if stage in {"input", "inputs"}:
            return "00-inputs"
        order = 0
        if self.definitions is not None:
            line = self.definitions.load_line(run.factory, run.line)
            if stage in line.stages:
                order = line.stages.index(stage) + 1
        slug = stage.strip().lower().replace(".", "-").replace("_", "-")
        return f"{order:02d}-{slug}"

    def _write_registry_guide(self, run: Run) -> None:
        registry = self.store.runtime_dir(run.id) / "artifacts"
        registry.mkdir(parents=True, exist_ok=True)
        stages: list[str] = []
        if self.definitions is not None:
            stages = [self._stage_folder(run, stage) for stage in self.definitions.load_line(run.factory, run.line).stages]
        lines = [
            "# Canonical Run Artifacts", "",
            "Artifacts are immutable and grouped by the Stage that produced them.",
            "For review, open the numbered Stage folders in `../../stages/`; the Run trace is `../../trace.json`.",
            "", "## Producer Stages", "", "- [00-inputs](00-inputs/)",
        ]
        lines.extend(f"- [{stage}]({stage}/)" for stage in stages)
        lines.append("")
        (registry / "README.md").write_text("\n".join(lines), encoding="utf-8")

    def _contract(self, artifact_type: str) -> tuple[str, dict[str, object]] | None:
        if self.definitions is None:
            return None
        definition = self.definitions.artifact(artifact_type)
        artifact_format = definition.get("format")
        contract = definition.get("contract")
        if not isinstance(artifact_format, str) or not isinstance(contract, dict):
            raise ArtifactContractError(f"Artifact '{artifact_type}' has an invalid definition contract")
        return artifact_format, contract

    def _validate_file(self, artifact_type: str, source: Path) -> None:
        declared = self._contract(artifact_type)
        if declared is None:
            return
        artifact_format, contract = declared
        if artifact_format != "json":
            # Binary and text formats require their producer to validate the media
            # properties. Their immutable digest is still retained by this registry.
            return
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ArtifactContractError(f"Artifact '{artifact_type}' must be valid JSON: {source}") from error
        self._validate_json_contract(artifact_type, payload, contract)

    def _validate_directory(self, artifact_type: str, source: Path) -> None:
        declared = self._contract(artifact_type)
        if declared is None:
            return
        artifact_format, contract = declared
        if artifact_format != "directory":
            raise ArtifactContractError(
                f"Artifact '{artifact_type}' declares format '{artifact_format}', not a directory"
            )
        required = contract.get("required_fields", [])
        if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
            raise ArtifactContractError(f"Artifact '{artifact_type}' has invalid required_fields")
        missing = [name for name in required if not (source / name).exists()]
        if missing:
            raise ArtifactContractError(f"Artifact '{artifact_type}' directory is missing required entries: {missing}")

    @staticmethod
    def _validate_json_contract(artifact_type: str, payload: object, contract: dict[str, object]) -> None:
        if not isinstance(payload, dict):
            raise ArtifactContractError(f"Artifact '{artifact_type}' JSON payload must be an object")
        required = contract.get("required_fields", [])
        if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
            raise ArtifactContractError(f"Artifact '{artifact_type}' has invalid required_fields")
        missing = [name for name in required if name not in payload]
        if missing:
            raise ArtifactContractError(f"Artifact '{artifact_type}' JSON payload is missing required fields: {missing}")

    def _instances(self, run_id: str) -> list[dict[str, object]]:
        directory = self.store.runtime_dir(run_id) / "artifacts"
        if not directory.is_dir():
            raise FileNotFoundError(f"Unknown Run '{run_id}'")
        result: list[dict[str, object]] = []
        # Artifact IDs are content-addressed and therefore do not preserve
        # revision order. Use the instance record's creation time so resolve()
        # returns the newest immutable revision of a given artifact type.
        paths = sorted(
            directory.rglob("*.instance.json"),
            key=lambda path: (path.stat().st_mtime_ns, path.name),
        )
        for path in paths:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                result.append(value)
        return result

    @staticmethod
    def _from_dict(value: dict[str, object]) -> ArtifactInstance:
        produced_by = value.get("produced_by")
        validation = value.get("validation")
        if not isinstance(produced_by, dict) or not isinstance(validation, dict):
            raise ValueError("Invalid Artifact instance record")
        return ArtifactInstance(
            id=str(value["id"]), type=str(value["type"]), type_version=str(value["type_version"]),
            location=str(value["location"]), produced_by={str(key): str(item) for key, item in produced_by.items()},
            validation={"status": str(validation["status"])}, sha256=str(value["sha256"]),
        )

    @staticmethod
    def _digest_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @classmethod
    def _digest_directory(cls, path: Path) -> str:
        digest = hashlib.sha256()
        for item in sorted(path.rglob("*")):
            if item.is_file():
                digest.update(item.relative_to(path).as_posix().encode("utf-8"))
                digest.update(b"\0")
                digest.update(cls._digest_file(item).encode("ascii"))
                digest.update(b"\0")
        return digest.hexdigest()
