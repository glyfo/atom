"""The protocol of a Skill that is code: one JSON request on standard input and one JSON result on standard output.

A Skill is a handler `(request, workspace) -> result`. `serve` reads the request, calls the handler and prints the result. Nothing in
factory_core knows about this module.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Callable, Mapping

from atom_media.errors import MediaError

Handler = Callable[[Mapping[str, object], Path], Mapping[str, object]]


# A Skill fails with the error of the media libraries, so that one `except` covers both.
AtomSkillError = MediaError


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


def verdict(passed: bool, reason: str) -> dict[str, object]:
    return {"passed": bool(passed), "reason": reason}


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
