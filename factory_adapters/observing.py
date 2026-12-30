"""Keep what the Skills and the agents say about their own work, without Core knowing.

A Skill may write `trace-events.json` in the workspace of its attempt (what it measured while it worked). Core removes the workspace of an accepted attempt, so the file is copied to
`records/<run>/events/<stage>/<attempt>.json` after the Skill ends. An agent's prompt and answer are kept in `agents/<run>--<stage>--<attempt>.*` to compare one prompt with another."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from factory_core.executors.agent import AgentCli, HeadlessAgentExecutor, prompt_for
from factory_core.ports import SkillRequest, SkillResult


class EventKeepingExecutor:
    """Runs a Skill through the executor of Core and keeps the events that it left."""

    def __init__(self, inner: Any, records_root: Path) -> None:
        self.inner, self.records_root = inner, records_root

    def execute(self, request: SkillRequest, *arguments: Any, **keywords: Any) -> SkillResult:
        try:
            return self.inner.execute(request, *arguments, **keywords)
        finally:
            source = request.workspace / "trace-events.json"
            if source.is_file():
                target = self.records_root / request.run_id / "events" / request.stage_id / f"{request.attempt:03d}.json"
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class _ListeningCli:
    """The CLI of an agent, listening to the answer that comes back from it."""

    def __init__(self, cli: AgentCli, heard: Callable[[str, str, int], None]) -> None:
        self._cli, self._heard = cli, heard

    def answer(self, process: Any, last_message: Path) -> Any:
        self._heard(process.stdout, process.stderr, process.returncode)
        return self._cli.answer(process, last_message)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cli, name)


class RecordingAgentExecutor(HeadlessAgentExecutor):
    """The agent executor of Core, that hands the prompt and the answer of each attempt to `on_transcript(request, prompt, stdout, stderr, returncode)`."""

    def __init__(self, cli: AgentCli, artifacts: Any, *, on_transcript: Callable[..., None] | None = None, notes_for: Callable[[SkillRequest], str] | None = None, policy: dict[str, Any] | None = None, **limits: Any) -> None:
        self._on_transcript, self._notes_for, self._policy = on_transcript, notes_for, dict(policy or {})
        self._answer: tuple[str, str, int] | None = None
        self._answered_at: float | None = None
        super().__init__(_ListeningCli(cli, self._listen), artifacts, **limits)

    def _listen(self, out: str, err: str, code: int) -> None:
        self._answer, self._answered_at = (out, err, code), time.monotonic()

    def execute(self, request: SkillRequest, instructions: str, allowed_skills: Any) -> SkillResult:
        self._answer, self._answered_at = None, None
        started = time.monotonic()
        notes = self._notes_for(request) if self._notes_for else ""
        if notes:  # the Line is being made again because a person rejected it: the agent is told why
            instructions = f"{instructions}\n\n{notes}"
        prompt = prompt_for(request, instructions, allowed_skills, self._stage_inputs(request)) if self._on_transcript else ""
        try:
            return super().execute(request, instructions, allowed_skills)
        finally:
            if self._on_transcript:
                stdout, stderr, code = self._answer or ("", "no answer from the agent CLI", -1)
                # Where the time of the attempt went: until the CLI answered (its own clock says how much of it was the model) and after (reading the answer, the criteria).
                timing = {"wall_seconds": round(time.monotonic() - started, 1), "answered_after_seconds": round(self._answered_at - started, 1) if self._answered_at else None}
                timing["call"] = {**self._policy, "given": [{"artifact": ref.type, "bytes": _size(Path(self.artifacts.resolve(ref)))} for ref in request.inputs], "prompt_chars": len(prompt), "told_about_the_last_attempt": bool(notes)}
                self._on_transcript(request, prompt, stdout, stderr, code, timing)


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def call_record(request: SkillRequest, stdout: str, returncode: int, timing: dict[str, Any]) -> dict[str, Any]:
    """One line about one call of an agent: who was asked, under what limits, with what, and what it cost. A failed call is recorded too."""
    try:
        answer = json.loads(stdout)
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    usage = answer.get("usage") if isinstance(answer.get("usage"), dict) else {}
    return {"run": request.run_id, "stage": request.stage_id, "attempt": request.attempt, **timing.get("call", {}), "seconds": timing.get("wall_seconds"), "returncode": returncode,
            "turns": answer.get("num_turns"), "cost_usd": answer.get("total_cost_usd"), "stopped": answer.get("subtype"),
            "input_tokens": sum(int(usage.get(key) or 0) for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")), "output_tokens": int(usage.get("output_tokens") or 0)}


def write_transcript(folder: Path, request: SkillRequest, prompt: str, stdout: str, stderr: str, returncode: int, timing: dict[str, Any] | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{request.run_id}--{request.stage_id}--{request.attempt}"
    (folder / f"{name}.prompt.txt").write_text(prompt, encoding="utf-8")
    with (folder.parent / "calls.jsonl").open("a", encoding="utf-8") as calls:
        calls.write(json.dumps(call_record(request, stdout, returncode, timing or {}), ensure_ascii=False) + "\n")
    (folder / f"{name}.response.json").write_text(json.dumps({"returncode": returncode, "stdout": stdout, "stderr": stderr, **({"timing": timing} if timing else {})}, indent=1), encoding="utf-8")
