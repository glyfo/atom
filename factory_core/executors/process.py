"""Run one command with a time limit and bounded output. The command never gets a shell."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Mapping, Sequence

DEFAULT_TIMEOUT_SECONDS = 600
DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024
SAFE_ENVIRONMENT = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool


def bounded_text(path: Path, limit: int) -> str:
    """The captured output, keeping the start and the end when it is longer than the limit."""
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


def clean_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Pass only the variables a command needs to run. Secrets of the caller are not inherited by default."""
    environment = {name: os.environ[name] for name in SAFE_ENVIRONMENT if name in os.environ}
    environment.update(extra or {})
    return environment


def run_process(
    argv: Sequence[str], *, cwd: Path, stdin_text: str = "", timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES, environment: Mapping[str, str] | None = None,
) -> ProcessResult:
    if timeout_seconds < 1 or max_output_bytes < 2:
        raise ValueError("timeout_seconds must be at least 1 and max_output_bytes at least 2")
    with tempfile.TemporaryDirectory(prefix="factory-process-") as scratch:
        stdout_path, stderr_path = Path(scratch) / "stdout", Path(scratch) / "stderr"
        timed_out = False
        with stdout_path.open("wb") as stdout_file, stderr_path.open("wb") as stderr_file:
            try:
                returncode = subprocess.run(
                    list(argv), cwd=cwd, input=stdin_text.encode("utf-8"), stdout=stdout_file, stderr=stderr_file, check=False,
                    timeout=timeout_seconds, env=clean_environment(environment),
                ).returncode
            except subprocess.TimeoutExpired:
                returncode, timed_out = 124, True
        return ProcessResult(returncode, bounded_text(stdout_path, max_output_bytes), bounded_text(stderr_path, max_output_bytes), timed_out)
