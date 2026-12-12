"""Run one command with a time limit and bounded output. The command never gets a shell."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import os
from pathlib import Path
import signal
import subprocess
import threading
from typing import IO, Mapping, Sequence

DEFAULT_TIMEOUT_SECONDS = 600
DEFAULT_MAX_OUTPUT_BYTES = 1024 * 1024
SAFE_ENVIRONMENT = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool


def _drain(stream: IO[bytes], limit: int, sink: list[str]) -> None:
    """Read a stream to its end and keep only its start and its end, so a noisy command uses no more memory or disk than the limit."""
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


def clean_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Pass only the variables a command needs to run. Secrets of the caller are not inherited by default."""
    environment = {name: os.environ[name] for name in SAFE_ENVIRONMENT if name in os.environ}
    environment.update(extra or {})
    return environment


def run_process(
    argv: Sequence[str], *, cwd: Path, stdin_text: str = "", timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES, environment: Mapping[str, str] | None = None,
) -> ProcessResult:
    """Run one command to its end or to its time limit, and stop everything it started when the limit passes."""
    if timeout_seconds < 1 or max_output_bytes < 2:
        raise ValueError("timeout_seconds must be at least 1 and max_output_bytes at least 2")
    process = subprocess.Popen(
        list(argv), cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=clean_environment(environment), start_new_session=os.name == "posix",
    )
    outputs: tuple[list[str], list[str]] = ([], [])
    readers = [threading.Thread(target=_drain, args=(stream, max_output_bytes, sink), daemon=True) for stream, sink in zip((process.stdout, process.stderr), outputs)]  # type: ignore[arg-type]
    for reader in readers:
        reader.start()
    writer = threading.Thread(target=_feed, args=(process, stdin_text.encode("utf-8")), daemon=True)
    writer.start()
    timed_out = False
    try:
        returncode = process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        _stop(process)
        returncode, timed_out = 124, True
        process.wait()
    writer.join(timeout=10)
    for reader in readers:
        reader.join(timeout=10)
    for stream in (process.stdout, process.stderr):
        if stream is not None:
            stream.close()
    return ProcessResult(returncode, "".join(outputs[0]), "".join(outputs[1]), timed_out)


def _feed(process: subprocess.Popen[bytes], data: bytes) -> None:
    try:
        assert process.stdin is not None
        process.stdin.write(data)
        process.stdin.close()
    except (BrokenPipeError, OSError):
        pass
