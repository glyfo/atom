"""Recovery policy and human gates of the runtime core."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.coordinator import Coordinator, Executors, RecoveryPolicy
from factory_core.gates import DecisionExistsError, FileHumanGate
from factory_core.ports import CriterionVerdict, GateDecision, SkillRequest, SkillResult
from factory_core.records import InvalidRecordError
from factory_core.safety import CorruptRecordError, InvalidIdentifierError

from tests.test_factory_core_scenarios import Rig, rig_in


def failing_outline(rig: Rig, failures: int):  # type: ignore[no-untyped-def]
    state = {"calls": 0}

    def behaviour(request: SkillRequest) -> SkillResult:
        state["calls"] += 1
        if state["calls"] <= failures:
            return SkillResult({"outline": rig.write(request, "outline", {"sections": []})}, [CriterionVerdict("outline-has-sections", False, "empty")])
        return rig.outline(request)

    return behaviour


class RecoveryPolicyTests(unittest.TestCase):
    def test_a_stage_can_have_its_own_limit_and_the_others_keep_the_default(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=1, per_stage={"outline.make": 3}))
        rig.approve()
        rig.logic_behaviour["outline.structure"] = failing_outline(rig, 2)
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        self.assertEqual(rig.outcomes("outline.make"), ["rejected", "rejected", "accepted"])

    def test_a_stage_without_its_own_limit_fails_at_the_default(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=1, per_stage={"package.build": 3}))
        rig.approve()
        rig.logic_behaviour["outline.structure"] = failing_outline(rig, 1)
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        self.assertEqual(rig.outcomes("outline.make"), ["rejected"])

    def test_an_invalid_policy_is_refused(self) -> None:
        rig = rig_in(self)
        for policy in (RecoveryPolicy(per_stage={"no.such.stage": 2}), RecoveryPolicy(per_stage={"outline.make": 0}), RecoveryPolicy(max_attempts=0)):
            with self.assertRaises(ValueError):
                Coordinator(rig.snapshot, rig.records, rig.artifacts, Executors(), rig.clock, rig.root / "w", policy)

    def test_an_unexpected_failure_is_tried_again_up_to_the_limit(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=3))
        rig.logic_behaviour["outline.structure"] = lambda request: (_ for _ in ()).throw(RuntimeError("transient"))
        run_id = rig.start()
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        self.assertEqual(rig.outcomes("outline.make"), ["failed", "failed", "failed"])

    def test_what_a_retry_cannot_change_is_not_retried(self) -> None:
        policy = RecoveryPolicy(max_attempts=3)
        rig = rig_in(self, policy=policy)
        rig.logic_behaviour["outline.structure"] = lambda request: SkillResult({}, not_covered="cannot read this")
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.outcomes("outline.make"), ["failed"])
        rig = rig_in(self, policy=policy, agent=False)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.outcomes("draft.write"), ["failed"])
        rig = rig_in(self, policy=policy)
        rig.decisions["draft.review"] = GateDecision(False, "editor", "no")
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.outcomes("draft.review"), ["rejected"])
        self.assertEqual(rig.records.latest_run(run_id)["status"], "failed")

    def test_a_refused_input_is_not_retried(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=3))
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        outline = rig.artifacts.get(run_id, rig.records.attempts(run_id, "outline.make")[0]["outputs"][0])
        os.chmod(rig.artifacts.resolve(outline), 0o644)
        rig.artifacts.resolve(outline).write_text(json.dumps({"sections": ["tampered"]}), encoding="utf-8")
        rig.coordinator.rerun_stage(run_id, "draft.write", "again")
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")
        self.assertEqual(rig.outcomes("draft.write"), ["accepted", "failed"])


class GateTests(unittest.TestCase):
    def test_a_decision_about_other_content_does_not_count(self) -> None:
        rig = rig_in(self)
        rig.decisions["draft.review"] = GateDecision(True, "editor", artifact_sha256="0" * 64)
        run_id = rig.start()
        run = rig.coordinator.advance(run_id)
        self.assertEqual((run["status"], run["wait_reason"]), ("running", "draft.review"))
        self.assertEqual(rig.records.attempts(run_id, "draft.review"), [])

    def test_a_decision_bound_to_the_right_content_is_accepted(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        draft = rig.artifacts.get(run_id, rig.records.attempts(run_id, "draft.write")[0]["outputs"][0])
        rig.decisions["draft.review"] = GateDecision(True, "editor", artifact_sha256=draft.sha256)
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")


class FileGateTests(unittest.TestCase):
    def rig_with_file_gate(self) -> tuple[Rig, FileHumanGate, str]:
        rig = rig_in(self)
        gate = FileHumanGate(rig.root / "gates")
        rig.coordinator = Coordinator(rig.snapshot, rig.records, rig.artifacts, Executors(logic=rig, agent=rig, human=gate), rig.clock, rig.root / "work")  # type: ignore[arg-type]
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        return rig, gate, run_id

    def draft_of(self, rig: Rig, run_id: str):  # type: ignore[no-untyped-def]
        return rig.artifacts.get(run_id, rig.records.attempts(run_id, "draft.write")[-1]["outputs"][0])

    def test_a_recorded_decision_lets_the_run_continue_and_names_the_role(self) -> None:
        rig, gate, run_id = self.rig_with_file_gate()
        self.assertEqual(rig.records.latest_run(run_id)["wait_reason"], "draft.review")
        gate.record(run_id, "draft.review", self.draft_of(rig, run_id), True, "editor", "reads well")
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")
        entry = rig.records.attempts(run_id, "draft.review")[0]["executors"][0]
        self.assertEqual((entry["role"], entry["result"], entry["reason"]), ("editor", "approve", "reads well"))

    def test_a_decision_about_an_earlier_draft_is_stale_after_the_draft_changes(self) -> None:
        rig, gate, run_id = self.rig_with_file_gate()
        old = self.draft_of(rig, run_id)
        counter = {"n": 0}

        def different(request: SkillRequest) -> SkillResult:
            counter["n"] += 1
            return SkillResult({"draft": rig.write(request, "draft", {"text": f"v{counter['n']}"})}, [CriterionVerdict("draft-follows-outline", True)])

        rig.agent_behaviour = different
        rig.coordinator.rerun_stage(run_id, "draft.write", "rewrite")
        gate.record(run_id, "draft.review", old, True, "editor")
        run = rig.coordinator.advance(run_id)
        self.assertEqual(run["wait_reason"], "draft.review")
        new = self.draft_of(rig, run_id)
        self.assertNotEqual(old.sha256, new.sha256)
        gate.record(run_id, "draft.review", new, True, "editor")
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "done")

    def test_a_rejection_recorded_in_the_gate_fails_the_run(self) -> None:
        rig, gate, run_id = self.rig_with_file_gate()
        gate.record(run_id, "draft.review", self.draft_of(rig, run_id), False, "editor", "not ready")
        self.assertEqual(rig.coordinator.advance(run_id)["status"], "failed")

    def test_a_decision_is_written_once_needs_a_role_and_is_checked_on_reading(self) -> None:
        rig, gate, run_id = self.rig_with_file_gate()
        draft = self.draft_of(rig, run_id)
        with self.assertRaises(InvalidRecordError):
            gate.record(run_id, "draft.review", draft, True, " ")
        path = gate.record(run_id, "draft.review", draft, True, "editor")
        with self.assertRaises(DecisionExistsError):
            gate.record(run_id, "draft.review", draft, False, "editor")
        path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(CorruptRecordError):
            gate.decision(run_id, "draft.review", draft)
        path.write_text(json.dumps({"approved": True, "role": "editor", "artifact_sha256": "f" * 64}), encoding="utf-8")
        with self.assertRaises(CorruptRecordError):
            gate.decision(run_id, "draft.review", draft)

    def test_unsafe_ids_are_refused_and_no_decision_means_none(self) -> None:
        rig, gate, run_id = self.rig_with_file_gate()
        draft = self.draft_of(rig, run_id)
        self.assertIsNone(gate.decision(run_id, "draft.review", draft))
        for run, name in (("../x", "draft.review"), (run_id, "../x")):
            with self.assertRaises(InvalidIdentifierError):
                gate.decision(run, name, draft)


if __name__ == "__main__":
    unittest.main()
