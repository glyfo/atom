"""What the Skills and the agents say about their own work is kept and traced by the adapters of Atom, and Core knows nothing of it."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from factory_adapters.observing import EventKeepingExecutor, RecordingAgentExecutor
from factory_adapters.tracing import skill_events_in
from factory_core.artifacts import FileArtifactStore
from factory_core.executors.agent import ClaudeCodeCli

from tests.test_factory_core_executors import FAKE_CLAUDE, PYTHON, make_request, script


class EventKeepingTests(unittest.TestCase):
    def test_the_events_of_an_attempt_outlive_its_workspace_and_a_failed_skill_keeps_them_too(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "work" / "run-1" / "video.render" / "001"
            workspace.mkdir(parents=True)

            class Inner:
                def __init__(self, fail: bool) -> None:
                    self.fail = fail

                def execute(self, request, *arguments, **keywords):  # type: ignore[no-untyped-def]
                    (request.workspace / "trace-events.json").write_text(json.dumps([{"name": "render.provider", "attributes": {"provider": "remote.gpu"}}]), encoding="utf-8")
                    if self.fail:
                        raise RuntimeError("the render failed")
                    return "result"

            request = SimpleNamespace(run_id="run-1", stage_id="video.render", attempt=1, workspace=workspace)
            self.assertEqual("result", EventKeepingExecutor(Inner(False), root / "records").execute(request))
            kept = root / "records" / "run-1" / "events" / "video.render" / "001.json"
            self.assertEqual("remote.gpu", json.loads(kept.read_text(encoding="utf-8"))[0]["attributes"]["provider"])
            kept.unlink()
            with self.assertRaises(RuntimeError):
                EventKeepingExecutor(Inner(True), root / "records").execute(request)
            self.assertTrue(kept.is_file())  # what a Skill measured before it failed is the most useful

    def test_a_skill_that_wrote_nothing_leaves_nothing(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "w").mkdir()
            inner = SimpleNamespace(execute=lambda request, *a, **k: "ok")
            request = SimpleNamespace(run_id="r", stage_id="s", attempt=1, workspace=root / "w")
            EventKeepingExecutor(inner, root / "records").execute(request)
            self.assertFalse((root / "records").exists())


class SkillEventsInTests(unittest.TestCase):
    def test_what_a_skill_left_in_its_output_counts_once_in_the_whole_production(self) -> None:
        with TemporaryDirectory() as directory:
            folder = Path(directory)

            class Store:
                def resolve(self, ref: object) -> Path:
                    return folder

            self.assertEqual([], skill_events_in(Store(), object(), set()))
            (folder / "trace-events.json").write_text(json.dumps([{"name": "image.attempt", "attributes": {"scene": "scene-1"}}]), encoding="utf-8")
            seen: set[str] = set()
            self.assertEqual(["image.attempt"], [item["name"] for item in skill_events_in(Store(), object(), seen)])
            self.assertEqual([], skill_events_in(Store(), object(), seen))  # a later Stage that inherits the folder does not repeat them
            (folder / "trace-events.json").write_text("not json", encoding="utf-8")
            self.assertEqual([], skill_events_in(Store(), object(), None))


class RecordingAgentTests(unittest.TestCase):
    def test_the_prompt_and_the_answer_of_an_agent_are_handed_to_whoever_keeps_them(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = FileArtifactStore(root / "store")
            source = root / "outline.json"
            source.write_text(json.dumps({"sections": ["a"]}), encoding="utf-8")
            ref = store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")
            kept: list[tuple[str, str, int, dict]] = []
            executor = RecordingAgentExecutor(ClaudeCodeCli([PYTHON, str(script(root, "claude.py", FAKE_CLAUDE))]), store,
                                              on_transcript=lambda request, prompt, stdout, stderr, code, timing: kept.append((prompt, stdout, code, timing)))
            result = executor.execute(make_request(root / "w", (ref,)), "# Compose\n\nWrite one paragraph for each section.", ("draft.compose",))
            self.assertEqual("written by the fake agent", json.loads(result.outputs["draft"].read_text(encoding="utf-8"))["text"])  # Core's executor works as it did
            self.assertEqual(1, len(kept))
            self.assertIn("Write one paragraph for each section.", kept[0][0])
            self.assertEqual(0, kept[0][2])
            self.assertTrue(kept[0][1])
            self.assertGreaterEqual(kept[0][3]["wall_seconds"], kept[0][3]["answered_after_seconds"])  # the time before the CLI answered is part of the time of the attempt


class LeanAgentTests(unittest.TestCase):
    def test_an_agent_is_given_the_tools_it_uses_and_not_the_whole_of_claude_code(self) -> None:
        import os
        from unittest import mock
        from factory_adapters.agents import CLIS
        with TemporaryDirectory() as directory:
            root = Path(directory)
            schema = root / "schema.json"
            schema.write_text("{}")
            lean = CLIS["claude"]().command(root, schema, root / "last")
            for flag in ("--strict-mcp-config", "--disable-slash-commands", "--setting-sources"):
                self.assertIn(flag, lean)
            self.assertEqual("Read,Write", lean[lean.index("--tools") + 1])
            with mock.patch.dict(os.environ, {"ATOM_AGENT_LEAN": "off"}):
                self.assertNotIn("--tools", CLIS["claude"]().command(root, schema, root / "last"))


class RevisionNotesTests(unittest.TestCase):
    def test_the_agent_that_makes_a_rejected_line_again_is_told_why_it_was_rejected(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = FileArtifactStore(root / "store")
            source = root / "outline.json"
            source.write_text(json.dumps({"sections": ["a"]}), encoding="utf-8")
            ref = store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")
            kept: list[str] = []
            executor = RecordingAgentExecutor(ClaudeCodeCli([PYTHON, str(script(root, "claude.py", FAKE_CLAUDE))]), store, on_transcript=lambda request, prompt, *rest: kept.append(prompt),
                                              notes_for=lambda request: "A person rejected the previous version of this work.\nReason: too generic")
            executor.execute(make_request(root / "w", (ref,)), "# Compose\n\nWrite one paragraph for each section.", ("draft.compose",))
            self.assertIn("Reason: too generic", kept[0])
            self.assertIn("Write one paragraph for each section.", kept[0])  # the instructions of the Stage are still there

    def test_the_workbench_finds_the_notes_of_the_run_that_a_revision_opened_and_of_no_other(self) -> None:
        from factory_adapters.produce import Workbench
        with TemporaryDirectory() as directory:
            bench = Workbench(Path(directory), "p1")
            folder = bench.directory / "records" / "productions" / "p1.revisions"
            folder.mkdir(parents=True)
            (folder / "line--002.json").write_text(json.dumps({"run": "p1--line--r2", "reason": "the hook is weak", "feedback": [{"findings": [{"target": "hook", "defect": "generic-subject", "note": "an empty hall"}]}]}), encoding="utf-8")
            notes = bench._revision_notes(SimpleNamespace(run_id="p1--line--r2"))
            self.assertIn("the hook is weak", notes)
            self.assertIn("hook: generic-subject (an empty hall)", notes)
            self.assertEqual("", bench._revision_notes(SimpleNamespace(run_id="p1--line")))


class AtomHumanGateTests(unittest.TestCase):
    def test_the_gate_keeps_what_a_person_found_and_when_and_core_still_reads_the_decision(self) -> None:
        from factory_adapters.gates import AtomHumanGate
        from factory_core.gates import FileHumanGate
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = FileArtifactStore(root / "store")
            source = root / "x.json"
            source.write_text("{}", encoding="utf-8")
            ref = store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")
            gate = AtomHumanGate(root / "gates")
            gate.record("run-1", "assets.approve", ref, False, "editor", "too dark", [{"target": "cta", "defect": "too-dark"}])
            extras = gate.extras("run-1", "assets.approve", ref)
            self.assertEqual([{"target": "cta", "defect": "too-dark"}], extras["findings"])
            self.assertRegex(extras["decided_at"], r"^\d{4}-\d\d-\d\dT")
            decision = FileHumanGate(root / "gates").decision("run-1", "assets.approve", ref)  # the gate of Core reads the same file
            self.assertEqual((False, "editor", "too dark"), (decision.approved, decision.role, decision.reason))
            with self.assertRaises(Exception):
                gate.record("run-1", "assets.approve", ref, True, "editor")  # a decision is never replaced


if __name__ == "__main__":
    unittest.main()
