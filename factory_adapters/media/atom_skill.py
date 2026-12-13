"""The adapter between the command protocol of the runtime core and the Skills of Atom.

An Atom Skill is a command with arguments that prints one JSON document. The core speaks one JSON request on standard input
and one JSON result on standard output. This module translates between the two, and nothing in factory_core knows about it.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Callable, Mapping

ATOM_CLIENT = Path(__file__).resolve().parents[2] / "atom_client.py"
Handler = Callable[[Mapping[str, object], Path], Mapping[str, object]]


class AtomSkillError(RuntimeError):
    """An Atom Skill failed or printed something that is not a JSON document."""


def invoke(command: str, *arguments: str, cwd: Path) -> dict[str, object]:
    """Run `atom skill <command>` and return the JSON document it prints."""
    completed = subprocess.run([sys.executable, str(ATOM_CLIENT), "skill", command, *arguments], cwd=cwd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError((completed.stderr.strip() or completed.stdout.strip() or f"{command} failed")[:2000])
    try:
        document = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise AtomSkillError(f"{command} did not print a JSON document: {error}") from error
    if not isinstance(document, dict) or document.get("status") != "succeeded":
        raise AtomSkillError(f"{command} did not succeed: {str(document)[:500]}")
    return document


def input_path(request: Mapping[str, object], artifact_type: str) -> Path:
    for item in request["inputs"]:  # type: ignore[union-attr]
        if item["type"] == artifact_type:  # type: ignore[index]
            return Path(item["path"])  # type: ignore[index]
    raise AtomSkillError(f"the request has no '{artifact_type}' input")


def produced_path(request: Mapping[str, object], artifact_type: str) -> Path:
    """What a Skill before this one in the same Stage produced, which is how a check Skill reaches the result it checks."""
    produced = request.get("produced", {})
    if isinstance(produced, dict) and artifact_type in produced:
        return Path(str(produced[artifact_type]))
    raise AtomSkillError(f"no Skill before this one produced '{artifact_type}'")


LOCAL_COST = {"amount": 0.0, "currency": "USD"}


def local(handler: Handler) -> Handler:
    """Mark a Skill as one that runs on this machine, so it has no API charge. A Skill that calls a paid service must not use this."""

    def run(request: Mapping[str, object], workspace: Path) -> Mapping[str, object]:
        return {**handler(request, workspace), "cost": dict(LOCAL_COST)}

    return run


def serve(handler: Handler) -> int:
    """Read the request, call the handler with the request and the workspace, and print its result."""
    request = json.load(sys.stdin)
    workspace = Path(request["workspace"]).resolve()
    try:
        print(json.dumps(handler(request, workspace)))
    except AtomSkillError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0
