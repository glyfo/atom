#!/usr/bin/env python3
"""Validate AI Factory definitions and their production graph."""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def parse_scalar(value: str) -> object:
    if value in {"true", "false"}:
        return value == "true"
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.isdigit():
        return int(value)
    return value


def parse_yaml(source: str) -> dict[str, object]:
    """Parse mappings, string scalars, and indented string lists."""
    tokens = [(len(line) - len(line.lstrip()), line.strip()) for line in source.splitlines() if line.strip() and not line.lstrip().startswith("#")]

    def parse_block(index: int, indent: int) -> tuple[object, int]:
        if index >= len(tokens) or tokens[index][0] < indent:
            return {}, index
        is_list = tokens[index][1].startswith("- ")
        result: object = [] if is_list else {}
        while index < len(tokens) and tokens[index][0] == indent:
            _, content = tokens[index]
            if is_list:
                if not content.startswith("- "):
                    raise ValueError("cannot mix list and mapping entries")
                assert isinstance(result, list)
                result.append(parse_scalar(content[2:].strip()))
                index += 1
                continue
            if content.startswith("- ") or ":" not in content:
                raise ValueError(f"invalid mapping entry '{content}'")
            key, value = content.split(":", 1)
            assert isinstance(result, dict)
            if key in result:
                raise ValueError(f"duplicate key '{key}'")
            if value.strip():
                result[key] = parse_scalar(value.strip())
                index += 1
                continue
            index += 1
            if index >= len(tokens) or tokens[index][0] <= indent:
                result[key] = {}
            else:
                result[key], index = parse_block(index, tokens[index][0])
        return result, index

    document, next_index = parse_block(0, 0)
    if next_index != len(tokens) or not isinstance(document, dict):
        raise ValueError("expected a single YAML mapping")
    return document


def relative(path: Path, root: Path) -> str:
    return str(path.relative_to(root))


def load_yaml_files(root: Path, pattern: str, errors: list[str]) -> list[tuple[Path, dict[str, object]]]:
    definitions: list[tuple[Path, dict[str, object]]] = []
    for path in sorted(root.glob(pattern)):
        try:
            data = parse_yaml(path.read_text(encoding="utf-8"))
        except ValueError as error:
            errors.append(f"{relative(path, root)}: {error}")
            continue
        definitions.append((path, data))
    return definitions


def validate_value(value: object, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    types = {"string": str, "array": list, "object": dict}
    expected_type = schema.get("type")
    if expected_type in types and not isinstance(value, types[expected_type]):
        errors.append(f"{location}: expected {expected_type}")
        return
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{location}: must not be empty")
        pattern = schema.get("pattern")
        if pattern and not re.fullmatch(pattern, value):
            errors.append(f"{location}: does not match required pattern")
        if "enum" in schema and value not in schema["enum"]:
            errors.append(f"{location}: unsupported value '{value}'")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{location}: must contain at least {schema['minItems']} item(s)")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                validate_value(item, schema["items"], f"{location}[{index}]", errors)
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{location}: missing required field '{key}'")
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append(f"{location}: unsupported field '{key}'")
        for key, item_schema in properties.items():
            if key in value and isinstance(item_schema, dict):
                validate_value(value[key], item_schema, f"{location}.{key}", errors)


def validate_shapes(root: Path, definitions: list[tuple[Path, dict[str, object]]], name: str, errors: list[str]) -> None:
    schema = json.loads((root / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
    for path, definition in definitions:
        validate_value(definition, schema, relative(path, root), errors)


def definition_map(definitions: list[tuple[Path, dict[str, object]]], root: Path, errors: list[str]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for path, definition in definitions:
        identifier = definition.get("id")
        if not isinstance(identifier, str):
            continue
        if identifier in result:
            errors.append(f"{relative(path, root)}: duplicate ID '{identifier}'")
        else:
            result[identifier] = definition
    return result


def strings(definition: dict[str, object], field: str) -> list[str]:
    value = definition.get(field)
    return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else []


def check_references(values: list[str], available: set[str], kind: str, location: str, errors: list[str]) -> None:
    for value in values:
        if value not in available:
            errors.append(f"{location}: unknown {kind} '{value}'")


def has_cycle(stage_ids: list[str], stages: dict[str, dict[str, object]]) -> bool:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(stage_id: str) -> bool:
        if stage_id in visiting:
            return True
        if stage_id in visited:
            return False
        visiting.add(stage_id)
        for dependency in strings(stages[stage_id], "depends_on"):
            if dependency in stages and visit(dependency):
                return True
        visiting.remove(stage_id)
        visited.add(stage_id)
        return False

    return any(stage_id in stages and visit(stage_id) for stage_id in stage_ids)


def upstream_stage_ids(stage_id: str, stages: dict[str, dict[str, object]]) -> set[str]:
    """Return every transitive dependency of a Stage in one Line."""
    upstream: set[str] = set()

    def visit(current_stage_id: str) -> None:
        for dependency in strings(stages[current_stage_id], "depends_on"):
            if dependency not in stages or dependency in upstream:
                continue
            upstream.add(dependency)
            visit(dependency)

    visit(stage_id)
    return upstream


# Factories that are written in the Core format. They are validated by the runtime core with the rules of Core, and the
# checks below, which are written for the older format, skip them.
CORE_FORMAT_FACTORIES = ("brand",)


def core_format_problems(root: Path) -> list[str]:
    """Validate every Line of the Factories written in the Core format with the loader of the runtime core."""
    lines = [(factory, path) for factory in CORE_FORMAT_FACTORIES for path in sorted((root / "factories" / factory / "lines").glob("*.yaml"))]
    if not lines:
        return []
    sys.path.insert(0, str(ROOT))
    from factory_core.definitions import DefinitionError, load_definitions

    problems: list[str] = []
    for factory, path in lines:
        try:
            load_definitions(root, factory, path.stem)
        except DefinitionError as error:
            problems.extend(f"Factory '{factory}', Line '{path.stem}': {problem}" for problem in error.problems)
    return problems


def validate(root: Path = ROOT) -> list[str]:
    """Return repository invariant violations for *root*."""
    errors: list[str] = []
    artifacts = load_yaml_files(root, "artifacts/**/artifact.yaml", errors)
    skills = load_yaml_files(root, "skills/**/skill.yaml", errors)
    migrated = tuple(root / "factories" / name for name in CORE_FORMAT_FACTORIES)
    factories = [item for item in load_yaml_files(root, "factories/**/factory.yaml", errors) if item[0].parent not in migrated]
    lines = [item for item in load_yaml_files(root, "factories/**/lines/*.yaml", errors) if item[0].parent.parent not in migrated]
    stages = [item for item in load_yaml_files(root, "factories/**/stages/*.yaml", errors) if item[0].parent.parent not in migrated]
    for definitions, schema in ((artifacts, "artifact"), (skills, "skill"), (factories, "factory"), (lines, "line"), (stages, "stage")):
        validate_shapes(root, definitions, schema, errors)

    artifact_map = definition_map(artifacts, root, errors)
    skill_map = definition_map(skills, root, errors)
    factory_map = definition_map(factories, root, errors)
    line_map = definition_map(lines, root, errors)
    stage_map = definition_map(stages, root, errors)
    artifact_ids, skill_ids = set(artifact_map), set(skill_map)
    if not factory_map:
        errors.append("No Factory definitions found")

    for factory_id, factory in factory_map.items():
        location = f"Factory '{factory_id}'"
        outputs, factory_lines = strings(factory, "outputs"), strings(factory, "lines")
        check_references(outputs, artifact_ids, "Artifact", location, errors)
        check_references(factory_lines, set(line_map), "Line", location, errors)
        for line_id in factory_lines:
            if line_id in line_map:
                for output in strings(line_map[line_id], "outputs"):
                    if output not in outputs:
                        errors.append(f"{location}: Line '{line_id}' produces undeclared Artifact '{output}'")

    for line_id, line in line_map.items():
        location, line_stages = f"Line '{line_id}'", strings(line, "stages")
        check_references(strings(line, "inputs"), artifact_ids, "Artifact", location, errors)
        check_references(strings(line, "outputs"), artifact_ids, "Artifact", location, errors)
        check_references(line_stages, set(stage_map), "Stage", location, errors)
        produced: set[str] = set()
        known_stages = set(line_stages)
        for stage_id in line_stages:
            stage = stage_map.get(stage_id)
            if stage is None:
                continue
            produced.update(strings(stage, "outputs"))
            for dependency in strings(stage, "depends_on"):
                if dependency not in known_stages:
                    errors.append(f"{location}: unknown Stage dependency '{dependency}'")
        for output in strings(line, "outputs"):
            if output not in produced:
                errors.append(f"{location}: no Stage produces output Artifact '{output}'")
        line_stage_map = {stage_id: stage_map[stage_id] for stage_id in line_stages if stage_id in stage_map}
        if has_cycle(line_stages, line_stage_map):
            errors.append(f"{location}: Stage dependencies contain a cycle")
        line_inputs = set(strings(line, "inputs"))
        for stage_id, stage in line_stage_map.items():
            upstream_outputs = {
                artifact_id
                for upstream_stage_id in upstream_stage_ids(stage_id, line_stage_map)
                for artifact_id in strings(line_stage_map[upstream_stage_id], "outputs")
            }
            available_inputs = line_inputs | upstream_outputs
            for artifact_id in strings(stage, "inputs"):
                if artifact_id not in available_inputs:
                    errors.append(
                        f"{location}: Stage '{stage_id}' input Artifact '{artifact_id}' "
                        "has no Line input or upstream producer"
                    )

    for stage_id, stage in stage_map.items():
        location = f"Stage '{stage_id}'"
        check_references(strings(stage, "inputs"), artifact_ids, "Artifact", location, errors)
        check_references(strings(stage, "outputs"), artifact_ids, "Artifact", location, errors)
        check_references(strings(stage, "skills"), skill_ids, "Skill", location, errors)
    for path, skill in skills:
        implementation = skill.get("implementation")
        if not isinstance(implementation, dict):
            continue
        entrypoint = implementation.get("entrypoint")
        if isinstance(entrypoint, str) and not entrypoint.startswith("atom skill ") and not (path.parent / entrypoint).is_file():
            errors.append(f"{relative(path, root)}: missing implementation entrypoint '{entrypoint}'")
    errors.extend(core_format_problems(root))
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("Definition validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("Definition validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
