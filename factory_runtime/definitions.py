"""Read the local AI Factory definition repository without runtime coupling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


class DefinitionError(ValueError):
    """Raised when a local Factory definition cannot be used by Operations."""


def _scalar(value: str) -> object:
    if value in {"true", "false"}:
        return value == "true"
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.isdigit():
        return int(value)
    return value


def parse_definition_yaml(source: str) -> dict[str, object]:
    """Parse the deliberately restricted YAML dialect used by ai-factory."""
    tokens = [
        (len(line) - len(line.lstrip()), line.strip())
        for line in source.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]

    def parse_block(index: int, indent: int) -> tuple[object, int]:
        if index >= len(tokens) or tokens[index][0] < indent:
            return {}, index
        is_list = tokens[index][1].startswith("- ")
        value: object = [] if is_list else {}
        while index < len(tokens) and tokens[index][0] == indent:
            _, text = tokens[index]
            if is_list:
                if not text.startswith("- "):
                    raise DefinitionError("cannot mix mapping and list values")
                assert isinstance(value, list)
                value.append(_scalar(text[2:].strip()))
                index += 1
                continue
            if text.startswith("- ") or ":" not in text:
                raise DefinitionError(f"invalid mapping entry: {text}")
            key, raw = text.split(":", 1)
            assert isinstance(value, dict)
            if key in value:
                raise DefinitionError(f"duplicate definition key: {key}")
            if raw.strip():
                value[key] = _scalar(raw.strip())
                index += 1
            else:
                index += 1
                if index >= len(tokens) or tokens[index][0] <= indent:
                    value[key] = {}
                else:
                    value[key], index = parse_block(index, tokens[index][0])
        return value, index

    parsed, index = parse_block(0, 0)
    if index != len(tokens) or not isinstance(parsed, dict):
        raise DefinitionError("expected one YAML mapping")
    return parsed


@dataclass(frozen=True)
class FactoryDefinition:
    """One Factory declared by the definitions bundled with Atom."""

    id: str
    name: str
    version: str
    outputs: tuple[str, ...]
    lines: tuple[str, ...]


@dataclass(frozen=True)
class LineDefinition:
    factory: str
    id: str
    version: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    stages: tuple[str, ...]
    target_duration_seconds: int = 45


class DefinitionRepository:
    """Local read-only access to an ai-factory checkout."""

    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()

    def _load(self, path: Path) -> dict[str, object]:
        try:
            return parse_definition_yaml(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise DefinitionError(f"cannot read definition: {path}") from error

    @staticmethod
    def _strings(value: object, field: str, location: Path) -> tuple[str, ...]:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise DefinitionError(f"{location}: '{field}' must be a string list")
        return tuple(value)

    def factories(self) -> tuple[FactoryDefinition, ...]:
        """Return every locally shipped Factory, without a hard-coded catalog."""
        result: list[FactoryDefinition] = []
        for path in sorted((self.root / "factories").glob("*/factory.yaml")):
            data = self._load(path)
            factory_id = data.get("id")
            name = data.get("name")
            version = data.get("version")
            if not all(isinstance(value, str) and value for value in (factory_id, name, version)):
                raise DefinitionError(f"{path}: Factory requires nonempty id, name, and version")
            result.append(FactoryDefinition(
                id=factory_id,
                name=name,
                version=version,
                outputs=self._strings(data.get("outputs"), "outputs", path),
                lines=self._strings(data.get("lines"), "lines", path),
            ))
        return tuple(result)

    def factory(self, factory_id: str) -> FactoryDefinition:
        for factory in self.factories():
            if factory.id == factory_id:
                return factory
        raise DefinitionError(f"unknown Factory '{factory_id}'")

    def lines(self, factory_id: str) -> tuple[LineDefinition, ...]:
        factory = self.factory(factory_id)
        return tuple(self.load_line(factory_id, line_id) for line_id in factory.lines)

    def load_line(self, factory_id: str, line_id: str | None = None) -> LineDefinition:
        """Load a Line from its owning Factory.

        The one-argument form remains temporarily compatible with callers from
        the initial newsletter prototype. New callers must name both levels.
        """
        if line_id is None:
            line_id = factory_id
            matches = [factory.id for factory in self.factories() if line_id in factory.lines]
            if len(matches) != 1:
                raise DefinitionError(f"Line '{line_id}' must be resolved through one Factory")
            factory_id = matches[0]
        factory = self.factory(factory_id)
        if line_id not in factory.lines:
            raise DefinitionError(f"Factory '{factory_id}' does not declare Line '{line_id}'")
        path = self.root / "factories" / factory_id / "lines" / f"{line_id}.yaml"
        data = self._load(path)
        version = data.get("version")
        if data.get("id") != line_id or not isinstance(version, str):
            raise DefinitionError(f"{path}: invalid Line definition")
        # A Line in the Core format names its Artifacts input_artifacts and output_artifacts. The older names are read until
        # every Factory has moved, and the runtime core (factory_core) reads only the Core format.
        raw_duration = data.get("target_duration_seconds", "45")
        try:
            target_duration = int(raw_duration)
        except (TypeError, ValueError) as error:
            raise DefinitionError(f"{path}: target_duration_seconds must be from 30 through 60") from error
        if not 30 <= target_duration <= 60:
            raise DefinitionError(f"{path}: target_duration_seconds must be from 30 through 60")
        return LineDefinition(
            factory=factory_id,
            id=line_id,
            version=version,
            inputs=self._strings(data.get("input_artifacts", data.get("inputs")), "input_artifacts", path),
            outputs=self._strings(data.get("output_artifacts", data.get("outputs")), "output_artifacts", path),
            stages=self._strings(data.get("stages"), "stages", path),
            target_duration_seconds=target_duration,
        )

    def stage(self, stage_id: str, factory_id: str | None = None) -> dict[str, object]:
        paths = ((self.root / "factories" / factory_id / "stages").glob("*.yaml")
                 if factory_id else (self.root / "factories").glob("**/stages/*.yaml"))
        for path in sorted(paths):
            data = self._load(path)
            if data.get("id") == stage_id:
                return data
        raise DefinitionError(f"unknown Stage '{stage_id}'")

    def artifact_version(self, artifact_id: str) -> str:
        data = self.artifact(artifact_id)
        version = data.get("version")
        if not isinstance(version, str):
            raise DefinitionError(f"invalid Artifact definition '{artifact_id}'")
        return version

    def artifact(self, artifact_id: str) -> dict[str, object]:
        path = self.root / "artifacts" / artifact_id / "artifact.yaml"
        data = self._load(path)
        if data.get("id") != artifact_id:
            raise DefinitionError(f"invalid Artifact definition '{artifact_id}'")
        return data

    def validate_line(self, line: LineDefinition) -> None:
        for artifact in (*line.inputs, *line.outputs):
            self.artifact_version(artifact)
        for stage in line.stages:
            self.stage(stage, line.factory)
