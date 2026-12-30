"""Which agent CLI and model run each agent Stage: the `agents.yaml` of Atom, a runtime binding that no definition mentions.

    default: {cli: claude}
    stages:
      presence.plan:  {cli: claude, model: opus}
      presence.test:  {cli: codex}

Lookup order: the `--agents` path, then the `ATOM_AGENTS` environment variable, then `agents.yaml` next to the definitions, then the built-in
default (`claude` with its own default model). The file is read as YAML (the subset of Core, plus one-line `{key: value}` mappings) or as JSON.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from factory_core import yamlsubset
from factory_core.definitions import Snapshot
from factory_adapters.observing import RecordingAgentExecutor
from factory_core.executors.agent import AgentCli, ClaudeCodeCli, CodexCli, HeadlessAgentExecutor, RoutedAgentExecutor
from factory_core.ports import ArtifactStore, SkillRequest

class LeanClaudeCodeCli(ClaudeCodeCli):
    """`claude -p` without what an agent of a Stage does not use. By default Claude Code sends twenty tool definitions, the settings, the slash commands and the MCP servers of the person
    with every turn (about 23 k tokens each, re-read at each of the 5 to 10 turns of an agent). The agent of a Stage reads and writes files: it is given those tools and nothing else.
    `ATOM_AGENT_LEAN=off` goes back to the plain command."""

    def __init__(self, *arguments: object, effort: str | None = None, budget_usd: float | None = None, **keywords: object) -> None:
        super().__init__(*arguments, **keywords)  # type: ignore[arg-type]
        self.effort, self.budget_usd = effort, budget_usd

    def command(self, workspace: Path, schema: Path, last_message: Path) -> list[str]:
        argv = super().command(workspace, schema, last_message)
        argv += ["--effort", self.effort] if self.effort else []
        argv += ["--max-budget-usd", f"{self.budget_usd:g}"] if self.budget_usd else []
        if os.environ.get("ATOM_AGENT_LEAN", "on").lower() == "off":
            return argv
        return [*argv, "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "", "--tools", ",".join(self.allowed_tools)]


CLIS: Mapping[str, Callable[..., AgentCli]] = {"claude": LeanClaudeCodeCli, "codex": CodexCli}
ROUTE_KEYS = ("cli", "model", "effort", "budget_usd", "timeout_seconds", "context")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# what an agent that does a Stage again is told about the attempt before: its draft and the reason, the reason only, or nothing
CONTEXTS = ("carried", "reason", "fresh")
TOP_KEYS = ("default", "stages")
FILE_NAME = "agents.yaml"
ENVIRONMENT_VARIABLE = "ATOM_AGENTS"


class AgentsConfigError(ValueError):
    """The routing of agents is not valid. The message says what to change."""


@dataclass(frozen=True)
class Route:
    cli: str = "claude"
    model: str | None = None
    effort: str | None = None
    budget_usd: float | None = None
    timeout_seconds: int | None = None
    context: str | None = None

    def to_json(self) -> dict[str, object]:
        """Only what was said, so that a production recorded before these keys existed reads the same."""
        found: dict[str, object] = {"cli": self.cli}
        for key in ROUTE_KEYS[1:]:
            if getattr(self, key) is not None:
                found[key] = getattr(self, key)
        return found


@dataclass(frozen=True)
class AgentsConfig:
    default: Route = field(default_factory=Route)
    stages: Mapping[str, Route] = field(default_factory=dict)
    source: str = "built-in default"

    def route_for(self, stage_id: str) -> Route:
        return self.stages.get(stage_id, self.default)

    def clis(self) -> set[str]:
        return {self.default.cli, *(route.cli for route in self.stages.values())}

    def to_json(self) -> dict[str, object]:
        return {"default": self.default.to_json(), "stages": {stage: route.to_json() for stage, route in sorted(self.stages.items())}, "source": self.source}


# -- reading ----------------------------------------------------------------------------------------------------------------------------

_FLOW = re.compile(r"^(\s*)([^\s#:][^:#]*?):\s*\{(.*)\}\s*$")


def _expand_flow_mappings(text: str) -> str:
    """`key: {a: b, c: d}` on one line becomes a block mapping, which is the one thing of YAML that this file needs beyond the Core subset."""
    lines: list[str] = []
    for line in text.splitlines():
        found = _FLOW.match(line)
        if not found:
            lines.append(line)
            continue
        indent, key, body = found.groups()
        lines.append(f"{indent}{key}:")
        for part in filter(None, (piece.strip() for piece in body.split(","))):
            name, separator, value = part.partition(":")
            if not separator:
                raise AgentsConfigError(f"'{line.strip()}': expected key: value inside the braces")
            lines.append(f"{indent}  {name.strip()}: {value.strip()}")
    return "\n".join(lines) + "\n"


def parse_text(text: str, origin: str) -> object:
    stripped = text.strip()
    try:
        if stripped.startswith("{"):
            return json.loads(stripped)
        return yamlsubset.parse(_expand_flow_mappings(text))
    except (json.JSONDecodeError, yamlsubset.DefinitionSyntaxError) as error:
        raise AgentsConfigError(f"{origin} is not valid: {error}") from error


def _route(value: object, where: str) -> Route:
    if not isinstance(value, dict):
        raise AgentsConfigError(f"{where} must say {{cli: claude}} or {{cli: codex, model: <model>}}")
    unknown = sorted(set(value) - set(ROUTE_KEYS))
    if unknown:
        raise AgentsConfigError(f"{where}: unknown key {', '.join(unknown)}; the keys are {', '.join(ROUTE_KEYS)}")
    cli = value.get("cli")
    if cli not in CLIS:
        raise AgentsConfigError(f"{where}: unknown cli {cli!r}; use one of {', '.join(CLIS)}")
    model = value.get("model")
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise AgentsConfigError(f"{where}: model must be a non-empty name")
    effort, context = value.get("effort"), value.get("context")
    if effort is not None and effort not in EFFORTS:
        raise AgentsConfigError(f"{where}: effort is one of {', '.join(EFFORTS)}")
    if context is not None and context not in CONTEXTS:
        raise AgentsConfigError(f"{where}: context is one of {', '.join(CONTEXTS)}")
    numbers: dict[str, float] = {}
    for key in ("budget_usd", "timeout_seconds"):
        if value.get(key) is not None:
            try:
                numbers[key] = float(value[key])  # type: ignore[arg-type]
            except (TypeError, ValueError):
                numbers[key] = -1
            if numbers[key] <= 0:
                raise AgentsConfigError(f"{where}: {key} is a number above 0")
    return Route(str(cli), model.strip() if isinstance(model, str) else None, str(effort) if effort else None, numbers.get("budget_usd"),
                 int(numbers["timeout_seconds"]) if "timeout_seconds" in numbers else None, str(context) if context else None)


def parse_config(document: object, source: str) -> AgentsConfig:
    if document is None:
        return AgentsConfig(source=source)
    if not isinstance(document, dict):
        raise AgentsConfigError(f"{source}: the file must be a mapping with 'default' and 'stages'")
    unknown = sorted(set(document) - set(TOP_KEYS))
    if unknown:
        raise AgentsConfigError(f"{source}: unknown key {', '.join(unknown)}; the keys are {', '.join(TOP_KEYS)}")
    default = _route(document["default"], f"{source}: default") if "default" in document else Route()
    stages = document.get("stages") or {}
    if not isinstance(stages, dict):
        raise AgentsConfigError(f"{source}: stages must map a Stage id to its cli and model")
    return AgentsConfig(default, {str(stage): _route(value, f"{source}: stages.{stage}") for stage, value in stages.items()}, source)


def resolve(explicit: str | Path | None, definitions: Path | None, environ: Mapping[str, str] | None = None) -> AgentsConfig:
    """The configuration that applies: the path asked for, the environment variable, the file of the definitions, or the built-in default."""
    environ = os.environ if environ is None else environ
    if explicit:
        label, path = "--agents", Path(explicit).expanduser()
    elif environ.get(ENVIRONMENT_VARIABLE):
        label, path = ENVIRONMENT_VARIABLE, Path(environ[ENVIRONMENT_VARIABLE]).expanduser()
    elif definitions is not None and (definitions / FILE_NAME).is_file():
        label, path = FILE_NAME, definitions / FILE_NAME
    else:
        return AgentsConfig()
    if not path.is_file():
        raise AgentsConfigError(f"{label}: there is no file at {path}")
    return parse_config(parse_text(path.read_text(encoding="utf-8"), str(path)), str(path))


def from_saved(saved: object) -> AgentsConfig:
    """The routing that a production recorded when it started: a resumed production does not read the file again."""
    if not isinstance(saved, dict):
        return AgentsConfig()
    document = {"stages": saved.get("stages") or {}}
    if saved.get("default"):
        document["default"] = saved["default"]
    return parse_config(document, str(saved.get("source", "production.json")))


def agent_stages(snapshots: Mapping[str, Snapshot]) -> set[str]:
    return {stage.id for snapshot in snapshots.values() for stage in snapshot.stages.values() if stage.executor == "agent"}


def validate_against(config: AgentsConfig, snapshots: Mapping[str, Snapshot]) -> None:
    """Every bound Stage must be an agent Stage of the definitions that were loaded."""
    known = agent_stages(snapshots)
    missing = sorted(set(config.stages) - known)
    if missing:
        raise AgentsConfigError(f"{config.source}: {', '.join(missing)} is not an agent Stage of these definitions; the agent Stages are {', '.join(sorted(known)) or 'none'}")


# -- building ---------------------------------------------------------------------------------------------------------------------------

def _notes_under(context: str | None, notes_for: Callable[..., str] | None) -> Callable[..., str] | None:
    """The notes of a revision as the context policy of the Stage lets the agent see them."""
    if notes_for is None or context == "fresh":
        return None
    if context != "reason":
        return notes_for
    return lambda request: notes_for(request).split("\nPrevious ", 1)[0]


def build_executor(
    config: AgentsConfig, artifacts: ArtifactStore, *, environment: Mapping[str, str], timeout_seconds: int = 1800,
    on_execute: Callable[[SkillRequest, str, str | None], None] | None = None, on_transcript: Callable[..., None] | None = None,
    notes_for: Callable[..., str] | None = None,
) -> RoutedAgentExecutor:
    def headless(route: Route) -> HeadlessAgentExecutor:
        limits: dict[str, object] = {key: value for key, value in (("effort", route.effort), ("budget_usd", route.budget_usd)) if value is not None and route.cli == "claude"}
        return RecordingAgentExecutor(CLIS[route.cli](model=route.model, **limits), artifacts, timeout_seconds=route.timeout_seconds or timeout_seconds, environment=environment,
                                      on_transcript=on_transcript, notes_for=_notes_under(route.context, notes_for), policy=route.to_json())

    return RoutedAgentExecutor(headless(config.default), {stage: headless(route) for stage, route in config.stages.items()}, on_execute)


# -- doctor -----------------------------------------------------------------------------------------------------------------------------

def uses(configs: list[AgentsConfig]) -> dict[str, list[str]]:
    """The CLIs that these configurations use, and what uses each one."""
    found: dict[str, set[str]] = {}
    for config in configs:
        found.setdefault(config.default.cli, set()).add("(default)")
        for stage, route in config.stages.items():
            found.setdefault(route.cli, set()).add(stage)
    return {cli: sorted(users) for cli, users in sorted(found.items())}


def check_clis(used: Mapping[str, list[str]], run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run) -> list[dict[str, object]]:
    """For each CLI that is used: where its binary is and its version. A CLI that nothing uses is not looked at."""
    report: list[dict[str, object]] = []
    for cli, users in used.items():
        path = shutil.which(cli)
        entry: dict[str, object] = {"cli": cli, "used_by": users, "path": path, "result": "missing"}
        if path:
            try:
                done = run([path, "--version"], capture_output=True, text=True, timeout=20)
                lines = (done.stdout or done.stderr).strip().splitlines()
                entry.update(result="passed" if done.returncode == 0 else "failed", version=lines[0] if lines else "unknown")
            except (OSError, subprocess.SubprocessError) as error:
                entry.update(result="failed", error=str(error))
        report.append(entry)
    return report
