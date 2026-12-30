"""Produce with a Factory in the Core format: start, wait for a person, decide, resume, and count the cost."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from factory_adapters.board import board
from factory_adapters.produce import DEFINITION_SETS, ProduceError, Workbench, only_one, parse_pairs
from factory_core.coordinator import Executors
from factory_core.ports import SkillResult

from tests.test_short_video import StandIn, make_content, lines
import atom_cli.main

DEFINITIONS = DEFINITION_SETS["short-video"]


class Priced(StandIn):
    """A stand-in that reports a cost for the agent Stages only, as a real agent does."""

    def execute(self, request, instructions=None, allowed_skills=None):  # type: ignore[no-untyped-def]
        result: SkillResult = super().execute(request, instructions, allowed_skills)
        if instructions is not None:
            return replace(result, cost={"amount": 0.25, "currency": "USD"}, tokens={"input": 100, "output": 10})
        return replace(result, cost={"amount": 0.0, "currency": "USD"})


def executors(snapshot, artifacts, gate):  # type: ignore[no-untyped-def]
    stand_in = Priced(snapshot)
    return Executors(logic=stand_in, agent=stand_in, human=gate)  # type: ignore[arg-type]


class ProduceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        snapshots = lines()
        self.inputs = {
            "video-brief": make_content(self.root / "in", snapshots["faceless-intake"], "video-brief"),
            "short-media-profile": make_content(self.root / "in", snapshots["faceless-intake"], "short-media-profile"),
        }
        self.bench = Workbench(self.root / "productions", "p1", executors)

    def start(self) -> dict:
        return self.bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})

    def test_a_production_runs_to_its_first_decision_and_says_what_waits(self) -> None:
        state = self.start()
        self.assertEqual("waiting", state["status"])
        wanted = state["decisions_wanted"]
        self.assertEqual(["track.review"], [item["stage"] for item in wanted])
        self.assertTrue(Path(wanted[0]["path"]).exists())
        self.assertEqual(["done", "waiting"], [line["status"] for line in state["lines"]])

    def test_each_decision_continues_the_production_until_it_is_done(self) -> None:
        self.start()
        seen = []
        for _ in range(3):
            state = self.bench.decide(True, "editor", "ok")
            seen.append(state["status"])
        self.assertEqual(["waiting", "waiting", "done"], seen)
        with self.assertRaises(ProduceError):
            self.bench.decide(True, "editor")

    def test_a_rejection_ends_the_line_and_is_reported(self) -> None:
        self.start()
        state = self.bench.decide(False, "editor", "the track is wrong")
        self.assertEqual("failed", state["status"])

    def test_a_decision_may_name_the_stage_and_a_wrong_name_decides_nothing(self) -> None:
        self.start()
        with self.assertRaises(ProduceError):
            self.bench.decide(True, "editor", stage="video.approve")
        self.assertEqual("waiting", self.bench.decide(True, "editor", stage="track.review")["status"])

    def test_a_new_workbench_resumes_with_only_the_id(self) -> None:
        self.start()
        again = Workbench(self.root / "productions", "p1", executors)
        self.assertEqual("track.review", again.progress()["decisions_wanted"][0]["stage"])
        self.assertEqual("waiting", again.decide(True, "editor")["status"])

    def test_a_production_survives_the_move_of_the_install(self) -> None:
        """An upgrade of the client removes the folder that the production was started from: the set is found again by its name."""
        self.start()
        setup_path = self.root / "productions" / "p1" / "production.json"
        setup = json.loads(setup_path.read_text(encoding="utf-8"))
        self.assertEqual("short-video", setup["definitions_name"])
        setup["definitions"] = str(self.root / "gone" / "definitions" / "short-video")
        setup_path.write_text(json.dumps(setup), encoding="utf-8")
        again = Workbench(self.root / "productions", "p1", executors)
        self.assertEqual("track.review", again.progress()["decisions_wanted"][0]["stage"])

    def test_a_production_writes_its_trace_with_cost_and_tokens_of_each_attempt(self) -> None:
        """The trace is what lets a production be analysed and compared: it is written on every start and decision, with what an attempt cost."""
        state = self.start()
        self.assertNotIn("trace_error", state)
        trace = json.loads((self.root / "productions" / "p1" / "trace.json").read_text(encoding="utf-8"))
        spans = [span for resource in trace["resourceSpans"] for scope in resource["scopeSpans"] for span in scope["spans"]]
        attempts = [{item["key"]: next(iter(item["value"].values())) for item in span["attributes"]} for span in spans if span["name"].startswith("attempt")]
        self.assertTrue(attempts)
        self.assertTrue(any("aif.cost.amount" in found and "aif.tokens.input" in found for found in attempts), attempts)

    def test_what_a_person_found_and_how_long_the_production_waited_are_in_the_trace(self) -> None:
        self.start()
        self.bench.decide(False, "editor", "the track has a click", findings=[{"target": "track", "defect": "click", "note": "at 0:12"}])
        trace = json.loads((self.root / "productions" / "p1" / "trace.json").read_text(encoding="utf-8"))
        attempts = [{item["key"]: next(iter(item["value"].values())) for item in span["attributes"]}
                    for resource in trace["resourceSpans"] for scope in resource["scopeSpans"] for span in scope["spans"] if span["name"].startswith("attempt")]
        human = [found for found in attempts if "aif.human.findings" in found]
        self.assertEqual(1, len(human), attempts)
        self.assertEqual("track:click", human[0]["aif.human.findings"])
        self.assertEqual(1, int(human[0]["aif.human.finding_count"]))
        self.assertGreaterEqual(int(human[0]["aif.human.wait_seconds"]), 0)
        gate = next((self.root / "productions" / "p1" / "gates").rglob("*.json"))
        self.assertEqual([{"target": "track", "defect": "click", "note": "at 0:12"}], json.loads(gate.read_text())["findings"])

    def test_a_rejected_line_is_made_again_as_a_new_run_and_the_failed_one_stays_in_the_trace(self) -> None:
        self.start()
        failed = self.bench.decide(False, "editor", "the track has a click", findings=[{"target": "track", "defect": "click"}])
        self.assertEqual("failed", failed["status"])
        with self.assertRaises(ProduceError):
            Workbench(self.root / "productions", "p1", executors).revise("nope", "x")  # a Line that did not fail cannot be revised
        again = self.bench.revise()
        self.assertEqual("waiting", again["status"])  # the Line was made again and waits for a person once more
        self.assertEqual(["track.review"], [item["stage"] for item in again["decisions_wanted"]])
        self.assertTrue(again["decisions_wanted"][0]["run"].endswith("--r2"))
        revision = next((self.root / "productions" / "p1" / "records" / "productions" / "p1.revisions").glob("*.json"))
        body = json.loads(revision.read_text(encoding="utf-8"))
        self.assertEqual("the track has a click", body["reason"])  # the reason of the rejection is the default reason of the revision
        self.assertEqual([{"target": "track", "defect": "click"}], body["feedback"][0]["findings"])
        trace = json.loads((self.root / "productions" / "p1" / "trace.json").read_text(encoding="utf-8"))
        runs = {next(item["value"]["stringValue"] for item in resource["resource"]["attributes"] if item["key"] == "aif.run.id"): resource for resource in trace["resourceSpans"]}
        old, new = body["previous_run"], body["run"]
        self.assertIn(old, runs)
        self.assertIn(new, runs)
        root = lambda resource: {item["key"]: next(iter(item["value"].values())) for item in resource["scopeSpans"][0]["spans"][0]["attributes"]}
        self.assertEqual(new, root(runs[old])["aif.run.superseded_by"])
        self.assertEqual(old, root(runs[new])["aif.run.revises"])
        # the cost of the Run that was replaced is still part of the cost of the production
        before = {item["run"] for item in self.bench.cost()["stages"]}
        self.assertIn(body["previous_run"], before)
        # a Line that has not failed, and a Run that is done, are never revised
        with self.assertRaises(ProduceError):
            self.bench.revise()

    def test_the_events_that_a_skill_left_with_the_records_are_events_of_its_attempt_in_the_trace(self) -> None:
        self.start()
        attempt = next((self.root / "productions" / "p1" / "records").glob("p1--*/records/attempt/*/000001.json"))
        run, stage = attempt.parts[-5], attempt.parts[-2]
        events = self.root / "productions" / "p1" / "records" / run / "events" / stage / "001.json"
        events.parent.mkdir(parents=True)
        events.write_text(json.dumps([{"name": "render.provider", "attributes": {"provider": "remote.gpu", "video_bytes": 123}}]), encoding="utf-8")
        self.bench.progress()
        trace = json.loads((self.root / "productions" / "p1" / "trace.json").read_text(encoding="utf-8"))
        found = [{item["key"]: next(iter(item["value"].values())) for item in event["attributes"]}
                 for resource in trace["resourceSpans"] for scope in resource["scopeSpans"] for span in scope["spans"] for event in span.get("events", []) if event["name"] == "render.provider"]
        self.assertEqual([{"skill.provider": "remote.gpu", "skill.video_bytes": "123"}], found)

    def test_the_variables_of_the_skills_come_from_the_definitions_and_the_adapter_names_none(self) -> None:
        """Which capability a variable belongs to (the GPU render of media, say) is said by the definitions of that capability, not by the adapter that runs every Factory."""
        import os
        from unittest import mock
        from factory_adapters.produce import real_executors, skill_environment
        from factory_core.definitions import load_definitions
        from pathlib import Path as _Path

        class Store:
            def resolve(self, *args):  # type: ignore[no-untyped-def]
                return _Path(".")

        media = DEFINITION_SETS["newsletter-video"]
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ("ATOM_RENDER_PROVIDER", "ATOM_IMAGE_REVIEW"):
                os.environ.pop(name, None)
            declared = skill_environment(media)
            self.assertEqual({"ATOM_RENDER_PROVIDER": "remote.gpu", "ATOM_IMAGE_REVIEW": "on", "ATOM_VIDEO_CRITIQUE": "on", "ATOM_IMAGE_PREFETCH": "on", "ATOM_SPEECH_CACHE": "on", "ATOM_IMAGE_WORKERS": "3", "ATOM_IMAGE_REVIEW_MODEL": "claude-haiku-5-5", "ATOM_VIDEO_CRITIQUE_MODEL": "claude-sonnet-5-5", "ATOM_RENDER_MAX_SECONDS_DRAFT": "420", "ATOM_RENDER_MAX_SECONDS_HIGH": "900", "ATOM_PREVIEW_FPS": "4", "ATOM_RENDER_WORKERS": "8", "ATOM_IMAGE_REVIEW_VOTES": "3"}, declared)  # premium is drawn on the GPU of the node, its pictures are looked at and so is the finished video
            os.environ["ATOM_RENDER_PROVIDER"] = "local.cpu"
            self.assertEqual("local.cpu", skill_environment(media)["ATOM_RENDER_PROVIDER"])  # the person wins over the file
        self.assertEqual({}, skill_environment(DEFINITION_SETS["short-video"]))  # a set that declares nothing runs with nothing
        snapshot = load_definitions(DEFINITION_SETS["short-video"], "short-video", "faceless-intake")
        self.assertNotIn("ATOM_RENDER_PROVIDER", real_executors(snapshot, Store(), None).logic.environment)  # type: ignore[arg-type,union-attr]

    def test_a_line_that_a_rule_failed_is_made_again_by_itself_with_the_reason_and_a_rejection_of_a_person_is_not(self) -> None:
        """The director wrote a scene that the voice would take 7.8 s to say: the production stopped and a person had to notice. A set of definitions can say that such a Line is made
        again by itself, with the reason, a number of times."""

        class FailsOnce(Priced):
            def execute(self, request, instructions=None, allowed_skills=None):  # type: ignore[no-untyped-def]
                if request.stage_id == "script.write" and not request.run_id.endswith("--r2"):
                    raise RuntimeError("scene 3 lasts 8.5 s: split its narration")
                return super().execute(request, instructions, allowed_skills)

        def flaky(snapshot, artifacts, gate):  # type: ignore[no-untyped-def]
            stand_in = FailsOnce(snapshot)
            return Executors(logic=stand_in, agent=stand_in, human=gate)  # type: ignore[arg-type]

        bench = Workbench(self.root / "productions", "p2", flaky)
        bench.self_repair = {"faceless-intake": 1}
        state = bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        self.assertEqual("waiting", state["status"], state)  # it failed, was made again with the reason, and went on to the first decision of a person
        revisions = list((self.root / "productions" / "p2" / "records" / "productions" / "p2.revisions").glob("*.json"))
        self.assertEqual(1, len(revisions))
        body = json.loads(revisions[0].read_text(encoding="utf-8"))
        self.assertIn("scene 3 lasts 8.5 s", body["reason"])
        self.assertTrue(body["reason"].startswith("Made again by itself"))
        self.assertEqual("faceless-intake", body["line"])
        previous = body["feedback"][0].get("previous", {})
        notes = bench._revision_notes(type("R", (), {"run_id": body["run"]})())
        self.assertIn("A review rejected the previous version" if previous else "Reason:", notes)
        # a person's rejection is never repaired by itself, whatever the allowance
        human = Workbench(self.root / "productions", "p4", executors)
        human.self_repair = {"faceless-intake": 2, "short-video-production": 2}
        human.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        self.assertEqual("failed", human.decide(False, "editor", "not like this")["status"])
        self.assertFalse((self.root / "productions" / "p4" / "records" / "productions" / "p4.revisions").exists())
        # a limit: without an allowance the same failure stops the production
        stopped = Workbench(self.root / "productions", "p3", flaky)
        stopped.self_repair = {}
        self.assertEqual("failed", stopped.produce("short-video", "short-video", self.inputs, {"source": "faceless"})["status"])

    def test_a_line_with_findings_is_polished_before_a_person_is_asked_and_only_as_often_as_allowed(self) -> None:
        class Findings(Workbench):
            @staticmethod
            def _polish_reason(shown: Path) -> str | None:
                return "scene 3 says nothing"

        bench = Findings(self.root / "productions", "p5", executors)
        bench.self_polish = {"faceless-intake": 2, "short-video-production": 2}
        state = bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        self.assertEqual("waiting", state["status"], state)  # after its two passes the person is asked
        revisions = sorted((self.root / "productions" / "p5" / "records" / "productions" / "p5.revisions").glob("*.json"))
        self.assertEqual(2, len(revisions))
        self.assertTrue(json.loads(revisions[0].read_text(encoding="utf-8"))["reason"].startswith("Made again by itself to polish it"))

    def test_the_agent_that_makes_a_line_again_after_a_rule_is_given_the_draft_that_the_rule_refused(self) -> None:
        """The second pass of the director wrote everything again (0.58 USD): now it gets the draft and is told to change only what the rule named."""
        from types import SimpleNamespace
        bench = Workbench(self.root / "productions", "p5", executors)
        data = self.root / "productions" / "p5" / "store" / "instances" / "draft-abc123" / "data"
        data.mkdir(parents=True)
        (data / "draft.json").write_text('{"scenes": ["one"]}', encoding="utf-8")
        (self.root / "productions" / "p5" / "store" / "instances" / "big-ffff" / "data").mkdir(parents=True)
        (self.root / "productions" / "p5" / "store" / "instances" / "big-ffff" / "data" / "big.json").write_text("x" * 30000, encoding="utf-8")
        records = SimpleNamespace(attempts=lambda run, stage: [{"outcome": "done", "outputs": ["draft-abc123", "big-ffff"]}] if stage == "writing" else [{"outcome": "failed", "outputs": []}])
        snapshot = SimpleNamespace(line=SimpleNamespace(stages=("writing", "checking")))
        self.assertEqual({"draft": '{"scenes": ["one"]}'}, bench._previous_work(records, snapshot, "r"))  # what does not fit the budget stays out
        directory = self.root / "productions" / "p5" / "records" / "productions"
        directory.mkdir(parents=True)
        (directory / "p5.revisions").mkdir()
        (directory / "p5.revisions" / "1.json").write_text(json.dumps({"run": "r2", "reason": "scene 1 is too long", "feedback": [{"gate": "automatic", "findings": [], "previous": {"draft": '{"scenes": ["one"]}'}}]}), encoding="utf-8")
        notes = bench._revision_notes(SimpleNamespace(run_id="r2"))
        self.assertIn("Change ONLY what the points", notes)
        self.assertIn('Previous draft:\n{"scenes": ["one"]}', notes)

    def finished(self) -> None:
        state = self.start()
        while state["status"] == "waiting":
            state = self.bench.decide(True, "editor")
        self.assertEqual("done", state["status"])

    def test_a_correction_makes_again_the_line_that_answers_for_it_and_what_follows_and_leaves_the_rest(self) -> None:
        self.finished()
        self.bench.correction_kinds = {"picture": "short-video-production"}
        state = self.bench.correct([{"where": "scene-1", "kind": "picture", "note": "it does not say the idea"}], "editor")
        self.assertEqual(["short-video-production"], state["made_again"])
        self.assertEqual([{"target": "scene-1", "defect": "picture", "note": "it does not say the idea"}], state["corrected"])
        records = self.bench.directory / "records"
        self.assertTrue((records / "p1--short-video-production--r2").is_dir())
        self.assertFalse((records / "p1--faceless-intake--r2").is_dir())
        self.assertTrue((self.bench.directory / "corrections" / "short-video-production.json").is_file())

    def test_correcting_the_first_line_makes_again_everything_that_used_it(self) -> None:
        self.finished()
        self.bench.correction_kinds = {"script": "faceless-intake"}
        state = self.bench.correct([{"where": "scene-1", "kind": "script", "note": "weak opening"}], "editor")
        self.assertEqual(["faceless-intake", "short-video-production"], state["made_again"])

    def test_a_line_that_waits_for_its_approval_can_be_corrected_and_is_given_what_was_shown(self) -> None:
        state = self.start()
        waiting = next(item for item in state["lines"] if item["status"] == "waiting")
        self.bench.correction_kinds = {"picture": waiting["line"]}
        state = self.bench.correct([{"where": "scene-1", "kind": "picture", "note": "it does not say the idea"}], "editor")
        self.assertEqual([waiting["line"]], state["made_again"])
        correction = json.loads((self.bench.directory / "corrections" / f"{waiting['line']}.json").read_text(encoding="utf-8"))
        self.assertTrue(correction["delivered"])

    def test_a_correction_needs_a_kind_that_the_definitions_know(self) -> None:
        self.finished()
        self.bench.correction_kinds = {"picture": "short-video-production"}
        with self.assertRaises(ProduceError):
            self.bench.correct([{"where": "scene-1", "kind": "music", "note": "x"}], "editor")

    def test_the_board_shows_every_line_and_stage_and_the_command_names_factory_line_and_stage(self) -> None:
        self.start()
        Workbench(self.root / "productions", "p2", executors).produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        found = board(self.root / "productions", bench_of=lambda root, name: Workbench(root, name, executors))
        self.assertEqual({"p1", "p2"}, {row["production"] for row in found["rows"]})
        self.assertEqual({"faceless-intake", "short-video-production"}, {row["line"] for row in found["rows"]})
        first = found["waiting"][0]
        self.assertEqual("track.review", first["stage"])
        self.assertIn(f"--factory {first['factory']} --line {first['line']} --stage track.review", first["command"])
        self.assertEqual([], found["unreadable"])

    def test_a_failed_production_is_said_and_not_left_out_of_the_board(self) -> None:
        self.start()
        self.bench.decide(False, "editor", "no")
        found = board(self.root / "productions", bench_of=lambda root, name: Workbench(root, name, executors))
        self.assertEqual([("p1", "track.review")], [(row["production"], row["stage"]) for row in found["failed"]])
        self.assertEqual([], found["rows"])

    def test_a_command_that_names_another_factory_or_line_does_nothing(self) -> None:
        self.start()
        with self.assertRaises(ProduceError):
            self.bench.expect("newsletter-video", None)
        with self.assertRaises(ProduceError):
            self.bench.expect(None, "faceless-intake", waiting=True)
        self.bench.expect(self.bench.setup()["factory"], "short-video-production", waiting=True)

    def test_one_command_at_a_time_holds_a_production_and_another_production_is_free(self) -> None:
        self.start()
        with only_one(self.bench.directory):
            self.assertTrue(self.bench.is_working())
            with self.assertRaises(ProduceError):
                self.bench.decide(True, "editor")
            other = Workbench(self.root / "productions", "p2", executors)
            self.assertEqual("waiting", other.produce("short-video", "short-video", self.inputs, {"source": "faceless"})["status"])
        self.assertFalse(self.bench.is_working())

    def test_an_existing_production_refuses_new_inputs_and_an_unknown_one_is_not_found(self) -> None:
        self.start()
        with self.assertRaises(ProduceError):
            self.bench.produce("short-video", "short-video", self.inputs, {})
        with self.assertRaises(ProduceError):
            Workbench(self.root / "productions", "nope", executors).progress()

    def test_the_cost_adds_what_was_reported_and_says_when_it_is_not_complete(self) -> None:
        self.start()
        for _ in range(3):
            state = self.bench.decide(True, "editor")
        cost = state["cost"]
        self.assertEqual({"amount": 0.5, "currency": "USD"}, cost["total"])
        self.assertEqual({"input": 200, "output": 20}, cost["tokens"])
        self.assertTrue(cost["complete"])
        stages = {(item["line"], item["stage"]): item for item in cost["stages"]}
        self.assertEqual({"amount": 0.25, "currency": "USD"}, stages[("faceless-intake", "script.write")]["cost"])
        self.assertNotIn("cost", stages[("short-video-production", "track.review")])

    def test_a_skill_that_reports_no_cost_makes_the_total_incomplete_and_never_zero(self) -> None:
        bench = Workbench(self.root / "productions", "p2", lambda snapshot, artifacts, gate: Executors(logic=StandIn(snapshot), agent=StandIn(snapshot), human=gate))  # type: ignore[arg-type]
        state = bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        cost = state["cost"]
        self.assertFalse(cost["complete"])
        self.assertEqual(2, cost["attempts_without_cost"])
        self.assertEqual(0.0, cost["total"]["amount"])

    def test_the_calls_of_claude_that_a_skill_made_are_counted_even_when_the_skill_reported_nothing(self) -> None:
        """A Skill that was stopped reports no cost, but each call of the `claude` CLI was written as it happened."""
        bench = Workbench(self.root / "productions", "p4", lambda snapshot, artifacts, gate: Executors(logic=StandIn(snapshot), agent=StandIn(snapshot), human=gate))  # type: ignore[arg-type]
        state = bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        silent = next(item for item in state["cost"]["stages"] if "cost" not in item)
        events = bench.directory / "records" / silent["run"] / "events" / silent["stage"]
        events.mkdir(parents=True)
        (events / f"{silent['attempt']:03d}.json").write_text(json.dumps([
            {"name": "claude.call", "attributes": {"purpose": "review", "scene": "s1", "attempt": 1, "model": "m", "cost_usd": 0.07, "seconds": 5.0, "tokens_input": 3, "tokens_cache_creation": 1000, "tokens_cache_read": 0, "tokens_output": 9, "answered": True}},
            {"name": "claude.call", "attributes": {"purpose": "review", "scene": "s2", "attempt": 1, "model": "m", "cost_usd": 0.05, "seconds": 4.0, "tokens_input": 3, "tokens_cache_creation": 0, "tokens_cache_read": 1000, "tokens_output": 9, "answered": False}},
        ]))
        cost = bench.cost()
        counted = next(item for item in cost["stages"] if item["run"] == silent["run"] and item["stage"] == silent["stage"])
        self.assertEqual({"amount": 0.12, "currency": "USD"}, counted["cost"])
        self.assertTrue(counted["cost_from_events"])
        self.assertAlmostEqual(0.12, cost["total"]["amount"], places=6)
        calls = cost["claude_cli_calls"]
        self.assertEqual(2, calls["calls"])
        self.assertEqual({"input": 6, "cache_creation": 1000, "cache_read": 1000, "output": 18}, calls["tokens"])
        self.assertEqual(1, calls["by_purpose"]["review"]["unanswered"])

    def test_pairs_and_definition_sets_are_checked(self) -> None:
        self.assertEqual({"a": "1", "b": "x=y"}, parse_pairs(["a=1", "b=x=y"], "input"))
        for bad in (["a"], ["=1"], ["a="], ["a=1", "a=2"]):
            with self.assertRaises(ProduceError):
                parse_pairs(bad, "input")
        with self.assertRaises(ProduceError):
            Workbench(self.root / "productions", "p3", executors).produce("no-such-set", "short-video", self.inputs, {})


class SkillTimeoutTests(unittest.TestCase):
    def test_a_set_gives_a_slow_skill_more_time_and_the_others_keep_the_default(self) -> None:
        from factory_adapters.produce import _TimedLogic, skill_timeouts
        declared = skill_timeouts(DEFINITION_SETS["newsletter-video"])
        self.assertGreater(declared["image.generation"], 1800)
        self.assertEqual({}, skill_timeouts(DEFINITION_SETS["short-video"]))

        class Inner:
            timeout_seconds = 1800

            def execute(self, request: object) -> int:
                return self.timeout_seconds

        class Request:
            def __init__(self, skill_id: str) -> None:
                self.skill_id = skill_id

        timed = _TimedLogic(Inner(), {"slow": 7200})  # type: ignore[arg-type]
        self.assertEqual(7200, timed.execute(Request("slow")))
        self.assertEqual(1800, timed.execute(Request("quick")))
        self.assertEqual(1800, timed.inner.timeout_seconds)


class KeepAwakeTests(unittest.TestCase):
    def test_the_machine_is_kept_awake_while_a_production_advances_and_released_after(self) -> None:
        from unittest import mock

        from factory_adapters import produce

        with mock.patch.object(produce.sys, "platform", "darwin"), mock.patch.object(produce.shutil, "which", return_value="/usr/bin/caffeinate"), mock.patch.object(produce.subprocess, "Popen") as popen:
            with produce.keep_awake():
                popen.assert_called_once()
                self.assertEqual(["caffeinate", "-i", "-w", str(produce.os.getpid())], popen.call_args.args[0])
                popen.return_value.terminate.assert_not_called()
            popen.return_value.terminate.assert_called_once()

    def test_on_another_system_it_does_nothing(self) -> None:
        from unittest import mock

        from factory_adapters import produce

        with mock.patch.object(produce.sys, "platform", "linux"), mock.patch.object(produce.subprocess, "Popen") as popen:
            with produce.keep_awake():
                pass
        popen.assert_not_called()


class CommandLineTests(unittest.TestCase):
    def run_cli(self, *arguments: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = atom_cli.main.main(["factory", *arguments])
        return code, out.getvalue(), err.getvalue()

    def test_the_commands_exist_and_report_a_missing_production_as_an_error(self) -> None:
        with TemporaryDirectory() as directory:
            for command in (("progress", "x"), ("cost", "x"), ("decide", "x", "--role", "editor")):
                code, _out, err = self.run_cli(*command, "--productions-dir", directory)
                self.assertEqual(2, code, command)
                self.assertIn("There is no production 'x'", err)
            code, _out, err = self.run_cli("produce", "x", "--productions-dir", directory)
            self.assertEqual(2, code)
            self.assertIn("--definitions and --recipe", err)


if __name__ == "__main__":
    unittest.main()
