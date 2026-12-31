"""Load, validate and snapshot Factory definitions written in the Core format.

Layout under a root: factories/<factory>/{factory.yaml,lines/*.yaml,stages/*.yaml}, skills/<group>/<skill>/skill.yaml
and artifacts/<artifact>/artifact.yaml.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

from . import yamlsubset
from .safety import validate_identifier
from .schema import load_schema, validate


class DefinitionError(ValueError):
    """The definitions are not valid. `problems` lists every one that was found."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("Invalid definitions: " + "; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class ArtifactDefinition:
    id: str
    version: str
    format: str
    required_fields: tuple[str, ...]
    raw: dict[str, object]
    schema: dict[str, object] | None = None
    from_decision: dict[str, str] = field(default_factory=dict)  # field of the content -> what of the decision fills it


@dataclass(frozen=True)
class SkillDefinition:
    id: str
    version: str
    kind: str
    entrypoint: str
    instructions: str
    raw: dict[str, object]
    directory: Path
    resources: tuple[tuple[str, str], ...] = ()  # (path inside the Skill directory, SHA-256) of its examples and references


@dataclass(frozen=True)
class StageDefinition:
    id: str
    version: str
    objective: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    mode: str
    executor: str
    skills: tuple[str, ...]
    acceptance: dict[str, str]
    raw: dict[str, object]


@dataclass(frozen=True)
class LineDefinition:
    id: str
    version: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    stages: tuple[str, ...]
    raw: dict[str, object]


@dataclass(frozen=True)
class Snapshot:
    """The definitions one Run uses. Its digest is recorded in the Run so that a change during the Run is detected."""

    factory_id: str
    factory_version: str
    line: LineDefinition
    stages: dict[str, StageDefinition]
    skills: dict[str, SkillDefinition]
    artifacts: dict[str, ArtifactDefinition]
    digest: str


def _strings(value: object) -> tuple[str, ...]:
    return tuple(item for item in value if isinstance(item, str)) if isinstance(value, list) else ()


def _read(path: Path, schema: str | None, problems: list[str], name: str | None = None) -> dict[str, object] | None:
    """Read one definition. When `name` is given, the id inside the file must equal it (the name of the file or its directory)."""
    try:
        value = yamlsubset.parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yamlsubset.DefinitionSyntaxError) as error:
        problems.append(f"{path.name}: {error}")
        return None
    if schema is not None:
        problems.extend(f"{path.name}: {problem}" for problem in validate(value, load_schema(schema)))
    if name is not None and value.get("id") != name:
        problems.append(f"{path.name}: the id '{value.get('id')}' is not '{name}', the name it is stored under")
    return value


def _default_executor(execution: dict[str, object]) -> str:
    executor = execution.get("executor")
    if isinstance(executor, str):
        return executor
    return "logic" if execution.get("mode") == "deterministic" else "agent"


def _stage(raw: dict[str, object]) -> StageDefinition:
    execution = raw["execution"] if isinstance(raw.get("execution"), dict) else {}
    acceptance = raw["acceptance"] if isinstance(raw.get("acceptance"), dict) else {}
    return StageDefinition(
        id=str(raw["id"]), version=str(raw["version"]), objective=str(raw["objective"]), inputs=_strings(raw.get("input_artifacts")),
        outputs=_strings(raw.get("output_artifacts")), mode=str(execution.get("mode", "")), executor=_default_executor(execution),  # type: ignore[arg-type]
        skills=_strings(raw.get("skills")), acceptance={str(k): str(v) for k, v in acceptance.items()}, raw=raw,  # type: ignore[union-attr]
    )


def _artifact(raw: dict[str, object], schema: dict[str, object] | None = None) -> ArtifactDefinition:
    contract = raw.get("contract")
    required = _strings(contract.get("required_fields")) if isinstance(contract, dict) else ()
    filled = contract.get("from_decision") if isinstance(contract, dict) else None
    from_decision = {str(k): str(v) for k, v in filled.items()} if isinstance(filled, dict) else {}
    return ArtifactDefinition(str(raw["id"]), str(raw["version"]), str(raw["format"]), required, raw, schema, from_decision)


def _artifact_schema(path: Path, problems: list[str]) -> dict[str, object] | None:
    """The optional schema.json next to artifact.yaml: the shape of the content, which the producer is told."""
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        problems.append(f"Artifact '{path.parent.name}': schema.json is not valid JSON: {error}")
        return None
    if not isinstance(value, dict):
        problems.append(f"Artifact '{path.parent.name}': schema.json must be an object")
        return None
    return value


DECISION_VALUES = ("decision", "role", "reason")


def _kind_problems(raw: dict[str, object]) -> list[str]:
    """`kind` and `subject` go together, and the subject is a required field of the content (DEF-053)."""
    if "kind" not in raw and "subject" not in raw:
        return []
    contract = raw.get("contract")
    required = _strings(contract.get("required_fields")) if isinstance(contract, dict) else ()
    if "kind" not in raw or "subject" not in raw or raw["subject"] not in required:
        return [f"Artifact '{raw.get('id')}': kind and subject go together, and the subject is in contract.required_fields"]
    return []


def _from_decision_problems(raw: dict[str, object]) -> list[str]:
    """`contract.from_decision` names the fields of a JSON content that the decision of a person fills."""
    contract = raw.get("contract")
    filled = contract.get("from_decision") if isinstance(contract, dict) else None
    if filled is None:
        return []
    if raw.get("format") != "json" or not isinstance(filled, dict) or any(str(value) not in DECISION_VALUES for value in filled.values()):
        return [f"Artifact '{raw.get('id')}': from_decision maps fields of a JSON content to " + ", ".join(DECISION_VALUES)]
    return []


def _skill_resources(raw: dict[str, object], directory: Path, problems: list[str]) -> tuple[tuple[str, str], ...]:
    """The files of examples/ and references/. A file that points outside the Skill directory is a problem."""
    found: list[tuple[str, str]] = []
    for folder in ("examples", "references"):
        for path in sorted((directory / folder).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.name.startswith("."):
                continue
            if directory.resolve() not in path.resolve().parents:
                problems.append(f"Skill '{raw.get('id')}': '{path.name}' leaves the Skill directory")
                continue
            found.append((path.relative_to(directory).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()))
    return tuple(found)


def _skill(raw: dict[str, object], directory: Path, problems: list[str]) -> SkillDefinition:
    implementation = raw["implementation"] if isinstance(raw.get("implementation"), dict) else {}
    entrypoint = str(implementation.get("entrypoint", ""))  # type: ignore[union-attr]
    target = (directory / entrypoint).resolve() if entrypoint else directory
    if entrypoint and directory.resolve() not in target.parents:
        problems.append(f"Skill '{raw.get('id')}': the entrypoint leaves the Skill directory")
        target = directory
    instructions = target.read_text(encoding="utf-8") if entrypoint and target.is_file() and target.suffix == ".md" else ""
    return SkillDefinition(str(raw["id"]), str(raw["version"]), str(implementation.get("type", "")), entrypoint, instructions, raw, directory, _skill_resources(raw, directory, problems))  # type: ignore[union-attr]


def _check_graph(line: LineDefinition, stages: dict[str, StageDefinition], factory_outputs: tuple[str, ...], problems: list[str]) -> None:
    producers: dict[str, list[str]] = {}
    for stage_id in line.stages:
        for artifact in stages[stage_id].outputs:
            producers.setdefault(artifact, []).append(stage_id)
    for stage_id in line.stages:
        for artifact in stages[stage_id].inputs:
            providers = [source for source in producers.get(artifact, []) if source != stage_id] + (["line"] if artifact in line.inputs else [])
            if not providers:
                problems.append(f"Stage '{stage_id}' input '{artifact}' has no provider")
            elif len(providers) > 1:
                problems.append(f"Stage '{stage_id}' input '{artifact}' has more than one provider")
    consumed = {artifact for stage_id in line.stages for artifact in stages[stage_id].inputs}
    problems.extend(f"Line input '{artifact}' is not consumed by any Stage" for artifact in line.inputs if artifact not in consumed)
    for artifact in line.outputs:
        if artifact not in producers:
            problems.append(f"no Stage produces Line output '{artifact}'")
    undeclared = [artifact for artifact in line.outputs if artifact not in factory_outputs]
    problems.extend(f"Line '{line.id}' produces the Artifact '{artifact}', which its Factory does not declare" for artifact in undeclared)
    ordered: list[str] = []
    for _ in line.stages:
        for stage_id in line.stages:
            wanted = [a for a in stages[stage_id].inputs if a not in line.inputs]
            if stage_id not in ordered and all(any(p in ordered for p in producers[a]) for a in wanted if a in producers):
                ordered.append(stage_id)
    if len(ordered) != len(line.stages):
        problems.append(f"Line '{line.id}': the Stage dependencies contain a cycle")


def load_definitions(root: Path, factory_id: str, line_id: str) -> Snapshot:
    """Load one Line of one Factory with everything it uses, validate it, and return its snapshot."""
    validate_identifier(factory_id, "Factory id")
    validate_identifier(line_id, "Line id")
    problems: list[str] = []
    base = root / "factories" / factory_id
    factory_raw = _read(base / "factory.yaml", "factory", problems)
    line_raw = _read(base / "lines" / f"{line_id}.yaml", "line", problems)
    if factory_raw is None or line_raw is None or problems:
        raise DefinitionError(problems or ["Factory or Line not found"])
    if factory_raw.get("id") != factory_id or line_raw.get("id") != line_id:
        raise DefinitionError(["the id inside the Factory or Line file is not the name it is stored under"])
    line = LineDefinition(str(line_raw["id"]), str(line_raw["version"]), _strings(line_raw["input_artifacts"]), _strings(line_raw["output_artifacts"]), _strings(line_raw["stages"]), line_raw)
    stages: dict[str, StageDefinition] = {}
    for stage_id in line.stages:
        if not _safe(stage_id, "Stage id", problems):
            continue
        raw = _read(base / "stages" / f"{stage_id}.yaml", "stage", problems, stage_id)
        if raw is not None:
            stages[stage_id] = _stage(raw)
    skills = _load_skills(root, stages, problems)
    artifacts = _load_artifacts(root, line, stages, problems)
    if problems:
        raise DefinitionError(problems)
    _check_graph(line, stages, _strings(factory_raw.get("outputs")), problems)
    for stage in stages.values():
        problems.extend(_stage_problems(stage, skills))
    if problems:
        raise DefinitionError(problems)
    payload = {"factory": factory_raw, "line": line_raw, "stages": {k: v.raw for k, v in sorted(stages.items())},
               "skills": {k: [v.raw, v.instructions] for k, v in sorted(skills.items())}, "artifacts": {k: v.raw for k, v in sorted(artifacts.items())}}
    # Added only when present, so that a set without them keeps the digest it had.
    schemas = {k: v.schema for k, v in sorted(artifacts.items()) if v.schema is not None}
    resources = {k: v.resources for k, v in sorted(skills.items()) if v.resources}
    payload.update({key: value for key, value in (("schemas", schemas), ("resources", resources)) if value})
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return Snapshot(str(factory_raw["id"]), str(factory_raw["version"]), line, stages, skills, artifacts, digest)


def _safe(value: object, kind: str, problems: list[str]) -> bool:
    try:
        validate_identifier(value, kind)
    except ValueError as error:
        problems.append(str(error))
        return False
    return True


def _load_skills(root: Path, stages: dict[str, StageDefinition], problems: list[str]) -> dict[str, SkillDefinition]:
    """Load the Skills that the Stages name, each from skills/<group>/<id>/skill.yaml. Other Skills are not read."""
    found: dict[str, SkillDefinition] = {}
    for skill_id in sorted({skill for stage in stages.values() for skill in stage.skills}):
        if not _safe(skill_id, "Skill id", problems):
            continue
        matches = sorted((root / "skills").glob(f"*/{skill_id}/skill.yaml"))
        if not matches:
            problems.append(f"unknown Skill '{skill_id}'")
        elif len(matches) > 1:
            problems.append(f"Skill '{skill_id}' is defined in more than one group")
        else:
            raw = _read(matches[0], "skill", problems, skill_id)
            if raw is not None:
                found[skill_id] = _skill(raw, matches[0].parent, problems)
    return found


def _load_artifacts(root: Path, line: LineDefinition, stages: dict[str, StageDefinition], problems: list[str]) -> dict[str, ArtifactDefinition]:
    wanted = set(line.inputs) | set(line.outputs) | {a for stage in stages.values() for a in stage.inputs + stage.outputs}
    found: dict[str, ArtifactDefinition] = {}
    for artifact_id in sorted(wanted):
        if not _safe(artifact_id, "Artifact id", problems):
            continue
        raw = _read(root / "artifacts" / artifact_id / "artifact.yaml", "artifact", problems, artifact_id) if (root / "artifacts" / artifact_id / "artifact.yaml").is_file() else None
        if raw is None:
            if not (root / "artifacts" / artifact_id / "artifact.yaml").is_file():
                problems.append(f"unknown Artifact '{artifact_id}'")
            continue
        problems.extend(_from_decision_problems(raw))
        problems.extend(_kind_problems(raw))
        found[artifact_id] = _artifact(raw, _artifact_schema(root / "artifacts" / artifact_id / "schema.json", problems))
    return found


def _stage_problems(stage: StageDefinition, skills: dict[str, SkillDefinition]) -> list[str]:
    problems = [f"Skill '{name}': its id is also the id of Stage '{stage.id}'" for name in stage.skills if name == stage.id]
    if stage.mode == "deterministic" and stage.executor != "logic":
        problems.append(f"Stage '{stage.id}': a deterministic Stage runs as logic")
    if stage.executor == "logic":
        problems.extend(f"Stage '{stage.id}': Skill '{name}' is instructions and cannot run as logic" for name in stage.skills if skills[name].kind == "instructional")
    if stage.executor == "agent":
        problems.extend(f"Stage '{stage.id}': Skill '{name}' is a command, and an agent is given instructions only" for name in stage.skills if skills[name].kind == "executable")
    if stage.executor == "human" and (not stage.inputs or not stage.outputs):
        problems.append(f"Stage '{stage.id}': a human gate needs at least one input and one output Artifact")
    return problems
