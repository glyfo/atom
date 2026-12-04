"""Atom-local bindings kept outside the AI Factory definition model."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from .definitions import LineDefinition


class BindingError(ValueError):
    """Raised when a local executor binding is malformed or incompatible."""


@dataclass(frozen=True)
class AtomProfile:
    style: str
    effects_recipe: str
    renderer: str


@dataclass(frozen=True)
class AtomSkillBinding:
    """One Atom Skill implementation of one Factory Skill in a Stage."""

    factory_skill: str
    atom_skill: str
    collector: str | None = None
    arguments: tuple[str, ...] = ()


@dataclass(frozen=True)
class AtomStageBinding:
    commands: tuple[str, ...]
    collector: str
    arguments: tuple[str, ...] = ()
    skill_implementations: tuple[AtomSkillBinding, ...] = ()


@dataclass(frozen=True)
class AtomLocalBinding:
    factory: str
    line: str
    line_version: str
    profiles: dict[str, AtomProfile]
    stages: dict[str, AtomStageBinding]

    @classmethod
    def load(cls, path: Path) -> "AtomLocalBinding":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise BindingError(f"cannot load binding: {path}") from error
        if not isinstance(data, dict):
            raise BindingError("binding must be a JSON object")
        for key in ("factory", "line", "line_version", "profiles", "stages"):
            if key not in data:
                raise BindingError(f"binding is missing '{key}'")
        if not all(isinstance(data[key], str) for key in ("factory", "line", "line_version")):
            raise BindingError("binding identifiers must be strings")
        raw_profiles = data["profiles"]
        raw_stages = data["stages"]
        if not isinstance(raw_profiles, dict) or not isinstance(raw_stages, dict):
            raise BindingError("profiles and stages must be objects")
        profiles: dict[str, AtomProfile] = {}
        for profile_id, profile in raw_profiles.items():
            if not isinstance(profile_id, str) or not isinstance(profile, dict):
                raise BindingError("profile must be an object keyed by a string")
            fields = ("style", "effects_recipe", "renderer")
            if any(not isinstance(profile.get(field), str) or not profile[field] for field in fields):
                raise BindingError(f"profile '{profile_id}' must define style, effects_recipe, and renderer")
            profiles[profile_id] = AtomProfile(*(profile[field] for field in fields))
        stages: dict[str, AtomStageBinding] = {}
        for stage_id, stage in raw_stages.items():
            if not isinstance(stage_id, str) or not isinstance(stage, dict):
                raise BindingError("stage must be an object keyed by a string")
            raw_commands = stage.get("commands")
            if raw_commands is None:
                command = stage.get("command")
                raw_commands = [command] if isinstance(command, str) else None
            if not isinstance(raw_commands, list) or not raw_commands or not all(isinstance(item, str) and item for item in raw_commands):
                raise BindingError(f"stage '{stage_id}' must declare one or more commands")
            collector = stage.get("collector")
            arguments = stage.get("arguments", [])
            raw_implementations = stage.get("skill_implementations")
            if not isinstance(collector, str) or not collector:
                raise BindingError(f"stage '{stage_id}' must declare a collector")
            if not isinstance(arguments, list) or not all(isinstance(item, str) for item in arguments):
                raise BindingError(f"stage '{stage_id}' arguments must be strings")
            if not isinstance(raw_implementations, list) or not raw_implementations:
                raise BindingError(f"stage '{stage_id}' must declare skill_implementations")
            implementations: list[AtomSkillBinding] = []
            for item in raw_implementations:
                if not isinstance(item, dict):
                    raise BindingError(f"stage '{stage_id}' skill implementation must be an object")
                factory_skill = item.get("factory_skill")
                atom_skill = item.get("atom_skill")
                item_collector = item.get("collector")
                item_arguments = item.get("arguments", [])
                if not isinstance(factory_skill, str) or not factory_skill:
                    raise BindingError(f"stage '{stage_id}' skill implementation requires factory_skill")
                if not isinstance(atom_skill, str) or not atom_skill:
                    raise BindingError(f"stage '{stage_id}' skill implementation requires atom_skill")
                if item_collector is not None and (not isinstance(item_collector, str) or not item_collector):
                    raise BindingError(f"stage '{stage_id}' implementation collector must be a nonempty string")
                if not isinstance(item_arguments, list) or not all(isinstance(value, str) for value in item_arguments):
                    raise BindingError(f"stage '{stage_id}' implementation arguments must be strings")
                if atom_skill not in raw_commands:
                    raise BindingError(f"stage '{stage_id}' implementation '{atom_skill}' is not a stage command")
                implementations.append(AtomSkillBinding(factory_skill, atom_skill, item_collector, tuple(item_arguments)))
            stages[stage_id] = AtomStageBinding(tuple(raw_commands), collector, tuple(arguments), tuple(implementations))
        return cls(data["factory"], data["line"], data["line_version"], profiles, stages)

    def validate_against_line(self, line: LineDefinition, *, factory: str) -> None:
        if self.factory != factory:
            raise BindingError(f"binding factory '{self.factory}' does not match '{factory}'")
        if self.line != line.id or self.line_version != line.version:
            raise BindingError("binding Line id or version does not match the Factory definition")
        if set(self.stages) != set(line.stages):
            missing = sorted(set(line.stages) - set(self.stages))
            extra = sorted(set(self.stages) - set(line.stages))
            raise BindingError(f"binding stages mismatch; missing={missing}, extra={extra}")

    def profile(self, profile_id: str) -> AtomProfile:
        try:
            return self.profiles[profile_id]
        except KeyError as error:
            raise BindingError(f"unknown production profile '{profile_id}'") from error

    def implementations_for_stage(self, stage_id: str, stage: dict[str, object]) -> tuple[AtomSkillBinding, ...]:
        """Return checked Atom implementations for the Factory Skills declared by a Stage."""
        try:
            binding = self.stages[stage_id]
        except KeyError as error:
            raise BindingError(f"stage '{stage_id}' has no Atom binding") from error
        raw_skills = stage.get("skills")
        if not isinstance(raw_skills, list) or not all(isinstance(item, str) for item in raw_skills):
            raise BindingError(f"stage '{stage_id}' must declare a string skill list")
        declared = set(raw_skills)
        implemented = {item.factory_skill for item in binding.skill_implementations}
        if declared != implemented:
            missing = sorted(declared - implemented)
            extra = sorted(implemented - declared)
            raise BindingError(f"stage '{stage_id}' Factory Skill coverage mismatch; missing={missing}, extra={extra}")
        return binding.skill_implementations
