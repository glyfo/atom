"""Run a Skill that is instructions through a headless agent CLI, with the Skills and the permissions the Stage declares.

The agent is given copies of the inputs it may read, one directory it may write, the instructions of the declared
Skills only, and the shape of the answer. What it returns is untrusted data: it is parsed, kept inside the
workspace and later validated by the core. The agent never decides whether the Stage is accepted.
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
import shutil
import tempfile
from typing import Callable, Mapping, Protocol, Sequence

from ..ports import ArtifactStore, SkillRequest, SkillResult
from .process import DEFAULT_MAX_OUTPUT_BYTES, ProcessResult, run_process
from .results import ExecutorOutputError, parse_json_text, parse_result

DEFAULT_AGENT_TIMEOUT_SECONDS = 1800


class AgentFailedError(RuntimeError):
    """The agent CLI failed, timed out or did not return a usable answer."""


class AgentCli(Protocol):
    """One headless agent CLI: how to start it and how to read its answer."""

    name: str
    model: str | None

    def command(self, workspace: Path, schema: Path, last_message: Path) -> list[str]: ...

    def answer(self, process: ProcessResult, last_message: Path) -> object: ...

    def usage(self, process: ProcessResult) -> tuple[dict[str, object] | None, dict[str, int] | None]:
        """The cost and the tokens the CLI reports for this call, or None for what it does not report."""
        ...


def answer_schema(outputs: Sequence[str], criteria: Mapping[str, str]) -> dict[str, object]:
    verdict = {"type": "object", "required": ["passed"], "properties": {"passed": {"type": "boolean"}, "reason": {"type": "string"}}}
    return {
        "type": "object", "required": ["outputs", "verdicts"], "additionalProperties": False,
        "properties": {
            "outputs": {"type": "object", "required": list(outputs), "properties": {name: {"type": "string"} for name in outputs}},
            "verdicts": {"type": "object", "properties": {name: verdict for name in criteria}},
            "not_covered": {"type": ["string", "null"]},
            "notes": {"type": ["string", "null"]},
        },
    }


def _prefix(executable: str | Sequence[str]) -> tuple[str, ...]:
    return (executable,) if isinstance(executable, str) else tuple(executable)


class ClaudeCodeCli:
    """`claude -p` with structured output. Unlisted tools are denied, and it never bypasses permissions."""

    name = "claude"

    def __init__(self, executable: str | Sequence[str] = "claude", allowed_tools: Sequence[str] = ("Read", "Write"), permission_mode: str = "dontAsk", model: str | None = None) -> None:
        self.executable, self.allowed_tools, self.permission_mode, self.model = _prefix(executable), tuple(allowed_tools), permission_mode, model

    def command(self, workspace: Path, schema: Path, last_message: Path) -> list[str]:
        return [
            *self.executable, "-p", *(["--model", self.model] if self.model else []), "--output-format", "json", "--json-schema", schema.read_text(encoding="utf-8"),
            "--permission-mode", self.permission_mode, "--allowedTools", *self.allowed_tools, "--add-dir", str(workspace),
        ]

    def answer(self, process: ProcessResult, last_message: Path) -> object:
        envelope = parse_json_text(process.stdout)
        if not isinstance(envelope, dict):
            raise ExecutorOutputError("The CLI result is not a JSON object")
        if envelope.get("is_error") is True:
            raise ExecutorOutputError(f"The CLI reported an error: {str(envelope.get('result', ''))[:500]}")
        if "structured_output" in envelope:
            return envelope["structured_output"]
        return parse_json_text(str(envelope.get("result", "")))


    def usage(self, process: ProcessResult) -> tuple[dict[str, object] | None, dict[str, int] | None]:
        try:
            envelope = parse_json_text(process.stdout)
        except ExecutorOutputError:
            return None, None
        if not isinstance(envelope, dict):
            return None, None
        amount = envelope.get("total_cost_usd")
        cost = {"amount": float(amount), "currency": "USD"} if isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount >= 0 else None
        usage = envelope.get("usage")
        tokens = None
        if isinstance(usage, dict):
            read = lambda name: usage.get(name) if isinstance(usage.get(name), int) and not isinstance(usage.get(name), bool) else 0  # noqa: E731
            tokens = {"input": read("input_tokens") + read("cache_creation_input_tokens") + read("cache_read_input_tokens"), "output": read("output_tokens")}
        return cost, tokens


class CodexCli:
    """`codex exec` in the workspace-write sandbox. It never uses the flag that bypasses approvals and the sandbox."""

    name = "codex"

    def __init__(self, executable: str | Sequence[str] = "codex", sandbox: str = "workspace-write", model: str | None = None) -> None:
        if sandbox not in ("read-only", "workspace-write"):
            raise ValueError("The sandbox must be 'read-only' or 'workspace-write'")
        self.executable, self.sandbox, self.model = _prefix(executable), sandbox, model

    def command(self, workspace: Path, schema: Path, last_message: Path) -> list[str]:
        return [
            *self.executable, "exec", *(["--model", self.model] if self.model else []), "--sandbox", self.sandbox, "--cd", str(workspace), "--skip-git-repo-check", "--ephemeral",
            "--output-schema", str(schema), "--output-last-message", str(last_message), "-",
        ]

    def usage(self, process: ProcessResult) -> tuple[dict[str, object] | None, dict[str, int] | None]:
        return None, None

    def answer(self, process: ProcessResult, last_message: Path) -> object:
        if not last_message.is_file():
            raise ExecutorOutputError("The CLI wrote no final message")
        return parse_json_text(last_message.read_text(encoding="utf-8"))


def _contract_lines(request: SkillRequest) -> list[str]:
    """What the content of each output must be, as its Artifact declares it."""
    lines: list[str] = []
    for name, contract in request.contracts.items():
        directory = contract["format"] == "directory"
        lines.append(f"- {name}: format {contract['format']}")
        if contract["required_fields"]:
            label = "required files" if directory else "required fields"
            lines.append(f"  {label}: {', '.join(contract['required_fields'])}")
        if "schema" in contract:
            lines.append(f"  JSON Schema: {json.dumps(contract['schema'], ensure_ascii=False, separators=(',', ':'))}")
    return ["Contract of each output:", *lines, ""] if lines else []


def _resource_lines(request: SkillRequest) -> list[str]:
    if not request.resources:
        return []
    return ["Examples and references of your Skills, read only, in the directory skills/:", *[f"- skills/{name}" for name in sorted(request.resources)], ""]


def prompt_for(request: SkillRequest, instructions: str, allowed_skills: Sequence[str], inputs: Mapping[str, str]) -> str:
    lines = [
        "You are one executor of a production Stage. Follow only the instructions of the Skills below, and use no other Skill.",
        f"Skills you may use: {', '.join(allowed_skills) or 'none'}.", "", instructions.strip(), "",
        "Inputs, read only, in the directory inputs/:", *[f"- {name}: {path}" for name, path in inputs.items()], "",
        "Write each output as a file in the directory outputs/ and name it in your answer by its Artifact id:",
        *[f"- {name}" for name in request.outputs], "",
        *_contract_lines(request),
        *_resource_lines(request),
        "Acceptance criteria. Give a verdict with a reason for each one:", *[f"- {name}: {sentence}" for name, sentence in request.criteria.items()], "",
        "If you cannot do the work with those Skills, return a reason in not_covered and do not improvise.",
        "not_covered stops the work: leave it null when you wrote the outputs, and put any remark in notes.",
        "Answer with one JSON object: outputs (Artifact id to relative file path), verdicts (criterion id to {passed, reason}), not_covered and notes.",
    ]
    return "\n".join(lines)


def _link_or_copy(source: str | Path, target: str | Path) -> str:
    """A read-only link to the stored file when the disk allows it, else a read-only copy."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)
        os.chmod(target, 0o444)
    return str(target)


class HeadlessAgentExecutor:
    def __init__(
        self, cli: AgentCli, artifacts: ArtifactStore, *, timeout_seconds: int = DEFAULT_AGENT_TIMEOUT_SECONDS,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES, environment: Mapping[str, str] | None = None,
    ) -> None:
        self.cli, self.artifacts = cli, artifacts
        self.timeout_seconds, self.max_output_bytes, self.environment = timeout_seconds, max_output_bytes, dict(environment or {})

    def _stage_inputs(self, request: SkillRequest) -> dict[str, str]:
        """Give the agent read-only copies of the inputs: a file keeps its suffix and a directory keeps its tree."""
        directory = request.workspace / "inputs"
        directory.mkdir(parents=True, exist_ok=True)
        copied: dict[str, str] = {}
        for ref in request.inputs:
            source = Path(self.artifacts.resolve(ref))
            if source.is_dir():
                target = directory / ref.type
                shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(source, target, copy_function=_link_or_copy)
            else:
                target = directory / f"{ref.type}{source.suffix or '.json'}"
                target.unlink(missing_ok=True)
                _link_or_copy(source, target)
            copied[ref.type] = f"inputs/{target.name}"
        (request.workspace / "outputs").mkdir(exist_ok=True)
        return copied

    def _skill_files(self, request: SkillRequest) -> None:
        """Copy the examples and references of the Skills into the workspace. Copies, so that the definitions cannot be written to."""
        directory = request.workspace / "skills"
        shutil.rmtree(directory, ignore_errors=True)
        for name, source in request.resources.items():
            target = directory / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

    def execute(self, request: SkillRequest, instructions: str, allowed_skills: Sequence[str]) -> SkillResult:
        copied = self._stage_inputs(request)
        self._skill_files(request)
        prompt = prompt_for(request, instructions, allowed_skills, copied)
        with tempfile.TemporaryDirectory(prefix="agent-answer-") as scratch:
            schema, last_message = Path(scratch) / "schema.json", Path(scratch) / "last-message.txt"
            schema.write_text(json.dumps(answer_schema(request.outputs, request.criteria)), encoding="utf-8")
            process = run_process(
                self.cli.command(request.workspace, schema, last_message), cwd=request.workspace, stdin_text=prompt,
                timeout_seconds=self.timeout_seconds, max_output_bytes=self.max_output_bytes, environment=self.environment,
            )
            if process.timed_out:
                raise AgentFailedError(f"The agent timed out after {self.timeout_seconds} seconds")
            if process.returncode != 0:
                raise AgentFailedError(f"The agent CLI exited with {process.returncode}: {(process.stderr.strip() or process.stdout.strip())[:2000]}")
            try:
                result = parse_result(self.cli.answer(process, last_message), request.workspace)
                cost, tokens = self.cli.usage(process)
                return replace(result, cost=cost, tokens=tokens)
            except ExecutorOutputError as error:
                raise AgentFailedError(f"The agent answer cannot be used: {error}") from error


class RoutedAgentExecutor:
    """Send each agent Stage to the executor that is bound to it, and the Stages that are not bound to the default one.

    The binding is runtime configuration: the definitions of the Factory never say which agent or model runs a Stage. `on_execute` is called
    with the request, the name of the CLI and its model before each call, so that the runtime can record who made each attempt.
    """

    def __init__(
        self, default: HeadlessAgentExecutor, stages: Mapping[str, HeadlessAgentExecutor] | None = None,
        on_execute: Callable[[SkillRequest, str, str | None], None] | None = None,
    ) -> None:
        self.default, self.stages, self.on_execute = default, dict(stages or {}), on_execute

    def executor_for(self, stage_id: str) -> HeadlessAgentExecutor:
        return self.stages.get(stage_id, self.default)

    def execute(self, request: SkillRequest, instructions: str, allowed_skills: Sequence[str]) -> SkillResult:
        chosen = self.executor_for(request.stage_id)
        if self.on_execute is not None:
            self.on_execute(request, getattr(chosen.cli, "name", "agent"), getattr(chosen.cli, "model", None))
        return chosen.execute(request, instructions, allowed_skills)
