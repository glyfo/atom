"""Produce with a Factory in the Core format from the command line: start or resume a production, decide, look and count the cost.

A production lives in one directory, `<root>/<production id>/`: its records, its store of Artifact instances, the decisions of
people and a `production.json` that says which definitions and recipe it uses, so that every later command needs only the id.
"""

from __future__ import annotations

from contextlib import contextmanager
import functools
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Mapping, Sequence

try:
    import fcntl
except ImportError:  # no lock on a system without it
    fcntl = None  # type: ignore[assignment]

from factory_core.gates import filled_from_decision, gate_subject
from factory_core.artifacts import FileArtifactStore, contract_problems
from factory_core.coordinator import Executors
from factory_core.definitions import Snapshot, load_definitions, validate_identifier
from factory_adapters import runtime_snapshot
from factory_adapters.kits import KitError, required_kits
from factory_adapters.evidence import EvidenceError, EvidenceStore, now
from factory_adapters.gates import AtomHumanGate
from factory_adapters.observing import EventKeepingExecutor, write_transcript
from factory_adapters.revising import RevisingProduction
from factory_adapters.tracing import build_production_trace
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions
from factory_core.gates import FileHumanGate
from factory_core.production import Production
from factory_core.recipe import Recipe, load_recipe
from factory_core.records import RecordStore

from . import agents as agent_routing

REPOSITORY = Path(__file__).resolve().parents[1]
DEFINITION_SETS = {"short-video": REPOSITORY / "definitions" / "short-video", "newsletter-video": REPOSITORY / "definitions" / "newsletter-video", "brand": REPOSITORY / "definitions" / "brand"}
ExecutorsFor = Callable[[Snapshot, "FileArtifactStore", "FileHumanGate"], Executors]


class ProduceError(RuntimeError):
    """A production cannot be started or found, or a decision does not match what is waiting."""


@contextmanager
def keep_awake():  # type: ignore[no-untyped-def]
    """Keep this machine from going to sleep while a production advances. A laptop on battery sleeps when idle, and a Skill that waits for
    a server, an agent or a render is idle: the production then loses minutes and its connections. Only macOS is handled (`caffeinate`);
    closing the lid still sleeps the machine."""
    helper = None
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        helper = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield
    finally:
        if helper is not None:
            helper.terminate()
            helper.wait(timeout=5)


@contextmanager
def only_one(directory: Path):  # type: ignore[no-untyped-def]
    """One process at a time advances a production; many productions, of any Factory, advance side by side."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".lock").open("w") as handle:
        if fcntl is not None:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise ProduceError(f"The production '{directory.name}' is already being worked on by another command") from error
        yield


def alone(method):  # type: ignore[no-untyped-def]
    """The whole command holds the production: nothing is decided or written by two commands at once."""
    @functools.wraps(method)
    def held(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        with only_one(self.directory):
            return method(self, *args, **kwargs)
    return held


class Clock:
    def now_unix_nano(self) -> int:
        return time.time_ns()


def login_identity() -> dict[str, str]:
    """The agent CLI finds its login in the keychain by user name. The user name is passed, and no secret."""
    return {name: os.environ[name] for name in ("USER", "LOGNAME") if name in os.environ}


def skill_environment(definitions: Path) -> dict[str, str]:
    """The variables that the Skills of a set of definitions run with, from its `environment.json` (the set says them: the adapter knows no capability). A variable that is set in the
    environment of the person wins over the file."""
    try:
        declared = json.loads((definitions / "environment.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {name: os.environ.get(name, str(value)) for name, value in declared.items() if value is not None or name in os.environ}


def skill_timeouts(definitions: Path) -> dict[str, int]:
    """The seconds that a Skill may run when its set says it needs more than the default (`timeouts.json`, Skill id to seconds): a Skill that does many slow things in one attempt
    must not be killed by the limit of a quick one."""
    try:
        declared = json.loads((definitions / "timeouts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(skill): int(seconds) for skill, seconds in declared.items() if isinstance(seconds, int) and seconds > 0}


class _TimedLogic:
    """Runs each Skill with its own time limit, through the executor of Core."""

    def __init__(self, inner: CommandSkillExecutor, limits: Mapping[str, int]) -> None:
        self.inner, self.limits = inner, dict(limits)

    def execute(self, request: Any, *arguments: Any, **keywords: Any) -> Any:
        limit = self.limits.get(request.skill_id)
        if limit is None:
            return self.inner.execute(request, *arguments, **keywords)
        previous, self.inner.timeout_seconds = self.inner.timeout_seconds, limit
        try:
            return self.inner.execute(request, *arguments, **keywords)
        finally:
            self.inner.timeout_seconds = previous

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def self_repair_allowance(definitions: Path) -> dict[str, int]:
    """How many times each Line of a set of definitions is made again by itself when a rule fails it (`self-repair.json`; the set decides, the adapter knows no Line)."""
    try:
        declared = json.loads((definitions / "self-repair.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(line): int(times) for line, times in declared.items() if isinstance(times, int) and times > 0}


def polish_allowance(definitions: Path) -> dict[str, int]:
    """How many times a Line is made again by itself when what it shows for approval still has findings (`polish` in `self-repair.json`)."""
    try:
        declared = json.loads((definitions / "self-repair.json").read_text(encoding="utf-8")).get("polish") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {str(line): int(times) for line, times in declared.items() if isinstance(times, int) and times > 0}


def screened_stages(definitions: Path) -> list[str]:
    """The approvals that a passed check may give in place of a person (`approve` in `self-repair.json`)."""
    try:
        declared = json.loads((definitions / "self-repair.json").read_text(encoding="utf-8")).get("approve") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [str(item) for item in declared] if isinstance(declared, list) else []


def recipe_snapshots(definitions: Path, factory: str, recipe: Recipe) -> dict[str, Snapshot]:
    """The Lines of the Factory that load. A Line the recipe names must load; another may wait for a document a different Factory owns."""
    named = {*recipe.always, *(line for options in recipe.slots.values() for lines in options.values() for line in lines)}
    snapshots: dict[str, Snapshot] = {}
    for path in sorted((definitions / "factories" / factory / "lines").glob("*.yaml")):
        try:
            snapshots[path.stem] = load_definitions(definitions, factory, path.stem)
        except ValueError:
            if path.stem in named:
                raise
    return snapshots


def skill_code_environment(definitions: Path) -> dict[str, str]:
    """Where the Skills of a set find their code, the kits of the set first, and where they find the set."""
    return {"PYTHONPATH": os.pathsep.join([*map(str, required_kits(definitions)), str(REPOSITORY)]), "ATOM_DEFINITIONS": str(definitions.resolve())}


def real_executors(snapshot: Snapshot, artifacts: FileArtifactStore, gate: FileHumanGate, agents: agent_routing.AgentsConfig | None = None, journal: Callable[..., None] | None = None, transcript: Callable[..., None] | None = None, records_root: Path | None = None, environment: Mapping[str, str] | None = None, notes_for: Callable[..., str] | None = None, timeouts: Mapping[str, int] | None = None) -> Executors:
    # A Skill is a program of its own folder. It finds the code of the set of definitions through the one path that is set here.
    logic = CommandSkillExecutor(commands_from_definitions(snapshot), artifacts, timeout_seconds=1800, environment={"PYTHONPATH": str(REPOSITORY), **login_identity(), **(environment or {})})
    if timeouts:
        logic = _TimedLogic(logic, timeouts)  # type: ignore[assignment]
    agent = agent_routing.build_executor(agents or agent_routing.AgentsConfig(), artifacts, environment=login_identity(), on_execute=journal, on_transcript=transcript, notes_for=notes_for)
    return Executors(logic=EventKeepingExecutor(logic, records_root) if records_root is not None else logic, agent=agent, human=gate)


def definitions_root(name_or_path: str) -> Path:
    root = DEFINITION_SETS.get(name_or_path) or Path(name_or_path).expanduser().resolve()
    if not (root / "factories").is_dir():
        raise ProduceError(f"'{name_or_path}' is not a set of definitions: it has no factories/ directory. Known sets: {', '.join(sorted(DEFINITION_SETS))}")
    return root


def require_explicit_executors(snapshots: Mapping[str, Snapshot]) -> None:
    """A rule of Atom for the definitions that it runs: every Stage says its executor. Core would infer one, and an inferred executor is not a decision of anybody."""
    missing = sorted({stage.id for snapshot in snapshots.values() for stage in snapshot.stages.values() if "executor" not in stage.raw.get("execution", {})})  # type: ignore[operator]
    if missing:
        raise ProduceError(f"Every Stage must declare execution.executor (logic, agent or human); these do not: {', '.join(missing)}")


def evidence_kinds(definitions: Path) -> dict[str, str]:
    """Which Artifacts of a set of definitions are reports, and of what kind of Evidence (`evidence.json`; the set says it, the adapter knows no Artifact)."""
    try:
        declared = json.loads((definitions / "evidence.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(artifact): str(kind) for artifact, kind in declared.items()}


@dataclass(frozen=True)
class LineStateOf:
    """A Run that a revision replaced, to put it in the trace as the state of its Line."""
    run: str
    line: str


class Workbench:
    """One production: where it lives and what it uses."""

    version = "unknown"  # the version of Atom, told by the command line, which is above this layer

    correction_kinds: dict[str, str] | None = None  # which Line corrects each kind of defect (read from the set of definitions when it is not given)

    self_repair: dict[str, int] | None = None  # Lines that are made again by themselves, and how many times (read from the set of definitions when it is not given)

    self_approve: list[str] | None = None  # approvals that a passed check gives, so that a person only sees what failed

    self_polish: dict[str, int] | None = None  # Lines that are made again when what they show for approval has findings, and how many times

    def __init__(self, root: Path, production_id: str, executors_for: ExecutorsFor = real_executors) -> None:
        self.directory = root.expanduser().resolve() / validate_identifier(production_id, "production id")
        self.id, self.executors_for = production_id, executors_for

    # -- opening ------------------------------------------------------------------------------------------------------

    @property
    def _setup_path(self) -> Path:
        return self.directory / "production.json"

    @property
    def _journal_path(self) -> Path:
        return self.directory / "agents.jsonl"

    def _record_routing(self, request, cli: str, model: str | None) -> None:  # type: ignore[no-untyped-def]
        """Who made each attempt of an agent Stage. The attempt record of Core has no place for it, so it is kept beside the production."""
        self.directory.mkdir(parents=True, exist_ok=True)
        entry = {"run": request.run_id, "stage": request.stage_id, "attempt": request.attempt, "agent_cli": cli, "agent_model": model or "default"}
        with self._journal_path.open("a", encoding="utf-8") as journal:
            journal.write(json.dumps(entry) + "\n")

    def setup(self) -> dict[str, object]:
        if not self._setup_path.is_file():
            raise ProduceError(f"There is no production '{self.id}' in {self.directory.parent}")
        return json.loads(self._setup_path.read_text(encoding="utf-8"))

    def is_working(self) -> bool:
        """Whether a command is advancing this production now."""
        path = self.directory / ".lock"
        if fcntl is None or not path.is_file():
            return False
        with path.open("r") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
        return False

    def expect(self, factory: str | None, line: str | None, waiting: bool = False) -> None:
        """The command names the Factory and the Line that it acts on: when they are not the ones of the production (or the ones that wait), nothing is done."""
        if factory and factory != self.setup()["factory"]:
            raise ProduceError(f"The production '{self.id}' is of the Factory '{self.setup()['factory']}', not '{factory}'")
        if line is None:
            return
        production, *_ = self._open()
        states = production.advance_free(self.id)
        if line not in [state.line for state in states]:
            raise ProduceError(f"The production '{self.id}' has no Line '{line}'")
        there = [state.line for state in states if state.status == "waiting"]
        if waiting and line not in there:
            raise ProduceError(f"Nothing waits in the Line '{line}'; what waits is in: {', '.join(there) or 'no Line'}")

    @alone
    def revise(self, line: str | None = None, reason: str = "") -> dict[str, object]:
        """Make again the Line that a person rejected, as a new Run, and continue. The reason and what was found in the rejection travel with the revision."""
        production, gate, _artifacts, _records = self._open()
        failed = [state for state in production.advance_free(self.id) if state.status == "failed"]
        chosen = [state for state in failed if line in (None, state.line)]
        if not failed:
            raise ProduceError("No Line has failed")
        if len(chosen) != 1:
            raise ProduceError(f"The Line '{line}' has not failed" if line else f"{len(failed)} Lines failed; name the one to make again with --line: " + ", ".join(item.line for item in failed))
        state = chosen[0]
        feedback = []
        for path in sorted((self.directory / "gates" / str(state.run)).rglob("*.json")):
            decision = json.loads(path.read_text(encoding="utf-8"))
            if decision.get("approved") is False:
                feedback.append({"gate": path.parent.name, "reason": decision.get("reason", ""), "findings": decision.get("findings", []), "decided_at": decision.get("decided_at")})
        why = reason.strip() or "; ".join(str(item["reason"]) for item in feedback if item["reason"])
        production.revise(self.id, state.line, why, feedback)
        with keep_awake():
            production.advance(self.id)
            self._repair(production)
        return self.progress()

    def _revision_notes(self, request) -> str:  # type: ignore[no-untyped-def]
        """What a person said when they rejected the Line that this Run makes again, for the agent that does the work."""
        directory = self.directory / "records" / "productions" / f"{self.id}.revisions"
        for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
            body = json.loads(path.read_text(encoding="utf-8"))
            if body.get("run") == request.run_id:
                asked = body.get("feedback", [])
                if asked and all(item.get("gate") == "downstream" for item in asked):
                    return ""  # made again only because a Line before it was corrected: its work was not rejected
                correction = next((item for item in asked if item.get("gate") == "correction"), None)
                if correction is not None:
                    lines = ["A person watched the finished video and asked for the corrections below. Change ONLY what they name and keep everything else exactly as it is, word for word."]
                    lines += [f"- {finding['target']}: {finding['defect']} ({finding.get('note', '')})" for finding in correction["findings"]]
                    lines += [f"Previous {name}:\n{text}" for name, text in (correction.get("previous") or {}).items()]
                    return "\n".join(lines)
                lines = ["A person rejected the previous version of this work. Do not repeat it: make it again taking this into account.", f"Reason: {body.get('reason', '')}"]
                for item in body.get("feedback", []):
                    if item.get("previous"):
                        lines = ["A review rejected the previous version of this work. It is below. Change ONLY what the points of the reason name and keep everything else exactly as it is, word for word: do not rewrite what the rule did not name, and do not read the inputs again unless a fix needs them.", f"Reason: {body.get('reason', '')}"]
                        lines += [f"Previous {name}:\n{text}" for name, text in item["previous"].items()]
                        continue
                    lines += [f"- {finding.get('target')}: {finding.get('defect')}" + (f" ({finding['note']})" if finding.get("note") else "") for finding in item.get("findings", [])]
                return "\n".join(lines)
        return ""

    MAXIMUM_PREVIOUS_BYTES = 24000

    def _previous_work(self, records, snapshot, run: str) -> dict[str, str]:  # type: ignore[no-untyped-def]
        """What the Line had made when a rule failed it: the Artifacts that the Stages of the same Run wrote before the rule failed it (the draft that the rule refused).
        The agent that makes the Line again is given them, so that it changes what the rule named and keeps the rest, and does not write everything again. Nothing here knows what the Artifacts are."""
        produced: list[str] = []
        for stage_id in snapshot.line.stages:
            for attempt in records.attempts(run, stage_id):
                produced += [str(item) for item in attempt.get("outputs", []) if str(item) not in produced]
        found: dict[str, str] = {}
        budget = self.MAXIMUM_PREVIOUS_BYTES
        for artifact_id in produced:
            for path in sorted((self.directory / "store" / "instances" / artifact_id / "data").glob("*")):
                if path.is_file() and path.suffix in {".json", ".md", ".txt"} and path.stat().st_size <= budget:
                    budget -= path.stat().st_size
                    found[artifact_id.rsplit("-", 1)[0]] = path.read_text(encoding="utf-8")
        return found

    @staticmethod
    def _failure_reason(records, snapshot, run: str) -> str | None:  # type: ignore[no-untyped-def]
        """Why a Run failed, when it was a rule and not a person: the reason of the last attempt that failed or was rejected by a Skill or an agent."""
        for stage_id in reversed(list(snapshot.line.stages)):
            for attempt in reversed(records.attempts(run, stage_id)):
                if attempt["outcome"] in ("failed", "rejected"):
                    entries = attempt["executors"]
                    if entries and entries[0].get("executor") == "human":
                        return None
                    reason = next((str(entry["reason"]) for entry in entries if entry.get("reason")), None)
                    # a lost connection or a file that a step did not leave is not fixed by doing the creative work again
                    return None if reason and any(text in reason for text in ("Cannot connect", "timed out", "missing required file", "Connection refused")) else reason
        return None

    def _repair(self, production) -> None:  # type: ignore[no-untyped-def]
        """A Line that a rule failed is made again with the reason, as many times as its set of definitions allows. A person's rejection is not repaired: it waits for the person."""
        _production, _gate, _artifacts, records = self._open()
        for _ in range(sum((self.self_repair or {}).values()) + sum((self.self_polish or {}).values()) + 2 * len(self.self_approve or [])):
            failed = [state for state in production.advance_free(self.id) if state.status == "failed"]
            if not failed:
                if self._polish(production) or self._approve(production):
                    continue
                return
            state = failed[0]
            used = len([item for item in production.revisions(self.id) if item["line"] == state.line and not any(entry.get("gate") in ("correction", "downstream", "polish") for entry in item["feedback"])])  # what a person asked for does not spend the repairs of the rules
            if used >= (self.self_repair or {}).get(state.line, 0):
                return
            reason = self._failure_reason(records, production.snapshots[state.line], str(state.run))
            if reason is None:
                return
            previous = self._previous_work(records, production.snapshots[state.line], str(state.run))
            production.revise(self.id, state.line, "Made again by itself because a rule failed it: " + reason, [{"gate": "automatic", "reason": reason, "findings": [], **({"previous": previous} if previous else {})}])
            production.advance(self.id)

    @staticmethod
    def _polish_reason(shown: Path) -> str | None:
        """What an Artifact that waits for approval says is still wrong with it (`polish.json` inside it)."""
        try:
            return str(json.loads((shown / "polish.json").read_text(encoding="utf-8"))["reason"]).strip() or None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _polish(self, production) -> bool:  # type: ignore[no-untyped-def]
        """Before a person is asked, a Line whose own review found something is made again with the findings, while its allowance lasts.
        The rejection is recorded under its own role, so that the trace shows that no person refused anything."""
        if not self.self_polish:
            return False
        _production, gate, artifacts, records = self._open()
        for run_id, stage_id, ref in production.decisions_wanted(self.id):
            line = next(state.line for state in production.advance_free(self.id) if state.run == run_id)
            used = len([item for item in production.revisions(self.id) if item["line"] == line and any(entry.get("gate") == "polish" for entry in item["feedback"])])
            if used >= self.self_polish.get(line, 0):
                continue
            reason = self._polish_reason(Path(artifacts.resolve(ref)))
            if reason is None:
                continue
            gate.record(run_id, stage_id, ref, False, "atom-polish", reason, [])
            production._coordinator(line).advance(run_id)
            previous = self._previous_work(records, production.snapshots[line], run_id)
            production.revise(self.id, line, "Made again by itself to polish it: " + reason, [{"gate": "polish", "reason": reason, "findings": [], **({"previous": previous} if previous else {})}])
            production.advance(self.id)
            return True
        return False

    def _approve(self, production) -> bool:  # type: ignore[no-untyped-def]
        """Take a decision whose check passed. The check is the `screen.json` of an Artifact that the same Run made; the record names it,
        so that nobody reads it as a person's approval. A failed or missing check leaves the decision to the person."""
        if not self.self_approve:
            return False
        _production, gate, artifacts, records = self._open()
        for run_id, stage_id, ref in production.decisions_wanted(self.id):
            if stage_id not in self.self_approve:
                continue
            line = next(state.line for state in production.advance_free(self.id) if state.run == run_id)
            checked = None
            for stage in production.snapshots[line].line.stages:
                for attempt in records.attempts(run_id, stage):
                    for produced in attempt.get("outputs", []):
                        found = self.directory / "store" / "instances" / str(produced) / "data"
                        for path in found.glob("*/screen.json"):
                            checked = json.loads(path.read_text(encoding="utf-8"))
            if not checked or not checked.get("passed"):
                continue
            reason = "Passed the check: " + str(checked.get("reason", ""))
            stage = production.snapshots[line].stages[stage_id]
            if len(stage.inputs) != 1 or len(stage.outputs) != 1:
                continue
            gate.record(run_id, stage_id, ref, True, "atom-screen", reason, [])
            self._record_feedback(run_id, stage_id, ref.artifact_id, True, "atom-screen", reason, [])
            production.advance(self.id)
            return True
        return False

    def _record_transcript(self, request, prompt: str, stdout: str, stderr: str, returncode: int, timing: dict | None = None) -> None:  # type: ignore[no-untyped-def]
        """What each agent was asked and what it answered, kept beside the production (agents/<run>--<stage>--<attempt>.*), to compare one prompt with another."""
        write_transcript(self.directory / "agents", request, prompt, stdout, stderr, returncode, timing)

    def _executors(self, snapshot: Snapshot, artifacts: FileArtifactStore, gate: FileHumanGate, config: agent_routing.AgentsConfig) -> Executors:
        accepted = inspect.signature(self.executors_for).parameters
        environment = {**skill_code_environment(self._definitions_root), **self._skill_environment, **self._correction_environment(snapshot.line.id)}
        extra = {name: value for name, value in (("agents", config), ("journal", self._record_routing), ("transcript", self._record_transcript), ("records_root", self.directory / "records"), ("environment", environment), ("timeouts", self._skill_timeouts), ("notes_for", self._revision_notes)) if name in accepted}
        return self.executors_for(snapshot, artifacts, gate, **extra)

    def _production(self, definitions: Path, factory: str, recipe: str, config: agent_routing.AgentsConfig | None = None) -> tuple[Production, AtomHumanGate, FileArtifactStore, RecordStore]:
        config = config or agent_routing.AgentsConfig()
        folder = definitions / "factories" / factory
        chosen = load_recipe(folder / "recipes" / f"{recipe}.yaml")
        snapshots = recipe_snapshots(definitions, factory, chosen)
        try:
            agent_routing.validate_against(config, snapshots)
        except agent_routing.AgentsConfigError as error:
            raise ProduceError(str(error)) from error
        require_explicit_executors(snapshots)
        records, artifacts, gate = RecordStore(self.directory / "records"), FileArtifactStore(self.directory / "store"), AtomHumanGate(self.directory / "gates")
        self._skill_environment = skill_environment(definitions)
        self._definitions_root = definitions
        self._skill_timeouts = skill_timeouts(definitions)
        if self.self_repair is None:
            self.self_repair = self_repair_allowance(definitions)
        if self.self_polish is None:
            self.self_polish = polish_allowance(definitions)
        if self.self_approve is None:
            self.self_approve = screened_stages(definitions)
        production = RevisingProduction(chosen, snapshots, records, artifacts, lambda snapshot: self._executors(snapshot, artifacts, gate, config), Clock(), self.directory / "workspaces", keep_workspaces=False)
        self._evidence_kinds = evidence_kinds(definitions)
        code = runtime_snapshot.code_digest(REPOSITORY, definitions, required_kits(definitions))

        def guard(line: str, run_id: str, status: str) -> None:
            self._check_runtime(snapshots[line], run_id, status, config, code)

        production.guard = guard
        return production, gate, artifacts, records

    def _check_runtime(self, snapshot: Snapshot, run_id: str, status: str, config: agent_routing.AgentsConfig, code: str) -> None:
        routes = {stage.id: config.route_for(stage.id) for stage in snapshot.stages.values() if stage.executor == "agent"}
        configuration = {
            "definition_digest": snapshot.digest,
            "atom": {"version": self.version, "code_digest": code},
            "agents": {stage: {**route.to_json(), "model": route.model or "default"} for stage, route in sorted(routes.items())},
            "agent_flags": {"lean": os.environ.get("ATOM_AGENT_LEAN", "on").lower() != "off"},
            "skill_environment": runtime_snapshot.without_secrets(self._skill_environment),
            "skill_timeouts": dict(self._skill_timeouts),
        }
        known = runtime_snapshot.read(self.directory / "records", run_id)
        observed: dict[str, object] = {}
        if known is None and status == "requested" and routes:
            used: dict[str, list[str]] = {}
            for stage, route in routes.items():
                used.setdefault(route.cli, []).append(stage)
            observed["agent_cli_versions"] = {str(item["cli"]): item.get("version", "unknown") for item in agent_routing.check_clis(used)}
        try:
            runtime_snapshot.check(self.directory / "records", run_id, status, configuration, observed)
        except runtime_snapshot.RuntimeChangedError as error:
            raise ProduceError(str(error)) from error

    def _open(self):  # type: ignore[no-untyped-def]
        if not self._setup_path.is_file():
            raise ProduceError(f"There is no production '{self.id}' in {self.directory.parent}")
        setup = json.loads(self._setup_path.read_text(encoding="utf-8"))
        return self._production(self._definitions_of(setup), setup["factory"], setup["recipe"], agent_routing.from_saved(setup.get("agents")))

    @staticmethod
    def _definitions_of(setup: Mapping[str, object]) -> Path:
        root = Path(str(setup["definitions"]))
        if not root.is_dir() and setup.get("definitions_name") in DEFINITION_SETS:
            root = DEFINITION_SETS[str(setup["definitions_name"])]  # the install moved (an upgrade): the set is found again by its name, and the digest still says if it changed
        return root

    # -- the commands -------------------------------------------------------------------------------------------------

    @alone
    def produce(self, definitions: str, recipe: str, inputs: Mapping[str, Path], choices: Mapping[str, str], agents: str | None = None) -> dict[str, object]:
        """Start the production if it does not exist, and in any case run it until it waits for a person or ends.

        `agents` is the path of the routing of agents. It is read once, when the production starts, and recorded in production.json."""
        if not self._setup_path.is_file():
            root = definitions_root(definitions)
            factories = sorted(path.name for path in (root / "factories").iterdir() if path.is_dir())
            if len(factories) != 1:
                raise ProduceError(f"The definitions have {len(factories)} Factories; this command needs exactly one")
            try:
                config = agent_routing.resolve(agents, root)
            except agent_routing.AgentsConfigError as error:
                raise ProduceError(str(error)) from error
            production, *_ = self._production(root, factories[0], recipe, config)
            self.directory.mkdir(parents=True, exist_ok=True)
            production.start(self.id, {name: Path(path).expanduser().resolve() for name, path in inputs.items()}, dict(choices))
            self._setup_path.write_text(json.dumps({"definitions": str(root), "definitions_name": definitions if definitions in DEFINITION_SETS else None, "factory": factories[0], "recipe": recipe, "agents": config.to_json()}, indent=2), encoding="utf-8")
        elif agents:
            raise ProduceError(f"The production '{self.id}' already exists: it keeps the agents it started with. Resume it without --agents")
        elif inputs or choices:
            raise ProduceError(f"The production '{self.id}' already exists: it takes no new inputs or choices. Resume it without them")
        production, *_ = self._open()
        with keep_awake():
            production.advance(self.id)
            self._repair(production)
        return self.progress()

    def _correction_environment(self, line: str) -> dict[str, str]:
        """Where the Skills of a Line that a person corrected find what was asked and what the Line had delivered before (`ATOM_CORRECTION`)."""
        path = self.directory / "corrections" / f"{line}.json"
        return {"ATOM_CORRECTION": str(path)} if path.is_file() else {}

    @alone
    def correct(self, fixes: Sequence[Mapping[str, str]], role: str, expected_line: str | None = None) -> dict[str, object]:
        """A person watched the video and says what is wrong and where: {"where": seconds or scene id, "kind": ..., "note": ..., "show": ...}.
        Which Line answers for each kind of defect is said by the set of definitions (`corrections.json`). That Line and what follows it are made again."""
        production, gate, artifacts, records = self._open()
        setup = json.loads(self._setup_path.read_text(encoding="utf-8"))
        definitions = self._definitions_of(setup)
        try:
            kinds = self.correction_kinds or json.loads((definitions / "corrections.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ProduceError("The set of definitions of this production does not say which Line corrects what (corrections.json)") from error
        unknown = sorted({fix["kind"] for fix in fixes} - set(kinds))
        if not fixes or unknown:
            raise ProduceError(f"A correction is one of: {', '.join(sorted(kinds))}" + (f"; not {', '.join(unknown)}" if unknown else ""))
        line_names = [str(item) for item in production._load(self.id)["lines"]]  # type: ignore[union-attr]
        lines = sorted({str(kinds[fix["kind"]]) for fix in fixes}, key=line_names.index)
        if len(lines) > 1:
            raise ProduceError("These corrections belong to different Lines (" + ", ".join(lines) + "): ask for one kind at a time")
        line = lines[0]
        if expected_line and expected_line != line:
            raise ProduceError(f"A '{fixes[0]['kind']}' correction belongs to the Line '{line}', not '{expected_line}'")
        findings = [{"target": self._scene_at(production, artifacts, fix["where"]), "defect": fix["kind"], "note": fix.get("note", ""), **({"show": fix["show"]} if fix.get("show") else {})} for fix in fixes]
        previous_run = production.run_of(self.id, line)
        delivered = production._delivered(line, previous_run) if production._latest(previous_run) is not None else {}
        reason = "; ".join(f"{item['target']}: {item['defect']}: {item['note']}" for item in findings)
        for run_id, stage_id, ref in production.decisions_wanted(self.id):  # a video that waits for its approval is rejected by the correction
            gate.record(run_id, stage_id, ref, False, role, reason, findings)
            self._record_feedback(run_id, stage_id, ref.artifact_id, False, role, reason, findings)
            if run_id == previous_run:
                # The Line that is corrected waits for this very decision: what was shown is what it delivered, so that the rest of it can be
                # kept, and its Run is closed by the rejection before it is made again.
                delivered = delivered or {name: ref for name in production.snapshots[line].stages[stage_id].outputs}
                production._coordinator(line).advance(run_id)
        if delivered:
            ref = next(iter(delivered.values()))
            self._record_feedback(previous_run, "correction", ref.artifact_id, False, role, reason, findings)
        path = self.directory / "corrections" / f"{line}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"findings": findings, "delivered": {name: str(artifacts.resolve(ref)) for name, ref in delivered.items()}}, indent=2), encoding="utf-8")
        previous = self._previous_work(records, production.snapshots[line], previous_run)
        before = {name: production._delivered(name, production.run_of(self.id, name)) for name in line_names if production._latest(production.run_of(self.id, name)) is not None}
        remade = production.reopen(self.id, line, reason, [{"gate": "correction", "reason": reason, "findings": findings, "previous": previous}])
        for name in remade[1:]:  # what follows was not refused: it is told what it delivered, so that it can keep what did not change
            (path.parent / f"{name}.json").write_text(json.dumps({"findings": [], "delivered": {key: str(artifacts.resolve(ref)) for key, ref in before.get(name, {}).items()}}, indent=2), encoding="utf-8")
        with keep_awake():
            production.advance(self.id)
            self._repair(production)
        return {**self.progress(), "corrected": findings, "made_again": remade}

    def _scene_at(self, production, artifacts, where: str) -> str:  # type: ignore[no-untyped-def]
        """The scene that a person points to, by its id or by the second of the video where it is seen."""
        try:
            second = float(where)
        except ValueError:
            return where
        for line in production._load(self.id)["lines"]:
            run = production.run_of(self.id, str(line))
            found = production._delivered(str(line), run).get("approved-timeline") if production._latest(run) is not None else None
            if found is None:
                continue
            scene_file = next(iter(sorted(Path(artifacts.resolve(found)).rglob("scene.json"))), None)
            if scene_file is None:
                break
            end = 0.0
            for scene in json.loads(scene_file.read_text(encoding="utf-8"))["scenes"]:
                end += float(scene["duration_seconds"])
                if 0 <= second < end:
                    return str(scene["id"])
            raise ProduceError(f"The video ends at {end:.1f} s; there is nothing at {where} s")
        raise ProduceError("This production has no approved timeline to find the second in; name the scene")

    @staticmethod
    def _wanted_entry(production, artifacts, states, run: str, stage_id: str, ref) -> dict[str, object]:  # type: ignore[no-untyped-def]
        """What waits for a person. With several documents to read or to give, they are all listed."""
        entry: dict[str, object] = {"run": run, "stage": stage_id, "artifact": ref.artifact_id, "type": ref.type, "path": str(artifacts.resolve(ref))}
        line = next(state.line for state in states if state.run == run)
        stage = production.snapshots[line].stages[stage_id]
        if len(stage.inputs) > 1 or len(stage.outputs) > 1:
            entry["inputs"] = [{"type": item.type, "path": str(artifacts.resolve(item))} for item in production._coordinator(line).gate_inputs(run, stage_id)]
            entry["outputs_to_give"] = list(stage.outputs)
        return entry

    def progress(self) -> dict[str, object]:
        production, _gate, artifacts, _records = self._open()
        states = production.advance_free(self.id)
        wanted = [self._wanted_entry(production, artifacts, states, run, stage, ref) for run, stage, ref in production.decisions_wanted(self.id)]
        statuses = [state.status for state in states]
        status = "failed" if "failed" in statuses else "done" if all(item == "done" for item in statuses) else "waiting" if wanted else "running"
        config = agent_routing.from_saved(json.loads(self._setup_path.read_text(encoding="utf-8")).get("agents"))

        def line_entry(state) -> dict[str, object]:  # type: ignore[no-untyped-def]
            entry: dict[str, object] = {"line": state.line, "status": state.status, "waiting_at": state.waiting_at}
            stage = production.snapshots[state.line].stages.get(state.waiting_at) if state.waiting_at else None
            if stage is not None and stage.executor == "agent":
                route = config.route_for(stage.id)
                entry["agent"] = {"cli": route.cli, "model": route.model or "default"}
            return entry

        result: dict[str, object] = {"production": self.id, "status": status, "lines": [line_entry(state) for state in states],
                                     "decisions_wanted": wanted, "agents": config.to_json(), "cost": self.cost()}
        evidence_problem = self._record_reports(production, artifacts, _records, states)
        if evidence_problem:
            result["evidence_error"] = evidence_problem
        problem = self._write_trace(production, artifacts, _records, states, _gate)
        if problem:
            result["trace_error"] = problem
        return result

    def _write_trace(self, production, artifacts, records, states, gate) -> str | None:  # type: ignore[no-untyped-def]
        """Write `trace.json` of the production (OTLP/JSON, one Run per Line) so that every run can be analysed and compared. A trace that cannot be written never stops a production."""
        try:
            journal = self._routing_journal()
            seen_events: set[str] = set()  # the events that a Skill left are counted once in the whole production
            spans_by_run = []
            revisions = production.revisions(self.id)
            revised = {str(item["run"]): item for item in revisions}
            superseded = {str(item["previous_run"]): item for item in revisions}
            history = [(str(item["previous_run"]), str(item["line"])) for item in revisions]  # a Run that failed stays in the trace, next to the one that replaced it
            for state in [*states, *(LineStateOf(run, line) for run, line in history)]:
                if not state.run:
                    continue
                extra = {(stage, number): {"aif.agent.cli": found["agent_cli"], "aif.agent.model": found["agent_model"]}
                         for (run, stage, number), found in journal.items() if run == state.run}
                stages = list(production.snapshots[state.line].line.stages)
                attempt_events = self._workspace_events(state.run, stages, records)
                for stage_id in stages:
                    for record in records.attempts(state.run, stage_id):
                        if record["executors"] and record["executors"][0].get("executor") == "human" and record["inputs"]:
                            extra.setdefault((stage_id, record["number"]), {}).update(self._human_attributes(records, artifacts, gate, state.run, [(item.run, list(production.snapshots[item.line].line.stages)) for item in states if item.run], stage_id, record))
                for stage_id in stages:
                    for record in records.attempts(state.run, stage_id):
                        extra.setdefault((stage_id, record["number"]), {}).update(self._executor_attributes(production.snapshots[state.line].stages[stage_id], record, state.run))
                snapshot = runtime_snapshot.read(self.directory / "records", state.run)
                trace = build_production_trace(records, artifacts, state.run, list(production.snapshots[state.line].line.stages), service_name="atom-factory", attempt_attributes=extra, seen_events=seen_events, attempt_events=attempt_events,
                                    run_attributes={"aif.runtime.digest": snapshot["digest"] if snapshot else None, **({"aif.run.revision": revised[state.run]["revision"], "aif.run.revises": revised[state.run]["previous_run"], "aif.run.revision_reason": revised[state.run]["reason"]} if state.run in revised else {}),
                                                    **({"aif.run.superseded_by": superseded[state.run]["run"]} if state.run in superseded else {})})
                spans_by_run.extend(trace["resourceSpans"])  # type: ignore[arg-type]
            (self.directory / "trace.json").write_text(json.dumps({"resourceSpans": spans_by_run}, indent=1), encoding="utf-8")
            return None
        except Exception as error:  # noqa: BLE001 - tracing is an observer
            return f"{type(error).__name__}: {error}"

    @alone
    def decide(self, approved: bool, role: str, reason: str = "", stage: str | None = None, findings: Sequence[Mapping[str, str]] = (), outputs: Mapping[str, Path] | None = None) -> dict[str, object]:
        """Record the decision of a person on what is waiting, and continue the production."""
        production, gate, _artifacts, _records = self._open()
        wanted = [item for item in production.decisions_wanted(self.id) if stage is None or item[1] == stage]
        if len(wanted) != 1:
            raise ProduceError("Nothing is waiting for a decision" if not wanted else f"{len(wanted)} decisions are waiting; name the Stage: " + ", ".join(item[1] for item in wanted))
        run_id, stage_id, ref = wanted[0]
        # Checked before the decision is written: a Run that cannot continue takes no decision.
        for state in production.advance_free(self.id):
            if state.run == run_id:
                production.guard(state.line, run_id, "running")
        line = next(state.line for state in production.advance_free(self.id) if state.run == run_id)
        self._check_documents(production.snapshots[line], stage_id, approved, outputs or {}, role, reason, Path(_artifacts.resolve(ref)))
        gate.record(run_id, stage_id, ref, approved, role, reason, findings, outputs)
        self._record_feedback(run_id, stage_id, ref.artifact_id, approved, role, reason, findings)
        with keep_awake():
            production.advance(self.id)
            self._repair(production)
        return self.progress()

    @staticmethod
    def _check_documents(snapshot, stage_id: str, approved: bool, outputs: Mapping[str, Path], role: str = "", reason: str = "", carried: Path | None = None) -> None:  # type: ignore[no-untyped-def]
        """Refuse documents that could not be accepted, before the decision is written: a decision is never replaced."""
        stage = snapshot.stages[stage_id]
        if not approved:
            if outputs:
                raise ProduceError("A rejection gives no documents")
            return
        if not outputs and len(stage.inputs) == 1 and len(stage.outputs) == 1:
            if carried is not None:
                _check_carried(snapshot, stage, role, reason, carried)
            return
        if set(outputs) != set(stage.outputs):
            raise ProduceError(f"Approving '{stage_id}' needs one document for each output: " + " ".join(f"--output {name}=FILE" for name in stage.outputs))
        problems = [f"{name}: {problem}" for name, path in outputs.items() for problem in contract_problems(snapshot.artifacts[name], Path(path))]
        if problems:
            raise ProduceError("The documents do not meet their contracts: " + "; ".join(problems))

    @property
    def evidence(self) -> EvidenceStore:
        return EvidenceStore(self.directory / "records")

    def _record_feedback(self, run_id: str, stage_id: str, artifact_id: str, approved: bool, role: str, reason: str, findings: Sequence[Mapping[str, str]]) -> None:
        """What a person decided about an Artifact, as Evidence. The record only points; what was said is in the file it points to."""
        at = now()
        digest, location = self.evidence.keep_detail(run_id, {"stage": stage_id, "approved": approved, "role": role, "reason": reason, "findings": [dict(item) for item in findings], "decided_at": at})
        self.evidence.append(run_id, {"id": f"feedback-{digest[:32]}", "artifact": artifact_id, "kind": "human_feedback", "recorded_at": at, "location": f"records/{location}"})

    def _record_reports(self, production, artifacts, records, states) -> str | None:  # type: ignore[no-untyped-def]
        """Point to each report that an accepted attempt made, and to each attempt that was rejected or failed (it made no Artifact, so the Attempt is the target).
        It is safe to call again: what has its record is left alone."""
        try:
            replaced = [LineStateOf(str(item["previous_run"]), str(item["line"])) for item in production.revisions(self.id)]
            for state in [*states, *replaced]:
                for stage_id in production.snapshots[state.line].line.stages if state.run else ():
                    for attempt in records.attempts(state.run, stage_id):
                        failure = f"failure-{stage_id}-{attempt['number']}"
                        if attempt["outcome"] != "accepted" and attempt["executors"][0]["executor"] != "human" and not self.evidence.exists(state.run, failure):
                            location = f"records/{state.run}/records/attempt/{stage_id}/{attempt['number']:06d}.json"
                            self.evidence.append(state.run, {"id": failure, "attempt": {"run": state.run, "stage": stage_id, "number": attempt["number"]}, "kind": "failure_report",
                                                             "recorded_at": attempt.get("ended_at", attempt["started_at"]), "location": location})
                        for artifact_id in attempt["outputs"] if attempt["outcome"] == "accepted" else ():
                            ref = artifacts.get(state.run, artifact_id)
                            kind = self._evidence_kinds.get(ref.type)
                            if kind and not self.evidence.exists(state.run, f"report-{ref.artifact_id}"):
                                location = Path(artifacts.resolve(ref)).resolve().relative_to(self.directory).as_posix()
                                self.evidence.append(state.run, {"id": f"report-{ref.artifact_id}", "artifact": ref.artifact_id, "kind": kind, "recorded_at": attempt.get("ended_at", attempt["started_at"]), "location": location})
            return None
        except (EvidenceError, OSError, ValueError) as error:
            return f"{type(error).__name__}: {error}"

    def evidence_of(self, run_id: str | None = None, artifact_id: str | None = None) -> dict[str, object]:
        """The Evidence of the production: of one Run, about one Artifact, or all of it."""
        production, *_ = self._open()
        if artifact_id:
            found = [item for item in self.evidence.for_artifact(artifact_id) if run_id is None or item in self.evidence.for_run(run_id)]
            return {"production": self.id, "artifact": artifact_id, "evidence": found}
        replaced = [str(item["previous_run"]) for item in production.revisions(self.id)]
        runs = [run_id] if run_id else [state.run for state in production.advance_free(self.id) if state.run] + replaced
        return {"production": self.id, "runs": {run: self.evidence.for_run(run) for run in runs}}

    def _workspace_events(self, run: str, stages: list[str], records) -> dict[tuple[str, int], list[dict[str, object]]]:  # type: ignore[no-untyped-def]
        """What a Skill wrote in `trace-events.json` of the workspace of its attempt: render provider and transfer, loudness before and after, and the like."""
        found: dict[tuple[str, int], list[dict[str, object]]] = {}
        for stage_id in stages:
            for record in records.attempts(run, stage_id):
                path = self.directory / "records" / run / "events" / stage_id / f"{record['number']:03d}.json"
                try:
                    events = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
                except (OSError, ValueError):
                    events = []
                if events:
                    found[(stage_id, record["number"])] = [item for item in events if isinstance(item, dict)]
        return found

    def _executor_attributes(self, stage, record, run: str) -> dict[str, object]:  # type: ignore[no-untyped-def]
        """The executor that the Stage declares next to the one that the attempt really used (they differ when an input is refused), and the model that answered."""
        entry = record["executors"][-1]
        found: dict[str, object] = {"aif.executor.declared": stage.executor, "aif.executor.observed": entry["executor"], "aif.executor.outcome": entry["result"],
                                    "aif.executor.outcome_reason": entry.get("reason"), "aif.skills": ",".join(entry.get("skills", [])) or None}
        try:
            answer = json.loads((self.directory / "agents" / f"{run}--{stage.id}--{record['number']}.response.json").read_text(encoding="utf-8"))
            models = json.loads(answer["stdout"]).get("modelUsage", {})
            found["aif.agent.model_used"] = ",".join(sorted(models)) or None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        return found

    @staticmethod
    def _human_attributes(records, artifacts, gate, run, lines, stage_id, record) -> dict[str, object]:  # type: ignore[no-untyped-def]
        """What a person decided and how long the production waited for them: from the moment that the input was ready to the moment of the decision."""
        decision = gate.extras(run, stage_id, gate_subject([artifacts.get(run, item) for item in record["inputs"]])) or None
        if decision is None:
            return {}
        found: dict[str, object] = {"aif.human.decided_at": decision.get("decided_at")}
        if decision.get("findings"):
            found["aif.human.findings"] = "; ".join(f"{item.get('target')}:{item.get('defect')}" for item in decision["findings"])
            found["aif.human.finding_count"] = len(decision["findings"])
        ready = [made.get("ended_at") for other_run, other_stages in lines for other in other_stages for made in records.attempts(other_run, other) if record["inputs"][0] in made["outputs"] and made["outcome"] == "accepted"]
        if decision.get("decided_at") and ready and ready[-1]:
            moment = "%Y-%m-%dT%H:%M:%SZ"
            found["aif.human.wait_seconds"] = int((datetime.strptime(decision["decided_at"], moment) - datetime.strptime(ready[-1], moment)).total_seconds())
        return found

    def _routing_journal(self) -> dict[tuple[str, str, int], dict[str, str]]:
        found: dict[tuple[str, str, int], dict[str, str]] = {}
        if self._journal_path.is_file():
            for line in self._journal_path.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                    found[(entry["run"], entry["stage"], int(entry["attempt"]))] = {"agent_cli": entry["agent_cli"], "agent_model": entry["agent_model"]}
                except (ValueError, KeyError, TypeError):
                    continue
        return found

    def cost(self) -> dict[str, object]:
        """What the Skills reported, by Stage. The total adds only what was reported: `complete` says whether every Skill reported, and an attempt that did not is counted in `attempts_without_cost`, never as zero."""
        production, _gate, _artifacts, records = self._open()
        routing = self._routing_journal()
        stages: list[dict[str, object]] = []
        total, tokens, unknown = 0.0, {"input": 0, "output": 0}, 0
        currencies: set[str] = set()
        calls: list[Mapping[str, Any]] = []
        # Everything that was spent counts, also in a Run that a revision replaced: a revision makes the work again, it does not make the first cost disappear.
        replaced = [LineStateOf(str(item["previous_run"]), str(item["line"])) for item in production.revisions(self.id)]
        for state in [*production.advance_free(self.id), *replaced]:
            if state.run is None:
                continue
            for stage_id in production.snapshots[state.line].line.stages:
                for attempt in records.attempts(state.run, stage_id):
                    item: dict[str, object] = {"line": state.line, "run": state.run, "stage": stage_id, "attempt": attempt["number"], "outcome": attempt["outcome"], "seconds": _seconds(attempt)}
                    item.update(routing.get((state.run, stage_id, attempt["number"]), {}))
                    heard = _calls_of(self.directory / "records", state.run, stage_id, int(attempt["number"]))
                    calls.extend(heard)
                    cost = attempt.get("cost")
                    if cost is None and heard:  # a Skill that failed or was stopped reports nothing, but the calls of `claude` that it made were written as they happened
                        cost = {"amount": round(sum(float(call.get("cost_usd") or 0.0) for call in heard), 6), "currency": "USD"}
                        item["cost_from_events"] = True
                    if cost is not None:
                        item["cost"] = cost
                        total += float(cost["amount"])
                        currencies.add(str(cost["currency"]))
                    elif attempt["executors"] and attempt["executors"][0]["executor"] != "human":
                        unknown += 1
                    if "tokens" in attempt:
                        item["tokens"] = attempt["tokens"]
                        tokens = {name: tokens[name] + attempt["tokens"][name] for name in tokens}
                    stages.append(item)
        report: dict[str, object] = {"stages": stages, "tokens": tokens, "attempts_without_cost": unknown, "complete": unknown == 0, "claude_cli_calls": _summary_of(calls)}
        if len(currencies) <= 1:
            report["total"] = {"amount": round(total, 6), "currency": next(iter(currencies), "USD")}
        else:
            report["total"] = None
        return report


def _calls_of(records_root: Path, run: str, stage: str, attempt: int) -> list[Mapping[str, Any]]:
    """The calls of the `claude` CLI that a Skill made in one attempt (`claude.call` events: purpose, model, cost, tokens with the cache apart)."""
    try:
        events = json.loads((records_root / run / "events" / stage / f"{attempt:03d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{**item["attributes"], "run": run, "stage": stage} for item in events if isinstance(item, dict) and item.get("name") == "claude.call" and isinstance(item.get("attributes"), dict)]


def _summary_of(calls: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    """What the calls of `claude` that Skills made spent, by purpose. The cost of an accepted Stage already counts them; this says where it went."""
    by_purpose: dict[str, dict[str, float]] = {}
    tokens = {"input": 0, "cache_creation": 0, "cache_read": 0, "output": 0}
    for call in calls:
        row = by_purpose.setdefault(str(call.get("purpose")), {"calls": 0, "cost_usd": 0.0, "seconds": 0.0, "unanswered": 0})
        row["calls"] += 1
        row["cost_usd"] = round(row["cost_usd"] + float(call.get("cost_usd") or 0.0), 6)
        row["seconds"] = round(row["seconds"] + float(call.get("seconds") or 0.0), 1)
        row["unanswered"] += 0 if call.get("answered", True) else 1
        for name in tokens:
            tokens[name] += int(call.get(f"tokens_{name}") or 0)
    return {"calls": len(calls), "cost": {"amount": round(sum(row["cost_usd"] for row in by_purpose.values()), 6), "currency": "USD"}, "tokens": tokens, "by_purpose": by_purpose}


def _seconds(attempt: Mapping[str, object]) -> int | None:
    from datetime import datetime

    try:
        return int((datetime.fromisoformat(str(attempt["ended_at"]).replace("Z", "+00:00")) - datetime.fromisoformat(str(attempt["started_at"]).replace("Z", "+00:00"))).total_seconds())
    except (KeyError, ValueError):
        return None


def _check_carried(snapshot, stage, role: str, reason: str, carried: Path) -> None:  # type: ignore[no-untyped-def]
    """Refuse an approval whose input cannot become the output: what the decision fills is added first."""
    before, after = snapshot.artifacts[stage.inputs[0]], snapshot.artifacts[stage.outputs[0]]
    name = stage.outputs[0]
    if "reason" in after.from_decision.values() and not reason.strip():
        raise ProduceError(f"Approving '{stage.id}' needs --reason: '{name}' records it")
    text = filled_from_decision(carried, after.from_decision, True, role, reason) if after.from_decision else None
    with tempfile.TemporaryDirectory() as temporary:
        content = carried
        if text is not None:
            content = Path(temporary) / "content.json"
            content.write_text(text, encoding="utf-8")
        problems = ["its format differs from the input"] if before.format != after.format else contract_problems(after, content)
    if problems:
        raise ProduceError(f"Approving '{stage.id}' cannot make '{name}' from its input: {'; '.join(problems)}. Give it with --output {name}=FILE")


def parse_pairs(items: Sequence[str], what: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for item in items:
        name, separator, value = item.partition("=")
        if not separator or not name or not value:
            raise ProduceError(f"{what} '{item}' must look like name=value")
        if name in pairs:
            raise ProduceError(f"{what} '{name}' is given twice")
        pairs[name] = value
    return pairs


def list_definitions() -> dict[str, object]:
    """The sets of definitions that Atom knows, with the Lines and the recipes of each Factory they hold."""
    sets = []
    for name, root in sorted(DEFINITION_SETS.items()):
        factories = []
        for folder in sorted(path for path in (root / "factories").iterdir() if path.is_dir()):
            lines = []
            for path in sorted((folder / "lines").glob("*.yaml")):
                snapshot = load_definitions(root, folder.name, path.stem)
                lines.append({"id": snapshot.line.id, "inputs": list(snapshot.line.inputs), "outputs": list(snapshot.line.outputs)})
            factories.append({"id": folder.name, "lines": lines, "recipes": sorted(path.stem for path in (folder / "recipes").glob("*.yaml"))})
        sets.append({"definitions": name, "factories": factories})
    return {"sets": sets}
