"""Lifecycle scenarios of the runtime core, on a toy Factory with no business domain."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from typing import Callable, Mapping, Sequence
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, DefinitionChangedError, Executors, RecoveryPolicy, RunStateError
from factory_core.definitions import DefinitionError, Snapshot, load_definitions
from factory_core.ports import ArtifactRef, CriterionVerdict, GateDecision, SkillRequest, SkillResult
from factory_core.records import RecordStore
from factory_core.scheduler import downstream, ready

FIXTURE = Path(__file__).parent / "fixtures" / "toy_factory"
EPOCH = int(datetime(2026, 12, 12, 10, 0, 0, tzinfo=timezone.utc).timestamp() * 1e9)


class FakeClock:
    def __init__(self) -> None:
        self.tick = 0

    def now_unix_nano(self) -> int:
        self.tick += 1
        return EPOCH + self.tick * 1_000_000_000


class Rig:
    """A coordinator wired to scripted executors, with every call counted."""

    def __init__(self, root: Path, definitions: Path = FIXTURE, policy: RecoveryPolicy = RecoveryPolicy(), agent: bool = True) -> None:
        self.root = root
        self.records = RecordStore(root / "records")
        self.artifacts = FileArtifactStore(root / "store")
        self.calls: list[str] = []
        self.agent_calls: list[tuple[str, tuple[str, ...]]] = []
        self.decisions: dict[str, GateDecision | None] = {}
        self.logic_behaviour: dict[str, Callable[[SkillRequest], SkillResult]] = {"outline.structure": self.outline, "package.assemble": self.package}
        self.agent_behaviour: Callable[[SkillRequest], SkillResult] = self.draft
        self.snapshot: Snapshot = load_definitions(definitions, "toy", "brief-to-package")
        self.policy, self.use_agent, self.definitions = policy, agent, definitions
        self.clock = FakeClock()
        self.coordinator = self.build()
        brief = root / "brief.json"
        brief.write_text(json.dumps({"topic": "tea"}), encoding="utf-8")
        self.brief = brief

    def build(self, snapshot: Snapshot | None = None) -> Coordinator:
        executors = Executors(logic=self, agent=self if self.use_agent else None, human=self)  # type: ignore[arg-type]
        return Coordinator(snapshot or self.snapshot, self.records, self.artifacts, executors, self.clock, self.root / "work", self.policy)

    # -- the ports, played by the rig --------------------------------------
    def execute(self, request: SkillRequest, instructions: str | None = None, allowed_skills: Sequence[str] | None = None) -> SkillResult:
        if instructions is not None:
            self.agent_calls.append((instructions, tuple(allowed_skills or ())))
            return self.agent_behaviour(request)
        self.calls.append(request.skill_id)
        return self.logic_behaviour[request.skill_id](request)

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision | None:
        return self.decisions.get(gate_id)

    # -- behaviours -----------------------------------------------------------
    def read(self, request: SkillRequest) -> dict:
        return json.loads(self.artifacts.resolve(request.inputs[0]).read_text(encoding="utf-8"))

    def write(self, request: SkillRequest, name: str, value: object) -> Path:
        path = request.workspace / f"{name}.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def outline(self, request: SkillRequest) -> SkillResult:
        brief = self.read(request)
        return SkillResult({"outline": self.write(request, "outline", {"sections": [brief["topic"], "summary"]})}, [CriterionVerdict("outline-has-sections", True)])

    def draft(self, request: SkillRequest) -> SkillResult:
        sections = self.read(request)["sections"]
        return SkillResult({"draft": self.write(request, "draft", {"text": " ".join(sections)})}, [CriterionVerdict("draft-follows-outline", True)])

    def package(self, request: SkillRequest) -> SkillResult:
        return SkillResult({"package": self.write(request, "package", {"files": [self.read(request)["text"]]})}, [CriterionVerdict("package-complete", True)])

    # -- helpers --------------------------------------------------------------
    def start(self) -> str:
        return self.coordinator.start({"brief": self.brief}, run_id="run-1")

    def approve(self) -> None:
        self.decisions["draft.review"] = GateDecision(True, "editor", "good")

    def stage_status(self, stage: str) -> str:
        return self.records.latest_stage_execution("run-1", stage)["status"]  # type: ignore[index]

    def outcomes(self, stage: str) -> list[str]:
        return [record["outcome"] for record in self.records.attempts("run-1", stage)]


def rig_in(test: unittest.TestCase, **kwargs: object) -> Rig:
    directory = TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return Rig(Path(directory.name), **kwargs)  # type: ignore[arg-type]


class HappyPathAndWaiting(unittest.TestCase):
    def test_a_line_runs_to_done_and_every_record_is_valid_and_complete(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        run = rig.coordinator.advance(run_id)
        self.assertEqual(run["status"], "done")
        self.assertIn("ended_at", run)
        self.assertEqual([record["status"] for record in rig.records.run_history(run_id)], ["requested", "running", "done"])
        for stage in rig.snapshot.line.stages:
            self.assertEqual(rig.stage_status(stage), "done")
            self.assertEqual(rig.outcomes(stage), ["accepted"])
        package = rig.artifacts.get(run_id, rig.records.attempts(run_id, "package.build")[0]["outputs"][0])
        self.assertEqual(json.loads(rig.artifacts.resolve(package).read_text(encoding="utf-8")), {"files": ["tea summary"]})
        self.assertEqual(rig.records.latest_run(run_id)["definition_digest"], rig.snapshot.digest)

    def test_a_human_gate_makes_the_run_wait_and_the_decision_lets_it_continue(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        waiting = rig.coordinator.advance(run_id)
        self.assertEqual((waiting["status"], waiting["wait_reason"]), ("running", "draft.review"))
        self.assertEqual(rig.records.attempts(run_id, "draft.review"), [])
        self.assertEqual(rig.stage_status("draft.review"), "running")
        again = rig.coordinator.advance(run_id)
        self.assertEqual(again["wait_reason"], "draft.review")
        rig.approve()
        done = rig.coordinator.advance(run_id)
        self.assertEqual(done["status"], "done")
        self.assertNotIn("wait_reason", done)
        entry = rig.records.attempts(run_id, "draft.review")[0]["executors"][0]
        self.assertEqual((entry["executor"], entry["result"], entry["role"]), ("human", "approve", "editor"))

    def test_the_approved_input_is_carried_forward_as_the_output_of_the_gate(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        attempt = rig.records.attempts(run_id, "draft.review")[0]
        approved = rig.artifacts.get(run_id, attempt["outputs"][0])
        draft = rig.artifacts.get(run_id, attempt["inputs"][0])
        self.assertEqual((approved.type, draft.type), ("approved-draft", "draft"))
        self.assertEqual(approved.sha256, draft.sha256)

    def test_a_rejection_by_a_person_fails_the_run_and_nothing_downstream_runs(self) -> None:
        rig = rig_in(self)
        rig.decisions["draft.review"] = GateDecision(False, "editor", "not ready")
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        self.assertEqual(rig.outcomes("draft.review"), ["rejected"])
        self.assertEqual(rig.stage_status("draft.review"), "failed")
        self.assertEqual(rig.calls, ["outline.structure"])


class FailureAndRecovery(unittest.TestCase):
    def test_a_rejected_attempt_is_retried_within_the_policy_and_then_accepted(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=2))
        rig.approve()
        state = {"calls": 0}

        def flaky(request: SkillRequest) -> SkillResult:
            state["calls"] += 1
            return rig.outline(request) if state["calls"] > 1 else SkillResult({"outline": rig.write(request, "outline", {"sections": []})}, [CriterionVerdict("outline-has-sections", False, "empty")])

        rig.logic_behaviour["outline.structure"] = flaky
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        self.assertEqual(rig.outcomes("outline.make"), ["rejected", "accepted"])
        self.assertIn("empty", rig.records.attempts(run_id, "outline.make")[0]["executors"][-1]["reason"])  # type: ignore[operator]

    def test_retries_that_run_out_fail_the_stage_and_the_run_and_nothing_downstream_runs(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=2))
        rig.logic_behaviour["outline.structure"] = lambda request: SkillResult({"outline": rig.write(request, "outline", {"sections": []})}, [CriterionVerdict("outline-has-sections", False)])
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        self.assertEqual(rig.outcomes("outline.make"), ["rejected", "rejected"])
        self.assertEqual(rig.stage_status("outline.make"), "failed")
        self.assertEqual(rig.agent_calls, [])
        self.assertEqual(rig.records.stage_history(run_id, "draft.write"), [])

    def test_an_unexpected_exception_ends_the_attempt_and_the_run_with_the_reason(self) -> None:
        rig = rig_in(self)

        def boom(request: SkillRequest) -> SkillResult:
            raise KeyError("missing")

        rig.logic_behaviour["outline.structure"] = boom
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        entry = rig.records.attempts(run_id, "outline.make")[0]["executors"][0]
        self.assertIn("unexpected KeyError", entry["reason"])  # type: ignore[operator]
        self.assertEqual(rig.outcomes("outline.make"), ["failed"])

    def test_an_executor_that_says_it_does_not_cover_the_case_is_recorded_as_such(self) -> None:
        rig = rig_in(self)
        rig.logic_behaviour["outline.structure"] = lambda request: SkillResult({}, not_covered="the brief is in a language I cannot read")
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        entry = rig.records.attempts(run_id, "outline.make")[0]["executors"][0]
        self.assertEqual((entry["executor"], entry["result"]), ("logic", "not_covered"))
        self.assertIn("cannot read", entry["reason"])  # type: ignore[operator]

    def test_a_stage_that_needs_an_agent_is_refused_and_not_simulated_when_none_is_configured(self) -> None:
        rig = rig_in(self, agent=False)
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        entry = rig.records.attempts(run_id, "draft.write")[0]["executors"][0]
        self.assertEqual((entry["executor"], entry["result"]), ("agent", "not_covered"))
        self.assertIn("no agent executor", entry["reason"])  # type: ignore[operator]

    def test_an_output_that_is_missing_or_breaks_its_contract_is_rejected_and_not_registered(self) -> None:
        for name, behaviour in {
            "missing": lambda request: SkillResult({}, [CriterionVerdict("outline-has-sections", True)]),
            "no required field": lambda request: SkillResult({"outline": rig.write(request, "outline", {"other": 1})}, [CriterionVerdict("outline-has-sections", True)]),
            "no verdict": lambda request: SkillResult({"outline": rig.write(request, "outline", {"sections": ["a"]})}, []),
        }.items():
            with self.subTest(name):
                rig = rig_in(self)
                rig.logic_behaviour["outline.structure"] = behaviour
                run_id = rig.start()
                self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
                attempt = rig.records.attempts(run_id, "outline.make")[0]
                self.assertEqual((attempt["outcome"], attempt["outputs"]), ("rejected", []))


class ClosedSkillSet(unittest.TestCase):
    def test_an_agent_receives_exactly_the_skills_the_stage_declares_and_their_instructions(self) -> None:
        rig = rig_in(self)
        rig.approve()
        rig.coordinator.advance(rig.start())
        self.assertEqual(len(rig.agent_calls), 1)
        instructions, allowed = rig.agent_calls[0]
        self.assertEqual(allowed, ("draft.compose",))
        self.assertIn("one paragraph for each section", instructions)

    def test_logic_runs_only_the_skills_the_stage_declares_and_in_order(self) -> None:
        rig = rig_in(self)
        rig.approve()
        rig.coordinator.advance(rig.start())
        self.assertEqual(rig.calls, ["outline.structure", "package.assemble"])


class ResumeAndChange(unittest.TestCase):
    def test_a_new_coordinator_resumes_a_waiting_run_without_repeating_finished_stages(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.calls, ["outline.structure"])
        rig.approve()
        restarted = rig.build()
        self.assertEqual(restarted.advance(run_id)["status"], "done")
        self.assertEqual(rig.calls, ["outline.structure", "package.assemble"])
        self.assertEqual(len(rig.agent_calls), 1)

    def test_a_definition_that_changed_during_the_run_stops_the_run(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        changed = rig.root / "definitions"
        shutil.copytree(FIXTURE, changed)
        stage = changed / "factories/toy/stages/outline.make.yaml"
        stage.write_text(stage.read_text(encoding="utf-8").replace("with sections", "with many sections"), encoding="utf-8")
        snapshot = load_definitions(changed, "toy", "brief-to-package")
        self.assertNotEqual(snapshot.digest, rig.snapshot.digest)
        with self.assertRaises(DefinitionChangedError):
            rig.build(snapshot).advance(run_id)

    def test_a_finished_run_is_not_executed_again(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        before = list(rig.calls)
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        self.assertEqual(rig.calls, before)

    def test_rerunning_a_stage_makes_a_new_attempt_and_the_stages_after_it_rerun_only_if_their_input_changed(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        rig.coordinator.rerun_stage(run_id, "outline.make", "check the outline again")
        rig.approve()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        self.assertEqual(rig.outcomes("outline.make"), ["accepted", "accepted"])
        self.assertEqual(len(rig.agent_calls), 1)
        self.assertEqual(rig.outcomes("draft.write"), ["accepted"])

    def test_a_changed_output_makes_the_stages_after_it_stale_and_they_run_again(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        version = {"n": 0}

        def different(request: SkillRequest) -> SkillResult:
            version["n"] += 1
            return SkillResult({"outline": rig.write(request, "outline", {"sections": [f"v{version['n']}"]})}, [CriterionVerdict("outline-has-sections", True)])

        rig.logic_behaviour["outline.structure"] = different
        rig.coordinator.rerun_stage(run_id, "outline.make", "the outline was wrong")
        rig.approve()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        self.assertEqual(rig.outcomes("draft.write"), ["accepted", "accepted"])
        self.assertEqual(len(rig.agent_calls), 2)
        self.assertEqual(rig.outcomes("package.build"), ["accepted"])

    def test_rerun_needs_a_running_run_a_known_stage_and_a_reason(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        with self.assertRaises(RunStateError):
            rig.coordinator.rerun_stage(run_id, "outline.make", "x")
        rig.coordinator.advance(run_id)
        for stage, reason in (("nope", "x"), ("outline.make", " ")):
            with self.assertRaises(RunStateError):
                rig.coordinator.rerun_stage(run_id, stage, reason)


class InputsAndIntegrity(unittest.TestCase):
    def test_an_input_that_was_altered_after_it_was_produced_is_refused(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        outline_id = rig.records.attempts(run_id, "outline.make")[0]["outputs"][0]
        content = rig.artifacts.resolve(rig.artifacts.get(run_id, outline_id))
        content.write_text(json.dumps({"sections": ["tampered"]}), encoding="utf-8")
        rig.coordinator.rerun_stage(run_id, "draft.write", "again")
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        attempt = rig.records.attempts(run_id, "draft.write")[-1]
        self.assertEqual(attempt["outcome"], "failed")
        self.assertIn("digest", attempt["executors"][0]["reason"])  # type: ignore[operator]
        self.assertEqual(len(rig.agent_calls), 1)

    def test_a_run_needs_exactly_the_inputs_of_its_line_and_each_must_meet_its_contract(self) -> None:
        rig = rig_in(self)
        with self.assertRaises(RunStateError):
            rig.coordinator.start({}, run_id="run-1")
        with self.assertRaises(RunStateError):
            rig.coordinator.start({"brief": rig.brief, "extra": rig.brief}, run_id="run-1")
        bad = rig.root / "bad.json"
        bad.write_text(json.dumps({"other": 1}), encoding="utf-8")
        with self.assertRaises(RunStateError):
            rig.coordinator.start({"brief": bad}, run_id="run-1")
        with self.assertRaises(FileNotFoundError):
            rig.records.latest_run("run-1")

    def test_inputs_are_recorded_as_imported_instances(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        ref = rig.artifacts.get(run_id, rig.records.latest_run(run_id)["inputs"][0])
        record = json.loads((rig.root / "store" / run_id / "artifacts" / ref.artifact_id / "instance.json").read_text(encoding="utf-8"))
        self.assertEqual(record["produced_by"]["kind"], "imported")

    def test_outputs_carry_the_factory_origin_with_the_run_line_and_stage(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        ref = rig.artifacts.get(run_id, rig.records.attempts(run_id, "outline.make")[0]["outputs"][0])
        record = json.loads((rig.root / "store" / run_id / "artifacts" / ref.artifact_id / "instance.json").read_text(encoding="utf-8"))
        self.assertEqual(record["produced_by"], {"factory_version": "1.0.0", "line": "brief-to-package", "stage": "outline.make", "run": run_id})


class PlanningAndDefinitions(unittest.TestCase):
    def test_the_order_follows_the_artifacts_and_not_a_list_of_edges(self) -> None:
        snapshot = load_definitions(FIXTURE, "toy", "brief-to-package")
        self.assertEqual(ready(snapshot, set()), ["outline.make"])
        self.assertEqual(ready(snapshot, {"outline.make"}), ["draft.write"])
        self.assertEqual(ready(snapshot, {"outline.make", "draft.write", "draft.review"}), ["package.build"])
        self.assertEqual(downstream(snapshot, "draft.write"), ["draft.review", "package.build"])
        self.assertEqual(downstream(snapshot, "package.build"), [])

    def test_the_snapshot_digest_is_stable_and_changes_with_any_definition(self) -> None:
        first = load_definitions(FIXTURE, "toy", "brief-to-package")
        self.assertEqual(first.digest, load_definitions(FIXTURE, "toy", "brief-to-package").digest)
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            skill = copy / "skills/toy/draft.compose/SKILL.md"
            skill.write_text(skill.read_text(encoding="utf-8") + "More.\n", encoding="utf-8")
            self.assertNotEqual(first.digest, load_definitions(copy, "toy", "brief-to-package").digest)

    def test_invalid_definitions_are_all_reported_and_not_loaded(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            (copy / "factories/toy/stages/draft.write.yaml").write_text("id: draft.write\nversion: 1.0.0\nobjective: x\nunknown_field: y\n", encoding="utf-8")
            (copy / "factories/toy/lines/brief-to-package.yaml").write_text(
                "id: brief-to-package\nversion: 1.0.0\nname: Brief to package\ndescription: A line.\ninput_artifacts:\n  - brief\noutput_artifacts:\n  - package\nstages:\n  - outline.make\n  - draft.write\n  - package.build\n", encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("unsupported field 'unknown_field'" in problem for problem in raised.exception.problems))

    def test_a_cycle_a_missing_provider_and_an_unsafe_id_are_refused(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            stage = copy / "factories/toy/stages/outline.make.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("  - brief\n", "  - package\n", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            joined = " ".join(raised.exception.problems)
            self.assertTrue("cycle" in joined or "no provider" in joined, joined)
        with self.assertRaises(Exception):
            load_definitions(FIXTURE, "../toy", "brief-to-package")

    def test_a_line_output_the_factory_does_not_declare_is_refused(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            factory = copy / "factories/toy/factory.yaml"
            factory.write_text(factory.read_text(encoding="utf-8").replace("outputs:\n  - package\n", "outputs:\n  - brief\n"), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("which its Factory does not declare" in problem for problem in raised.exception.problems), raised.exception.problems)

    def test_a_line_input_that_no_stage_consumes_a_skill_named_like_a_stage_and_a_deterministic_stage_that_is_not_logic_are_refused(self) -> None:
        def problems_after(edit) -> str:  # type: ignore[no-untyped-def]
            with TemporaryDirectory() as temporary:
                copy = Path(temporary) / "d"
                shutil.copytree(FIXTURE, copy)
                edit(copy)
                with self.assertRaises(DefinitionError) as raised:
                    load_definitions(copy, "toy", "brief-to-package")
                return " | ".join(raised.exception.problems)

        def extra_input(copy: Path) -> None:
            line = copy / "factories/toy/lines/brief-to-package.yaml"
            line.write_text(line.read_text(encoding="utf-8").replace("input_artifacts:\n  - brief\n", "input_artifacts:\n  - brief\n  - spare\n", 1), encoding="utf-8")
            (copy / "artifacts/spare").mkdir()
            (copy / "artifacts/spare/artifact.yaml").write_text("id: spare\nversion: 1.0.0\nname: Spare\ndescription: x\nformat: json\ncontract:\n  kind: json\n", encoding="utf-8")

        def collide(copy: Path) -> None:
            stage = copy / "factories/toy/stages/outline.make.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("  - outline.structure\n", "  - outline.make\n", 1), encoding="utf-8")
            (copy / "skills/toy/outline.make").mkdir(parents=True)
            (copy / "skills/toy/outline.make/skill.yaml").write_text("id: outline.make\nversion: 1.0.0\nname: Make\ndescription: x\nimplementation:\n  type: executable\n  entrypoint: run.py\n", encoding="utf-8")

        def wrong_executor(copy: Path) -> None:
            stage = copy / "factories/toy/stages/outline.make.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("  mode: deterministic\n", "  mode: deterministic\n  executor: agent\n", 1), encoding="utf-8")

        self.assertIn("is not consumed by any Stage", problems_after(extra_input))
        self.assertIn("is also the id of Stage", problems_after(collide))
        self.assertIn("a deterministic Stage runs as logic", problems_after(wrong_executor))

    def test_an_agent_stage_cannot_declare_a_command_skill_because_an_agent_is_given_instructions_only(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            stage = copy / "factories/toy/stages/draft.write.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("  - draft.compose\n", "  - draft.compose\n  - package.assemble\n", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("is a command, and an agent is given instructions only" in problem for problem in raised.exception.problems), raised.exception.problems)

    def test_a_human_gate_needs_one_input_and_one_output(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = Path(temporary) / "d"
            shutil.copytree(FIXTURE, copy)
            stage = copy / "factories/toy/stages/draft.review.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("input_artifacts:\n  - draft\n", "input_artifacts:\n  - draft\n  - outline\n"), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("exactly one input" in problem for problem in raised.exception.problems))


if __name__ == "__main__":
    unittest.main()
