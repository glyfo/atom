"""The executors of factory_core, run against real subprocesses that play the part of a Skill or of an agent CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import load_definitions
from factory_core.executors.agent import AgentFailedError, ClaudeCodeCli, CodexCli, HeadlessAgentExecutor, answer_schema
from factory_core.executors.command import CommandFailedError, CommandSkillExecutor
from factory_core.executors.process import run_process
from factory_core.executors.results import ExecutorOutputError, contained, parse_result
from factory_core.ports import ArtifactRef, GateDecision, SkillRequest
from factory_core.records import RecordStore

from tests.test_factory_core_scenarios import FIXTURE, FakeClock

PYTHON = sys.executable


def script(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


def make_request(workspace: Path, inputs: tuple[ArtifactRef, ...] = (), outputs: tuple[str, ...] = ("draft",), criteria: dict[str, str] | None = None) -> SkillRequest:
    workspace.mkdir(parents=True, exist_ok=True)
    return SkillRequest("run-1", "draft.write", 1, "draft.compose", inputs, workspace, outputs, criteria or {"draft-follows-outline": "Every section appears."})


class ProcessTests(unittest.TestCase):
    def test_a_command_that_runs_too_long_is_stopped(self) -> None:
        with TemporaryDirectory() as temporary:
            result = run_process([PYTHON, "-c", "import time; time.sleep(30)"], cwd=Path(temporary), timeout_seconds=1)
            self.assertTrue(result.timed_out)

    def test_output_is_bounded_and_marked(self) -> None:
        with TemporaryDirectory() as temporary:
            result = run_process([PYTHON, "-c", "print('x' * 3_000_000)"], cwd=Path(temporary), max_output_bytes=1000)
            self.assertLess(len(result.stdout), 2000)
            self.assertIn("truncated", result.stdout)

    def test_the_command_gets_no_shell_and_does_not_inherit_secrets(self) -> None:
        os.environ["FACTORY_TEST_SECRET"] = "s3cret"
        self.addCleanup(os.environ.pop, "FACTORY_TEST_SECRET", None)
        with TemporaryDirectory() as temporary:
            code = "import os,sys; print(sys.argv[1], os.environ.get('FACTORY_TEST_SECRET'), os.environ.get('KEPT'))"
            result = run_process([PYTHON, "-c", code, "$(echo injected); echo more"], cwd=Path(temporary), environment={"KEPT": "yes"})
            self.assertEqual(result.stdout.strip(), "$(echo injected); echo more None yes")

    def test_a_non_positive_limit_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            run_process([PYTHON, "-c", "pass"], cwd=Path("."), timeout_seconds=0)


class ResultParsingTests(unittest.TestCase):
    def test_outputs_must_be_files_inside_the_workspace(self) -> None:
        with TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "work"
            workspace.mkdir()
            (workspace / "ok.json").write_text("{}", encoding="utf-8")
            outside = Path(temporary) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            (workspace / "link.json").symlink_to(outside)
            self.assertEqual(contained(workspace, "ok.json"), (workspace / "ok.json").resolve())
            (workspace / "folder").mkdir()
            self.assertEqual(contained(workspace, "folder"), (workspace / "folder").resolve())
            for bad in ("../outside.json", str(outside), "missing.json", "link.json", "", None, 5):
                with self.subTest(bad=bad), self.assertRaises(ExecutorOutputError):
                    contained(workspace, bad)

    def test_the_result_shape_is_checked(self) -> None:
        with TemporaryDirectory() as temporary:
            workspace = Path(temporary)
            (workspace / "a.json").write_text("{}", encoding="utf-8")
            result = parse_result({"outputs": {"draft": "a.json"}, "verdicts": {"c1": True, "c2": {"passed": False, "reason": "no"}}, "notes": "n"}, workspace)
            self.assertEqual([(v.criterion_id, v.passed, v.reason) for v in result.verdicts], [("c1", True, ""), ("c2", False, "no")])
            self.assertEqual(parse_result({"not_covered": "cannot"}, workspace).not_covered, "cannot")
            for bad in ([], {"outputs": []}, {"verdicts": []}, {"verdicts": {"c": "yes"}}, {"not_covered": 5}, {"verdicts": {"c": {"passed": "yes"}}}):
                with self.subTest(bad=bad), self.assertRaises(ExecutorOutputError):
                    parse_result(bad, workspace)


class CommandExecutorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.store = FileArtifactStore(self.root / "store")

    def executor(self, body: str, **limits: int) -> tuple[CommandSkillExecutor, Path]:
        path = script(self.root, "skill.py", body)
        return CommandSkillExecutor({"draft.compose": [PYTHON, str(path)]}, self.store, **limits), path

    def test_a_skill_gets_the_request_on_stdin_and_returns_outputs_and_verdicts(self) -> None:
        source = self.root / "outline.json"
        source.write_text(json.dumps({"sections": ["a"]}), encoding="utf-8")
        ref = self.store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")
        executor, _ = self.executor("""
            import json, sys
            request = json.load(sys.stdin)
            text = open(request["inputs"][0]["path"], encoding="utf-8").read()
            open("draft.json", "w", encoding="utf-8").write(json.dumps({"text": text, "stage": request["stage"], "outputs": request["outputs"]}))
            print(json.dumps({"outputs": {"draft": "draft.json"}, "verdicts": {"draft-follows-outline": True}}))
        """)
        result = executor.execute(make_request(self.root / "w", (ref,)))
        written = json.loads(result.outputs["draft"].read_text(encoding="utf-8"))
        self.assertEqual((written["stage"], written["outputs"]), ("draft.write", ["draft"]))
        self.assertIn("sections", written["text"])
        self.assertTrue(result.verdicts[0].passed)

    def test_a_skill_that_is_not_registered_never_runs(self) -> None:
        executor, _ = self.executor("print('{}')")
        request = make_request(self.root / "w")
        with self.assertRaises(CommandFailedError):
            CommandSkillExecutor({}, self.store).execute(request)
        other = SkillRequest("run-1", "s", 1, "other.skill", (), request.workspace)
        with self.assertRaises(CommandFailedError):
            executor.execute(other)

    def test_a_failure_a_timeout_and_a_bad_answer_are_errors_that_carry_the_reason(self) -> None:
        cases = {
            "exit": ("import sys; sys.stderr.write('disk full'); sys.exit(3)", "disk full"),
            "not json": ("print('hello')", "cannot be used"),
            "escape": ("import json; print(json.dumps({'outputs': {'draft': '/etc/passwd'}}))", "cannot be used"),
        }
        for name, (body, expected) in cases.items():
            with self.subTest(name):
                executor, _ = self.executor(body)
                with self.assertRaises(CommandFailedError) as raised:
                    executor.execute(make_request(self.root / f"w-{name}"))
                self.assertIn(expected, str(raised.exception))
        slow, _ = self.executor("import time; time.sleep(30)", timeout_seconds=1)
        with self.assertRaises(CommandFailedError) as raised:
            slow.execute(make_request(self.root / "w-slow"))
        self.assertIn("timed out", str(raised.exception))


FAKE_CLAUDE = """
    import json, sys
    prompt = sys.stdin.read()
    assert "Skills you may use: draft.compose." in prompt, prompt
    assert "one paragraph for each section" in prompt
    assert "- draft" in prompt and "draft-follows-outline" in prompt
    json.dump({"text": "written by the fake agent"}, open("outputs/draft.json", "w"))
    answer = {"outputs": {"draft": "outputs/draft.json"}, "verdicts": {"draft-follows-outline": {"passed": True, "reason": "ok"}}, "not_covered": None}
    print(json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": answer}))
"""
FAKE_CODEX = """
    import json, sys
    prompt = sys.stdin.read()
    assert "Skills you may use: draft.compose." in prompt
    last = sys.argv[sys.argv.index("--output-last-message") + 1]
    json.dump({"text": "written by the fake agent"}, open("outputs/draft.json", "w"))
    open(last, "w").write(json.dumps({"outputs": {"draft": "outputs/draft.json"}, "verdicts": {"draft-follows-outline": {"passed": True}}, "not_covered": None}))
    print(json.dumps({"event": "done"}))
"""


class AgentExecutorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.store = FileArtifactStore(self.root / "store")
        source = self.root / "outline.json"
        source.write_text(json.dumps({"sections": ["a"]}), encoding="utf-8")
        self.ref = self.store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")

    def run_agent(self, cli: object, **limits: int):  # type: ignore[no-untyped-def]
        executor = HeadlessAgentExecutor(cli, self.store, **limits)  # type: ignore[arg-type]
        return executor.execute(make_request(self.root / "w", (self.ref,)), "# Compose\n\nWrite one paragraph for each section.", ("draft.compose",))

    def test_the_claude_code_adapter_runs_the_cli_with_structured_output_and_returns_a_result(self) -> None:
        cli = ClaudeCodeCli([PYTHON, str(script(self.root, "claude.py", FAKE_CLAUDE))])
        result = self.run_agent(cli)
        self.assertEqual(json.loads(result.outputs["draft"].read_text(encoding="utf-8"))["text"], "written by the fake agent")
        self.assertTrue(result.verdicts[0].passed)

    def test_the_prompt_and_the_answer_are_handed_to_the_runtime_that_keeps_them(self) -> None:
        kept: list[tuple[str, str, int]] = []
        executor = HeadlessAgentExecutor(ClaudeCodeCli([PYTHON, str(script(self.root, "claude.py", FAKE_CLAUDE))]), self.store,
                                         on_transcript=lambda request, prompt, stdout, stderr, code: kept.append((prompt, stdout, code)))
        executor.execute(make_request(self.root / "w", (self.ref,)), "# Compose\n\nWrite one paragraph for each section.", ("draft.compose",))
        self.assertEqual(1, len(kept))
        self.assertIn("Write one paragraph for each section.", kept[0][0])
        self.assertEqual(0, kept[0][2])
        self.assertTrue(kept[0][1])

    def test_a_directory_input_keeps_its_tree_and_a_file_keeps_its_suffix(self) -> None:
        package = self.root / "package"
        (package / "nested").mkdir(parents=True)
        (package / "manifest.json").write_text("{}", encoding="utf-8")
        (package / "nested" / "audio.wav").write_bytes(b"RIFF")
        folder = self.store.put("run-1", "track", "1.0.0", package, {"kind": "imported", "source": "test"}, "passed")
        recording = self.root / "talk.mp4"
        recording.write_bytes(b"video")
        movie = self.store.put("run-1", "recording", "1.0.0", recording, {"kind": "imported", "source": "test"}, "passed")
        executor = HeadlessAgentExecutor(ClaudeCodeCli([PYTHON, str(script(self.root, "claude.py", FAKE_CLAUDE))]), self.store)
        executor.execute(make_request(self.root / "w", (self.ref, folder, movie)), "# Compose\n\nWrite one paragraph for each section.", ("draft.compose",))
        inputs = self.root / "w" / "inputs"
        self.assertEqual(b"RIFF", (inputs / "track" / "nested" / "audio.wav").read_bytes())
        self.assertTrue((inputs / "track" / "manifest.json").is_file())
        self.assertTrue((inputs / "recording.mp4").is_file())
        self.assertFalse((inputs / "track" / "manifest.json").stat().st_mode & stat.S_IWUSR)

    def test_the_codex_adapter_reads_the_last_message(self) -> None:
        result = self.run_agent(CodexCli([PYTHON, str(script(self.root, "codex.py", FAKE_CODEX))]))
        self.assertEqual(result.outputs["draft"].name, "draft.json")

    def test_inputs_are_copied_read_only_and_outputs_have_a_directory(self) -> None:
        self.run_agent(ClaudeCodeCli([PYTHON, str(script(self.root, "claude.py", FAKE_CLAUDE))]))
        copied = self.root / "w" / "inputs" / "outline.json"
        self.assertTrue(copied.is_file())
        self.assertFalse(copied.stat().st_mode & stat.S_IWUSR)
        self.assertTrue((self.root / "w" / "outputs").is_dir())

    def test_the_commands_never_bypass_the_sandbox_or_the_permissions(self) -> None:
        schema, message = self.root / "schema.json", self.root / "message.txt"
        schema.write_text(json.dumps(answer_schema(("draft",), {"c": "d"})), encoding="utf-8")
        claude = ClaudeCodeCli().command(self.root, schema, message)
        codex = CodexCli().command(self.root, schema, message)
        self.assertIn("--permission-mode", claude)
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "dontAsk")
        self.assertNotIn("bypassPermissions", " ".join(claude))
        self.assertEqual(codex[codex.index("--sandbox") + 1], "workspace-write")
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", codex)
        self.assertEqual(codex[-1], "-")
        with self.assertRaises(ValueError):
            CodexCli(sandbox="danger-full-access")

    def test_a_failed_slow_or_unusable_agent_is_an_error_and_never_a_result(self) -> None:
        cases = {
            "exit": ("import sys; sys.stderr.write('auth expired'); sys.exit(1)", "auth expired"),
            "cli error": ("import json; print(json.dumps({'is_error': True, 'result': 'quota'}))", "quota"),
            "not json": ("print('sure, here is your draft')", "cannot be used"),
            "escape": ("import json; print(json.dumps({'structured_output': {'outputs': {'draft': '../../x'}}}))", "cannot be used"),
        }
        for name, (body, expected) in cases.items():
            with self.subTest(name):
                with self.assertRaises(AgentFailedError) as raised:
                    self.run_agent(ClaudeCodeCli([PYTHON, str(script(self.root, f"{name.replace(' ', '-')}.py", body))]))
                self.assertIn(expected, str(raised.exception))
        slow = ClaudeCodeCli([PYTHON, str(script(self.root, "slow.py", "import time; time.sleep(30)"))])
        with self.assertRaises(AgentFailedError) as raised:
            self.run_agent(slow, timeout_seconds=1)
        self.assertIn("timed out", str(raised.exception))

    def test_a_run_goes_end_to_end_through_real_processes(self) -> None:
        outline = script(self.root, "outline_skill.py", """
            import json, sys
            request = json.load(sys.stdin)
            brief = json.load(open(request["inputs"][0]["path"]))
            json.dump({"sections": [brief["topic"], "summary"]}, open("outline.json", "w"))
            print(json.dumps({"outputs": {"outline": "outline.json"}, "verdicts": {"outline-has-sections": True}}))
        """)
        package = script(self.root, "package_skill.py", """
            import json, sys
            request = json.load(sys.stdin)
            approved = json.load(open(request["inputs"][0]["path"]))
            json.dump({"files": [approved["text"]]}, open("package.json", "w"))
            print(json.dumps({"outputs": {"package": "package.json"}, "verdicts": {"package-complete": True}}))
        """)
        agent_script = script(self.root, "claude2.py", """
            import json, sys
            prompt = sys.stdin.read()
            outline = json.load(open("inputs/outline.json"))
            json.dump({"text": " ".join(outline["sections"])}, open("outputs/draft.json", "w"))
            answer = {"outputs": {"draft": "outputs/draft.json"}, "verdicts": {"draft-follows-outline": {"passed": True}}}
            print(json.dumps({"is_error": False, "structured_output": answer}))
        """)

        class Gate:
            def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision | None:
                return GateDecision(True, "editor")

        snapshot = load_definitions(FIXTURE, "toy", "brief-to-package")
        store = FileArtifactStore(self.root / "e2e-store")
        records = RecordStore(self.root / "e2e-records")
        logic = CommandSkillExecutor({"outline.structure": [PYTHON, str(outline)], "package.assemble": [PYTHON, str(package)]}, store)
        agent = HeadlessAgentExecutor(ClaudeCodeCli([PYTHON, str(agent_script)]), store)
        coordinator = Coordinator(snapshot, records, store, Executors(logic=logic, agent=agent, human=Gate()), FakeClock(), self.root / "e2e-work")
        brief = self.root / "brief.json"
        brief.write_text(json.dumps({"topic": "tea"}), encoding="utf-8")
        run_id = coordinator.start({"brief": brief}, run_id="run-e2e")
        run = coordinator.advance(run_id)
        self.assertEqual(run["status"], "done")
        package_id = records.attempts(run_id, "package.build")[0]["outputs"][0]
        self.assertEqual(json.loads(store.resolve(store.get(run_id, package_id)).read_text(encoding="utf-8")), {"files": ["tea summary"]})
        entries = [entry["executor"] for stage in snapshot.line.stages for entry in records.attempts(run_id, stage)[0]["executors"]]
        self.assertEqual(entries, ["logic", "agent", "human", "logic"])
        sources = records.attempts(run_id, "draft.write")[0]["criteria"]
        self.assertEqual(sources, [{"id": "draft-follows-outline", "passed": True, "source": "semantic"}])


if __name__ == "__main__":
    unittest.main()



class ProducedChainingTests(unittest.TestCase):
    def test_the_command_receives_what_the_skills_before_it_produced(self) -> None:
        with TemporaryDirectory() as temporary:
            store = FileArtifactStore(Path(temporary) / "store")
            request = SkillRequest("run-1", "stage", 1, "second", (), Path(temporary), ("outline",), {}, {"outline": Path(temporary) / "first.json"})
            code = "import json,sys; r=json.load(sys.stdin); print(json.dumps({'outputs': {}, 'verdicts': {}, 'notes': r['produced']['outline']}))"
            result = CommandSkillExecutor({"second": [PYTHON, "-c", code]}, store).execute(request)
            self.assertTrue(result.notes.endswith("first.json"))
