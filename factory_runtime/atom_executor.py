"""Minimal local subprocess adapter for the existing Atom CLI."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from typing import IO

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


def _drain(stream: IO[bytes], limit: int, sink: list[str]) -> None:
    """Read a stream to its end and keep only the start and the end of it, so that a noisy command uses no more memory or disk."""
    half = max(limit // 2, 1)
    head = bytearray()
    tail: deque[bytes] = deque()
    kept = total = 0
    while chunk := stream.read(65536):
        total += len(chunk)
        if len(head) < half:
            taken = chunk[: half - len(head)]
            head += taken
            chunk = chunk[len(taken):]
        if chunk:
            tail.append(chunk)
            kept += len(chunk)
            while tail and kept - len(tail[0]) >= half:
                kept -= len(tail.popleft())
    after_head = b"".join(tail)
    end = after_head[-half:] if len(after_head) > half else after_head
    omitted = total - len(head) - len(end)
    marker = f"\n[truncated: {omitted} bytes omitted]\n" if omitted > 0 else ""
    sink.append(head.decode("utf-8", errors="replace") + marker + end.decode("utf-8", errors="replace"))


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop the command and every process it started, and not only the direct child."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass


class AtomExecutor:
    """Execute an existing atom_client.py command in a supplied workspace.

    Every command has a time limit, its process group is stopped when the limit passes, and the output kept is bounded.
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
        process = subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=os.name == "posix",
        )
        outputs: tuple[list[str], list[str]] = ([], [])
        readers = [threading.Thread(target=_drain, args=(stream, self.max_output_bytes, sink), daemon=True) for stream, sink in zip((process.stdout, process.stderr), outputs)]  # type: ignore[arg-type]
        for reader in readers:
            reader.start()
        timed_out = False
        try:
            returncode = process.wait(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired:
            _stop(process)
            returncode, timed_out = TIMEOUT_RETURNCODE, True
            process.wait()
        for reader in readers:
            reader.join(timeout=10)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        result = CommandResult(tuple(argv), returncode, "".join(outputs[0]), "".join(outputs[1]), started, str(time.time_ns()))
        if timed_out:
            raise AtomCommandError(f"Atom command timed out after {self.timeout_seconds} seconds", result)
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "Atom command failed"
            raise AtomCommandError(message, result)
        return result
