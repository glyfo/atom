"""Run a Skill that is code, as an allowlisted command: one JSON request on stdin and one JSON result on stdout.

Exit code 0 is a result. Any other exit code is a failure, and its reason is on stderr. A command that runs
past its time limit is stopped and its output is discarded.
"""

from __future__ import annotations

import json
import sys
from typing import Mapping, Sequence

from ..definitions import Snapshot
from ..ports import ArtifactStore, SkillRequest, SkillResult
from .process import DEFAULT_MAX_OUTPUT_BYTES, DEFAULT_TIMEOUT_SECONDS, run_process
from .results import ExecutorOutputError, parse_json_text, parse_result


class CommandFailedError(RuntimeError):
    """The command exited with an error, timed out or could not run."""


class CommandSkillExecutor:
    """The composition root says which command runs which Skill. A Skill that is not listed never runs."""

    def __init__(
        self, commands: Mapping[str, Sequence[str]], artifacts: ArtifactStore, *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES, environment: Mapping[str, str] | None = None,
    ) -> None:
        self.commands = {skill: tuple(argv) for skill, argv in commands.items()}
        self.artifacts = artifacts
        self.timeout_seconds, self.max_output_bytes, self.environment = timeout_seconds, max_output_bytes, dict(environment or {})

    def execute(self, request: SkillRequest) -> SkillResult:
        argv = self.commands.get(request.skill_id)
        if argv is None:
            raise CommandFailedError(f"No command is registered for Skill '{request.skill_id}'")
        payload = json.dumps({
            "run": request.run_id, "stage": request.stage_id, "attempt": request.attempt, "skill": request.skill_id,
            "inputs": [{"type": ref.type, "id": ref.artifact_id, "sha256": ref.sha256, "path": str(self.artifacts.resolve(ref))} for ref in request.inputs],
            "outputs": list(request.outputs), "criteria": dict(request.criteria), "params": dict(request.params),
            "produced": {name: str(path) for name, path in request.produced.items()},
            "workspace": str(request.workspace),
        })
        result = run_process(argv, cwd=request.workspace, stdin_text=payload, timeout_seconds=self.timeout_seconds, max_output_bytes=self.max_output_bytes, environment=self.environment)
        if result.timed_out:
            raise CommandFailedError(f"Skill '{request.skill_id}' timed out after {self.timeout_seconds} seconds")
        if result.returncode != 0:
            raise CommandFailedError(f"Skill '{request.skill_id}' exited with {result.returncode}: {(result.stderr.strip() or result.stdout.strip())[:2000]}")
        try:
            return parse_result(parse_json_text(result.stdout), request.workspace)
        except ExecutorOutputError as error:
            raise CommandFailedError(f"Skill '{request.skill_id}' returned a result that cannot be used: {error}") from error


def commands_from_definitions(snapshot: Snapshot, python: str = sys.executable) -> dict[str, tuple[str, ...]]:
    """The commands of the executable Skills whose entrypoint is a Python file in the Skill directory.

    Use it only for definitions that the operator trusts: it makes the entrypoint files of those definitions runnable.
    """
    commands: dict[str, tuple[str, ...]] = {}
    for skill in snapshot.skills.values():
        entry = (skill.directory / skill.entrypoint).resolve() if skill.entrypoint else None
        if skill.kind in ("executable", "hybrid") and entry is not None and entry.suffix == ".py" and entry.is_file() and skill.directory.resolve() in entry.parents:
            commands[skill.id] = (python, str(entry))
    return commands
