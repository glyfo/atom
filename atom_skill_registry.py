"""In-process registry for executable Atom Skills.

The CLI and Factory runtime use the same registry so an Atom Skill has one
implementation entry point regardless of who invokes it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


class AtomSkillRegistryError(ValueError):
    """A requested Atom Skill is unknown or cannot be registered."""


@dataclass(frozen=True)
class SkillRequest:
    values: dict[str, object]

    def value(self, name: str) -> object:
        try:
            return self.values[name]
        except KeyError as error:
            raise AtomSkillRegistryError(f"Skill request is missing '{name}'") from error


@dataclass(frozen=True)
class SkillResult:
    status: str
    outputs: tuple[Path, ...]
    evidence: dict[str, object]
    payload: dict[str, object]


SkillHandler = Callable[[SkillRequest], SkillResult]


class AtomSkillRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, SkillHandler] = {}

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers))

    def register(self, name: str, handler: SkillHandler) -> None:
        if not name or name in self._handlers:
            raise AtomSkillRegistryError(f"Atom Skill is not uniquely registered: '{name}'")
        self._handlers[name] = handler

    def invoke(self, name: str, request: SkillRequest) -> SkillResult:
        try:
            handler = self._handlers[name]
        except KeyError as error:
            raise AtomSkillRegistryError(f"Unknown Atom Skill '{name}'") from error
        try:
            return handler(request)
        except AtomSkillRegistryError:
            raise
        except Exception as error:
            # Factory callers need one execution error type regardless of which
            # media module implements the Atom Skill.
            raise AtomSkillRegistryError(f"Atom Skill '{name}' failed: {error}") from error
