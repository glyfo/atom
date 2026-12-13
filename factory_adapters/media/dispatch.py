"""A Skill that two Stages use for two different results: the output the Stage asks for picks the handler."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping

Handler = Callable[[Mapping[str, object], Path], Mapping[str, object]]


def by_output(handlers: Mapping[str, Handler]) -> Handler:
    def run(request: Mapping[str, object], workspace: Path) -> Mapping[str, object]:
        wanted = request["outputs"]
        for output, handler in handlers.items():
            if output in wanted:  # type: ignore[operator]
                return handler(request, workspace)
        raise ValueError(f"this Skill makes {', '.join(handlers)}, and the Stage asks for {', '.join(wanted)}")  # type: ignore[arg-type]
    return run
