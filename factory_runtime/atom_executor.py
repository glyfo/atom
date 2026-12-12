"""Minimal local subprocess adapter for the existing Atom CLI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import time


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    start_time_unix_nano: str = ""
    end_time_unix_nano: str = ""


class AtomCommandError(RuntimeError):
    """An Atom command exited unsuccessfully."""

    def __init__(self, message: str, result: CommandResult | None = None) -> None:
        super().__init__(message)
        self.result = result


class AtomExecutor:
    """Execute an existing atom_client.py command in a supplied workspace."""

    def __init__(self, python: str, atom_client: Path) -> None:
        self.python = python
        self.atom_client = atom_client.expanduser().resolve()

    def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
        started = str(time.time_ns())
        completed = subprocess.run(
            [self.python, str(self.atom_client), *arguments],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        ended = str(time.time_ns())
        result = CommandResult(tuple(str(item) for item in completed.args), completed.returncode, completed.stdout, completed.stderr, started, ended)
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "Atom command failed"
            raise AtomCommandError(message, result)
        return result
