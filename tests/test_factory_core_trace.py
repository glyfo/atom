"""The trace of a Run, built from its records, against the minimum of the observability reference."""

from __future__ import annotations

import json
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path

from factory_core.coordinator import RecoveryPolicy
from factory_core.ports import CriterionVerdict, GateDecision, SkillRequest, SkillResult
from factory_core.trace import build_trace, minimum_problems, span_id, trace_id

from tests.test_factory_core_scenarios import Rig, rig_in


def spans_of(trace: dict) -> list[dict]:
    return trace["resourceSpans"][0]["scopeSpans"][0]["spans"]


def attributes(item: dict) -> dict:
    return {entry["key"]: next(iter(entry["value"].values())) for entry in item.get("attributes", [])}


def finished_rig(test: unittest.TestCase, **kwargs: object) -> tuple[Rig, str, dict]:
    rig = rig_in(test, **kwargs)
    rig.approve()
    run_id = rig.start()
    rig.coordinator.advance(run_id)
    trace = build_trace(rig.records, rig.artifacts, run_id, list(rig.snapshot.line.stages))
    return rig, run_id, trace


class TraceTests(unittest.TestCase):
    def test_a_finished_run_gives_a_trace_that_meets_the_minimum(self) -> None:
        _, _, trace = finished_rig(self)
        self.assertEqual(minimum_problems(trace), [])

    def test_the_spans_follow_the_run_the_stages_and_the_attempts(self) -> None:
        rig, run_id, trace = finished_rig(self)
        spans = spans_of(trace)
        names = [span["name"] for span in spans]
        self.assertEqual(names[0], "run brief-to-package")
        for stage in rig.snapshot.line.stages:
            self.assertIn(f"stage {stage}", names)
        self.assertEqual(names.count("attempt 1"), 4)
        root = spans[0]
        self.assertEqual(attributes(root)["aif.run.id"], run_id)
        self.assertEqual(root["status"], {"code": "STATUS_CODE_OK"})
        attempt = next(span for span in spans if span["name"] == "attempt 1")
        stage = next(span for span in spans if span["spanId"] == attempt["parentSpanId"])
        self.assertTrue(stage["name"].startswith("stage "))
        self.assertEqual(stage["parentSpanId"], root["spanId"])

    def test_events_carry_the_executor_the_verdicts_and_the_produced_artifacts(self) -> None:
        _, _, trace = finished_rig(self)
        spans = {span["name"] + str(i): span for i, span in enumerate(spans_of(trace))}
        draft_attempt = next(span for span in spans.values() if span["name"] == "attempt 1" and attributes(span)["aif.stage.id"] == "draft.write")
        kinds = [event["name"] for event in draft_attempt["events"]]
        self.assertEqual(kinds.count("executor.entry"), 1)
        self.assertEqual(kinds.count("acceptance.verdict"), 1)
        self.assertEqual(kinds.count("artifact.produced"), 1)
        verdict = next(event for event in draft_attempt["events"] if event["name"] == "acceptance.verdict")
        self.assertEqual(attributes(verdict), {"aif.criterion.id": "draft-follows-outline", "aif.criterion.passed": True, "aif.criterion.source": "semantic"})
        produced = next(event for event in draft_attempt["events"] if event["name"] == "artifact.produced")
        self.assertEqual(attributes(produced)["aif.artifact.type"], "draft")
        self.assertEqual(len(attributes(produced)["aif.artifact.digest"]), 64)

    def test_a_consumed_artifact_links_to_the_attempt_that_produced_it_and_the_run_inputs_to_the_run(self) -> None:
        _, run_id, trace = finished_rig(self)
        spans = spans_of(trace)
        by_id = {span["spanId"]: span for span in spans}
        outline = next(span for span in spans if span["name"] == "attempt 1" and attributes(span)["aif.stage.id"] == "outline.make")
        self.assertEqual([link["spanId"] for link in outline["links"]], [span_id(run_id, "run")])
        draft = next(span for span in spans if span["name"] == "attempt 1" and attributes(span)["aif.stage.id"] == "draft.write")
        target = by_id[draft["links"][0]["spanId"]]
        self.assertEqual((target["name"], attributes(target)["aif.stage.id"]), ("attempt 1", "outline.make"))

    def test_the_human_role_and_the_failure_reason_are_in_the_events(self) -> None:
        rig = rig_in(self)
        rig.decisions["draft.review"] = GateDecision(False, "editor", "not ready")
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        trace = build_trace(rig.records, rig.artifacts, run_id, list(rig.snapshot.line.stages))
        self.assertEqual(minimum_problems(trace), [])
        review = next(span for span in spans_of(trace) if span["name"] == "attempt 1" and attributes(span)["aif.stage.id"] == "draft.review")
        entry = next(event for event in review["events"] if event["name"] == "executor.entry")
        self.assertEqual((attributes(entry)["aif.executor"], attributes(entry)["aif.executor.role"]), ("human", "editor"))
        self.assertEqual(review["status"], {"code": "STATUS_CODE_ERROR"})
        self.assertEqual(spans_of(trace)[0]["status"], {"code": "STATUS_CODE_ERROR"})

    def test_a_waiting_run_shows_its_wait_reason_and_has_no_unset_spans_in_the_stages_that_ran(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        trace = build_trace(rig.records, rig.artifacts, run_id, list(rig.snapshot.line.stages))
        self.assertEqual(minimum_problems(trace), [])
        root = spans_of(trace)[0]
        self.assertEqual(attributes(root)["aif.run.wait_reason"], "draft.review")
        self.assertEqual(root["status"], {"code": "STATUS_CODE_UNSET"})
        self.assertNotIn("stage package.build", [span["name"] for span in spans_of(trace)])

    def test_retries_appear_as_attempt_spans_with_their_outcome(self) -> None:
        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=2))
        rig.approve()
        calls = {"n": 0}

        def flaky(request: SkillRequest) -> SkillResult:
            calls["n"] += 1
            if calls["n"] == 1:
                return SkillResult({"outline": rig.write(request, "outline", {"sections": []})}, [CriterionVerdict("outline-has-sections", False, "empty")])
            return rig.outline(request)

        rig.logic_behaviour["outline.structure"] = flaky
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        trace = build_trace(rig.records, rig.artifacts, run_id, list(rig.snapshot.line.stages))
        attempts = [span for span in spans_of(trace) if attributes(span).get("aif.stage.id") == "outline.make" and span["name"].startswith("attempt")]
        self.assertEqual([(span["name"], attributes(span)["aif.attempt.outcome"]) for span in attempts], [("attempt 1", "rejected"), ("attempt 2", "accepted")])

    def test_the_same_records_give_the_same_trace_and_the_ids_are_stable(self) -> None:
        rig, run_id, trace = finished_rig(self)
        again = build_trace(rig.records, rig.artifacts, run_id, list(rig.snapshot.line.stages))
        self.assertEqual(json.dumps(trace, sort_keys=True), json.dumps(again, sort_keys=True))
        self.assertEqual(spans_of(trace)[0]["traceId"], trace_id(run_id))
        self.assertEqual(spans_of(trace)[0]["spanId"], span_id(run_id, "run"))

    def test_the_resource_names_the_factory_and_the_line_with_their_versions(self) -> None:
        _, run_id, trace = finished_rig(self)
        resource = attributes(trace["resourceSpans"][0]["resource"])
        self.assertEqual(resource["aif.factory.id"], "toy")
        self.assertEqual((resource["aif.factory.version"], resource["aif.line.version"]), ("1.0.0", "1.0.0"))
        self.assertEqual(resource["aif.run.id"], run_id)

    def test_the_minimum_check_finds_each_gap(self) -> None:
        _, _, trace = finished_rig(self)
        broken = json.loads(json.dumps(trace))
        spans = spans_of(broken)
        resource = broken["resourceSpans"][0]["resource"]["attributes"]
        resource[:] = [item for item in resource if item["key"] != "aif.run.id"]
        spans[2]["parentSpanId"] = "ffffffffffffffff"
        spans[1]["attributes"] = []
        spans[4]["events"] = []
        spans[4]["attributes"] = []
        problems = " | ".join(minimum_problems(broken))
        for fragment in ("aif.run.id", "parent that is not in the trace", "executor.entry", "needs aif.attempt", "needs aif.stage.id"):
            self.assertIn(fragment, problems)
        self.assertTrue(minimum_problems({}))


if __name__ == "__main__":
    unittest.main()


class SkillEventsTests(unittest.TestCase):
    def test_what_a_skill_measured_becomes_events_of_the_attempt(self) -> None:
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from factory_core.trace import _skill_events

        class Store:
            def __init__(self, folder: Path) -> None:
                self.folder = folder

            def resolve(self, ref: object) -> Path:
                return self.folder

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            self.assertEqual([], _skill_events(Store(folder), object(), "2026-12-18T10:00:00Z"))
            (folder / "trace-events.json").write_text(json.dumps([{"name": "image.attempt", "attributes": {"scene": "scene-1", "attempt": 2, "seed": 41}}]), encoding="utf-8")
            events = _skill_events(Store(folder), object(), "2026-12-18T10:00:00Z")
            self.assertEqual(["image.attempt"], [event["name"] for event in events])
            keys = {item["key"] for item in events[0]["attributes"]}
            self.assertEqual({"skill.scene", "skill.attempt", "skill.seed"}, keys)
            seen: set[str] = set()
            self.assertEqual(1, len(_skill_events(Store(folder), object(), "2026-12-18T10:00:00Z", seen)))
            self.assertEqual([], _skill_events(Store(folder), object(), "2026-12-18T10:00:00Z", seen))  # a later Stage that inherits the folder does not repeat them
            (folder / "trace-events.json").write_text("not json", encoding="utf-8")
            self.assertEqual([], _skill_events(Store(folder), object(), "2026-12-18T10:00:00Z"))


class KeepSkillEventsTests(unittest.TestCase):
    def test_the_events_of_an_attempt_outlive_its_workspace(self) -> None:
        """The workspace of an accepted attempt is removed; what the Skill measured must stay with the records of the Run."""
        import json
        import shutil
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from factory_core.coordinator import Coordinator

        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "work" / "run-1" / "video.render" / "001"
            workspace.mkdir(parents=True)
            (workspace / "trace-events.json").write_text(json.dumps([{"name": "render.provider", "attributes": {"provider": "remote.gpu"}}]), encoding="utf-8")
            fake = SimpleNamespace(workspace_root=root / "work", records=SimpleNamespace(root=root / "records"))
            Coordinator._keep_skill_events(fake, "run-1", "video.render", 1)  # type: ignore[arg-type]
            shutil.rmtree(workspace)
            kept = root / "records" / "run-1" / "events" / "video.render" / "001.json"
            self.assertEqual("remote.gpu", json.loads(kept.read_text(encoding="utf-8"))[0]["attributes"]["provider"])
            Coordinator._keep_skill_events(fake, "run-1", "audio.mix", 1)  # type: ignore[arg-type]  # no file, nothing kept, no error
            self.assertFalse((root / "records" / "run-1" / "events" / "audio.mix").exists())
