"""Minimal local subprocess adapter for the existing Atom CLI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import tempfile
import time

DEFAULT_TIMEOUT_SECONDS = 14400
DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024
TIMEOUT_RETURNCODE = 124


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


def bounded_text(path: Path, limit: int) -> str:
    """Return the captured output, keeping the start and the end when it is longer than the limit."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size <= limit:
            return handle.read().decode("utf-8", errors="replace")
        half = max(limit // 2, 1)
        head = handle.read(half)
        handle.seek(size - half)
        tail = handle.read(half)
    omitted = size - 2 * half
    return head.decode("utf-8", errors="replace") + f"\n[truncated: {omitted} bytes omitted]\n" + tail.decode("utf-8", errors="replace")


class AtomExecutor:
    """Execute an existing atom_client.py command in a supplied workspace.

    Every command has a time limit, and the output kept in memory is bounded.
    """

    def __init__(
        self, python: str, atom_client: Path, *, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS, max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        if timeout_seconds < 1 or max_output_bytes < 2:
            raise ValueError("timeout_seconds must be at least 1 and max_output_bytes at least 2")
        self.python = python
        self.atom_client = atom_client.expanduser().resolve()
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = max_output_bytes

    def run(self, arguments: list[str], *, cwd: Path) -> CommandResult:
        argv = [self.python, str(self.atom_client), *arguments]
        started = str(time.time_ns())
        with tempfile.TemporaryDirectory(prefix="atom-command-") as scratch:
            stdout_path, stderr_path = Path(scratch) / "stdout", Path(scratch) / "stderr"
            timed_out = False
            with stdout_path.open("wb") as stdout_file, stderr_path.open("wb") as stderr_file:
                try:
                    returncode = subprocess.run(argv, cwd=cwd, stdout=stdout_file, stderr=stderr_file, check=False, timeout=self.timeout_seconds).returncode
                except subprocess.TimeoutExpired:
                    returncode, timed_out = TIMEOUT_RETURNCODE, True
            ended = str(time.time_ns())
            result = CommandResult(
                tuple(argv), returncode, bounded_text(stdout_path, self.max_output_bytes), bounded_text(stderr_path, self.max_output_bytes), started, ended,
            )
        if timed_out:
            raise AtomCommandError(f"Atom command timed out after {self.timeout_seconds} seconds", result)
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "Atom command failed"
            raise AtomCommandError(message, result)
        return result
