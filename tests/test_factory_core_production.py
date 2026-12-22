"""A production runs the Lines of a recipe in turn, hands each result to the next, stops where a person decides, and resumes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Executors
from factory_core.definitions import Snapshot, load_definitions
from factory_core.gates import FileHumanGate
from factory_core.ports import SkillRequest
from factory_core.production import Production, ProductionError
from factory_core.recipe import load_recipe
from factory_core.records import RecordStore

from tests.test_factory_core_scenarios import FakeClock
from tests.test_media_model import FACTORY, ROOT
from tests.test_media_model_flow import StandIn, make_content

BASE = ("newsletter", "brand-profile", "composition-profile", "format-profile", "quality-profile")


class Rig:
    def __init__(self, root: Path, failing_stage: str | None = None) -> None:
        self.root = root
        self.recipe = load_recipe(FACTORY / "recipes" / "newsletter-video.yaml")
        self.snapshots = {path.stem: load_definitions(ROOT, "newsletter-video", path.stem) for path in sorted((FACTORY / "lines").glob("*.yaml"))}
        self.records, self.artifacts = RecordStore(root / "records"), FileArtifactStore(root / "store")
        self.gate = FileHumanGate(root / "gates")
        self.failing_stage = failing_stage
        self.formats = {artifact: definition.format for snapshot in self.snapshots.values() for artifact, definition in snapshot.artifacts.items()}
        self.required = {artifact: definition.required_fields for snapshot in self.snapshots.values() for artifact, definition in snapshot.artifacts.items()}

    def production(self) -> Production:
        return Production(self.recipe, self.snapshots, self.records, self.artifacts, self.executors_for, FakeClock(), self.root / "work", keep_workspaces=False)

    def executors_for(self, snapshot: Snapshot) -> Executors:
        stand_in = StandIn(snapshot)
        if self.failing_stage:
            original = stand_in.execute

            def maybe_fail(request: SkillRequest, instructions: str | None = None, allowed_skills: object = None):  # type: ignore[no-untyped-def]
                if request.stage_id == self.failing_stage:
                    raise RuntimeError("the renderer crashed")
                return original(request, instructions, allowed_skills)

            stand_in.execute = maybe_fail  # type: ignore[method-assign]
        return Executors(logic=stand_in, agent=stand_in, human=self.gate)  # type: ignore[arg-type]

    def inputs(self, *extra: str) -> dict[str, Path]:
        return {name: make_content(self.root / "inputs", name, self.formats[name], self.required[name]) for name in (*BASE, *extra)}

    def approve_waiting(self, production: Production, production_id: str) -> int:
        wanted = production.decisions_wanted(production_id)
        for run_id, stage_id, ref in wanted:
            self.gate.record(run_id, stage_id, ref, True, "editor", "ok")
        return len(wanted)

    def finish(self, production: Production, production_id: str, limit: int = 20):  # type: ignore[no-untyped-def]
        decisions = 0
        for _ in range(limit):
            status = production.advance(production_id)
            if status.status != "waiting":
                return status, decisions
            decisions += self.approve_waiting(production, production_id)
        raise AssertionError("the production did not finish")


def rig_in(test: unittest.TestCase, **kwargs: object) -> Rig:
    directory = TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    return Rig(Path(directory.name), **kwargs)  # type: ignore[arg-type]


class StartTests(unittest.TestCase):
    def test_the_options_are_chosen_from_what_the_operator_brings(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        plan = production.start("p1", rig.inputs("operator-narration", "music-audio"))
        self.assertEqual(plan.choices, {"content": "skip", "soundtrack": "music", "voice": "own"})
        self.assertIn("narration-intake", plan.lines)
        record = json.loads((rig.root / "records" / "productions" / "p1.json").read_text(encoding="utf-8"))
        self.assertEqual((record["recipe"], record["choices"]["voice"]), ("newsletter-video", "own"))
        self.assertEqual(set(record["externals"]), set(plan.externals))

    def test_something_missing_or_left_over_or_a_second_start_is_refused(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        everything = rig.inputs()
        with self.assertRaises(ProductionError) as raised:
            production.start("p1", {name: path for name, path in everything.items() if name != "newsletter"})
        self.assertIn("needs newsletter", str(raised.exception))
        with self.assertRaises(ProductionError) as raised:
            production.start("p1", {**everything, "music-audio": make_content(rig.root / "x", "music-audio", "audio/wav")}, {"soundtrack": "none", "voice": "synthesis", "content": "skip"})
        self.assertIn("does not use music-audio", str(raised.exception))
        production.start("p1", everything)
        with self.assertRaises(ProductionError):
            production.start("p1", everything)
        with self.assertRaises(ProductionError):
            production.advance("unknown")

    def test_an_input_that_breaks_its_contract_is_refused_before_anything_starts(self) -> None:
        rig = rig_in(self)
        inputs = rig.inputs()
        inputs["newsletter"].write_text("", encoding="utf-8")
        with self.assertRaises(ProductionError) as raised:
            rig.production().start("p1", inputs)
        self.assertIn("newsletter", str(raised.exception))
        self.assertFalse((rig.root / "records" / "productions" / "p1.json").exists())


class RunTests(unittest.TestCase):
    def test_a_production_runs_every_line_stops_at_each_decision_and_delivers_the_package(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        status, decisions = rig.finish(production, "p1")
        self.assertEqual(status.status, "done")
        self.assertEqual(decisions, 6)
        self.assertEqual([state.status for state in status.lines], ["done"] * 11)
        self.assertIn("video-package", status.outputs)
        self.assertEqual(rig.records.latest_run("p1--video-delivery")["status"], "done")

    def test_the_first_pass_runs_the_lines_that_do_not_wait_for_anything_and_stops_at_the_first_decision(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        status = production.advance("p1")
        states = {state.line: state for state in status.lines}
        self.assertEqual(status.status, "waiting")
        self.assertEqual((states["profile-resolution"].status, states["newsletter-intake"].status), ("done", "done"))
        self.assertEqual((states["editorial-development"].status, states["editorial-development"].waiting_at), ("waiting", "treatment.approve"))
        self.assertEqual(states["narration-synthesis"].status, "blocked")
        self.assertEqual(states["video-delivery"].run, None)

    def test_a_new_process_resumes_a_production_where_the_records_say_it_stopped(self) -> None:
        rig = rig_in(self)
        rig.production().start("p1", rig.inputs())
        rig.production().advance("p1")
        rig.approve_waiting(rig.production(), "p1")
        status = rig.production().advance("p1")
        self.assertEqual(status.status, "waiting")
        self.assertEqual({state.line: state.waiting_at for state in status.waiting()}, {"editorial-development": "storyboard.approve"})
        finished, _ = rig.finish(rig.production(), "p1")
        self.assertEqual(finished.status, "done")

    def test_calling_it_again_while_it_waits_changes_nothing(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        production.advance("p1")
        before = sorted(str(path) for path in (rig.root / "records").rglob("*.json"))
        for _ in range(3):
            production.advance("p1")
        self.assertEqual(sorted(str(path) for path in (rig.root / "records").rglob("*.json")), before)

    def test_a_stage_that_fails_fails_the_production_and_starts_nothing_after_it(self) -> None:
        rig = rig_in(self, failing_stage="video.render")
        production = rig.production()
        production.start("p1", rig.inputs())
        status, _ = rig.finish(production, "p1")
        states = {state.line: state.status for state in status.lines}
        self.assertEqual(status.status, "failed")
        self.assertEqual((states["master-render"], states["video-delivery"]), ("failed", "blocked"))
        self.assertEqual(rig.records.latest_run("p1--master-render")["status"], "failed")
        with self.assertRaises(FileNotFoundError):
            rig.records.latest_run("p1--video-delivery")

    def test_after_a_failure_no_new_run_is_started_even_for_a_line_that_does_not_need_the_failed_one(self) -> None:
        rig = rig_in(self, failing_stage="soundtrack.generate")
        production = rig.production()
        production.start("p1", rig.inputs())
        status, _ = rig.finish(production, "p1")
        states = {state.line: state for state in status.lines}
        self.assertEqual(status.status, "failed")
        self.assertEqual(states["soundtrack-ambient"].status, "failed")
        for line in ("narration-synthesis", "scene-assembly"):
            self.assertEqual((states[line].status, states[line].run), ("blocked", None), line)
            with self.assertRaises(FileNotFoundError):
                rig.records.latest_run(f"p1--{line}")

    def test_an_option_that_was_chosen_by_what_was_brought_changes_the_lines_that_run(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs("operator-narration", "music-audio", "deliverable-request"))
        status, _ = rig.finish(production, "p1")
        names = {state.line for state in status.lines}
        self.assertEqual(status.status, "done")
        self.assertTrue({"narration-intake", "soundtrack-music", "content-adaptation"} <= names)
        self.assertTrue(names.isdisjoint({"narration-synthesis", "soundtrack-silence", "soundtrack-ambient"}))
        self.assertIn("content-deliverables", status.outputs)


class SharingTests(unittest.TestCase):
    def test_what_one_run_makes_is_what_the_next_one_receives_and_is_never_copied(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        status, _ = rig.finish(production, "p1")
        run = rig.records.latest_run("p1--editorial-development")
        self.assertIn("approved-storyboard", status.outputs)
        brief_ids = [item for item in run["inputs"] if item.startswith("content-brief-")]
        intake = rig.records.attempts("p1--newsletter-intake", "brief.verify")[0]["outputs"]
        self.assertEqual(brief_ids, intake)
        self.assertEqual(len(list((rig.root / "store" / "instances").glob("content-brief-" + "?" * 16))), 1)
        files = {hashlib.sha256(path.read_bytes()).hexdigest() for path in (rig.root / "store" / "instances").rglob("*") if path.is_file() and path.name != "instance.json"}
        self.assertEqual(len(list((rig.root / "store" / "objects").iterdir())), len(files))

    def test_a_second_production_on_the_same_inputs_adds_no_content(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        rig.finish(production, "p1")
        before = sorted(path.name for path in (rig.root / "store" / "objects").iterdir())
        production.start("p2", rig.inputs())
        status, _ = rig.finish(production, "p2")
        self.assertEqual(status.status, "done")
        self.assertEqual(sorted(path.name for path in (rig.root / "store" / "objects").iterdir()), before)

    def test_a_production_can_start_from_instances_that_already_exist(self) -> None:
        rig = rig_in(self)
        production = rig.production()
        production.start("p1", rig.inputs())
        rig.finish(production, "p1")
        refs = {name: rig.artifacts.get("p1", instance) for name, instance in json.loads((rig.root / "records" / "productions" / "p1.json").read_text(encoding="utf-8"))["externals"].items()}
        production.start("p2", refs)
        status, _ = rig.finish(production, "p2")
        self.assertEqual(status.status, "done")
        self.assertEqual(json.loads((rig.root / "records" / "productions" / "p2.json").read_text(encoding="utf-8"))["externals"], json.loads((rig.root / "records" / "productions" / "p1.json").read_text(encoding="utf-8"))["externals"])


if __name__ == "__main__":
    unittest.main()
