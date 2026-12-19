"""Produce with a Factory in the Core format from the command line: start or resume a production, decide, look and count the cost.

A production lives in one directory, `<root>/<production id>/`: its records, its store of Artifact instances, the decisions of
people and a `production.json` that says which definitions and recipe it uses, so that every later command needs only the id.
"""

from __future__ import annotations

from contextlib import contextmanager
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from datetime import datetime
from typing import Callable, Mapping, Sequence

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Executors
from factory_core.definitions import Snapshot, load_definitions, validate_identifier
from factory_core.trace import build_trace
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions
from factory_core.gates import FileHumanGate
from factory_core.production import Production
from factory_core.recipe import load_recipe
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


class Clock:
    def now_unix_nano(self) -> int:
        return time.time_ns()


def login_identity() -> dict[str, str]:
    """The agent CLI finds its login in the keychain by user name. The user name is passed, and no secret."""
    return {name: os.environ[name] for name in ("USER", "LOGNAME") if name in os.environ}


def real_executors(snapshot: Snapshot, artifacts: FileArtifactStore, gate: FileHumanGate, agents: agent_routing.AgentsConfig | None = None, journal: Callable[..., None] | None = None, transcript: Callable[..., None] | None = None) -> Executors:
    # A Skill is a program of its own folder. It finds `atom_skill` and `atom_media` through the one path that is set here.
    logic = CommandSkillExecutor(commands_from_definitions(snapshot), artifacts, timeout_seconds=1800, environment={"PYTHONPATH": str(REPOSITORY)})
    agent = agent_routing.build_executor(agents or agent_routing.AgentsConfig(), artifacts, environment=login_identity(), on_execute=journal, on_transcript=transcript)
    return Executors(logic=logic, agent=agent, human=gate)


def definitions_root(name_or_path: str) -> Path:
    root = DEFINITION_SETS.get(name_or_path) or Path(name_or_path).expanduser().resolve()
    if not (root / "factories").is_dir():
        raise ProduceError(f"'{name_or_path}' is not a set of definitions: it has no factories/ directory. Known sets: {', '.join(sorted(DEFINITION_SETS))}")
    return root


class Workbench:
    """One production: where it lives and what it uses."""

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

    def _record_transcript(self, request, prompt: str, stdout: str, stderr: str, returncode: int) -> None:  # type: ignore[no-untyped-def]
        """What each agent was asked and what it answered, kept beside the production (agents/<run>--<stage>--<attempt>.*), to compare one prompt with another."""
        folder = self.directory / "agents"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{request.run_id}--{request.stage_id}--{request.attempt}"
        (folder / f"{name}.prompt.txt").write_text(prompt, encoding="utf-8")
        (folder / f"{name}.response.json").write_text(json.dumps({"returncode": returncode, "stdout": stdout, "stderr": stderr}, indent=1), encoding="utf-8")

    def _executors(self, snapshot: Snapshot, artifacts: FileArtifactStore, gate: FileHumanGate, config: agent_routing.AgentsConfig) -> Executors:
        accepted = inspect.signature(self.executors_for).parameters
        extra = {name: value for name, value in (("agents", config), ("journal", self._record_routing), ("transcript", self._record_transcript)) if name in accepted}
        return self.executors_for(snapshot, artifacts, gate, **extra)

    def _production(self, definitions: Path, factory: str, recipe: str, config: agent_routing.AgentsConfig | None = None) -> tuple[Production, FileHumanGate, FileArtifactStore, RecordStore]:
        config = config or agent_routing.AgentsConfig()
        folder = definitions / "factories" / factory
        snapshots = {path.stem: load_definitions(definitions, factory, path.stem) for path in sorted((folder / "lines").glob("*.yaml"))}
        try:
            agent_routing.validate_against(config, snapshots)
        except agent_routing.AgentsConfigError as error:
            raise ProduceError(str(error)) from error
        records, artifacts, gate = RecordStore(self.directory / "records"), FileArtifactStore(self.directory / "store"), FileHumanGate(self.directory / "gates")
        production = Production(load_recipe(folder / "recipes" / f"{recipe}.yaml"), snapshots, records, artifacts, lambda snapshot: self._executors(snapshot, artifacts, gate, config), Clock(), self.directory / "workspaces", keep_workspaces=False)
        return production, gate, artifacts, records

    def _open(self):  # type: ignore[no-untyped-def]
        if not self._setup_path.is_file():
            raise ProduceError(f"There is no production '{self.id}' in {self.directory.parent}")
        setup = json.loads(self._setup_path.read_text(encoding="utf-8"))
        root = Path(setup["definitions"])
        if not root.is_dir() and setup.get("definitions_name") in DEFINITION_SETS:
            root = DEFINITION_SETS[setup["definitions_name"]]  # the install moved (an upgrade): the set is found again by its name, and the digest still says if it changed
        return self._production(root, setup["factory"], setup["recipe"], agent_routing.from_saved(setup.get("agents")))

    # -- the commands -------------------------------------------------------------------------------------------------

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
        return self.progress()

    def progress(self) -> dict[str, object]:
        production, _gate, artifacts, _records = self._open()
        states = production.advance_free(self.id)
        wanted = [{"run": run, "stage": stage, "artifact": ref.artifact_id, "type": ref.type, "path": str(artifacts.resolve(ref))} for run, stage, ref in production.decisions_wanted(self.id)]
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
            for state in states:
                if not state.run:
                    continue
                extra = {(stage, number): {"aif.agent.cli": found["agent_cli"], "aif.agent.model": found["agent_model"]}
                         for (run, stage, number), found in journal.items() if run == state.run}
                stages = list(production.snapshots[state.line].line.stages)
                for stage_id in stages:
                    for record in records.attempts(state.run, stage_id):
                        if record["executors"] and record["executors"][0].get("executor") == "human" and record["inputs"]:
                            extra.setdefault((stage_id, record["number"]), {}).update(self._human_attributes(records, artifacts, gate, state.run, [(item.run, list(production.snapshots[item.line].line.stages)) for item in states if item.run], stage_id, record))
                trace = build_trace(records, artifacts, state.run, list(production.snapshots[state.line].line.stages), service_name="atom-factory", attempt_attributes=extra, seen_events=seen_events)
                spans_by_run.extend(trace["resourceSpans"])  # type: ignore[arg-type]
            (self.directory / "trace.json").write_text(json.dumps({"resourceSpans": spans_by_run}, indent=1), encoding="utf-8")
            return None
        except Exception as error:  # noqa: BLE001 - tracing is an observer
            return f"{type(error).__name__}: {error}"

    def decide(self, approved: bool, role: str, reason: str = "", stage: str | None = None, findings: Sequence[Mapping[str, str]] = ()) -> dict[str, object]:
        """Record the decision of a person on what is waiting, and continue the production."""
        production, gate, _artifacts, _records = self._open()
        wanted = [item for item in production.decisions_wanted(self.id) if stage is None or item[1] == stage]
        if len(wanted) != 1:
            raise ProduceError("Nothing is waiting for a decision" if not wanted else f"{len(wanted)} decisions are waiting; name the Stage: " + ", ".join(item[1] for item in wanted))
        run_id, stage_id, ref = wanted[0]
        gate.record(run_id, stage_id, ref, approved, role, reason, findings)
        with keep_awake():
            production.advance(self.id)
        return self.progress()

    @staticmethod
    def _human_attributes(records, artifacts, gate, run, lines, stage_id, record) -> dict[str, object]:  # type: ignore[no-untyped-def]
        """What a person decided and how long the production waited for them: from the moment that the input was ready to the moment of the decision."""
        decision = gate.decision(run, stage_id, artifacts.get(run, record["inputs"][0]))
        if decision is None:
            return {}
        found: dict[str, object] = {"aif.human.decided_at": decision.decided_at}
        if decision.findings:
            found["aif.human.findings"] = "; ".join(f"{item.get('target')}:{item.get('defect')}" for item in decision.findings)
            found["aif.human.finding_count"] = len(decision.findings)
        ready = [made.get("ended_at") for other_run, other_stages in lines for other in other_stages for made in records.attempts(other_run, other) if record["inputs"][0] in made["outputs"] and made["outcome"] == "accepted"]
        if decision.decided_at and ready and ready[-1]:
            moment = "%Y-%m-%dT%H:%M:%SZ"
            found["aif.human.wait_seconds"] = int((datetime.strptime(decision.decided_at, moment) - datetime.strptime(ready[-1], moment)).total_seconds())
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
        for state in production.advance_free(self.id):
            if state.run is None:
                continue
            for stage_id in production.snapshots[state.line].line.stages:
                for attempt in records.attempts(state.run, stage_id):
                    item: dict[str, object] = {"line": state.line, "stage": stage_id, "attempt": attempt["number"], "outcome": attempt["outcome"], "seconds": _seconds(attempt)}
                    item.update(routing.get((state.run, stage_id, attempt["number"]), {}))
                    cost = attempt.get("cost")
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
        report: dict[str, object] = {"stages": stages, "tokens": tokens, "attempts_without_cost": unknown, "complete": unknown == 0}
        if len(currencies) <= 1:
            report["total"] = {"amount": round(total, 6), "currency": next(iter(currencies), "USD")}
        else:
            report["total"] = None
        return report


def _seconds(attempt: Mapping[str, object]) -> int | None:
    from datetime import datetime

    try:
        return int((datetime.fromisoformat(str(attempt["ended_at"]).replace("Z", "+00:00")) - datetime.fromisoformat(str(attempt["started_at"]).replace("Z", "+00:00"))).total_seconds())
    except (KeyError, ValueError):
        return None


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
