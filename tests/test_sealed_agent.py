"""A Stage with `files: none`: the agent gets no tool, the inputs travel in the prompt and the outputs are written from its answer. No model is called."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from factory_adapters import agents as routing
from factory_adapters.sealed import SealedAgentExecutor, SealedClaudeCli
from factory_core.executors.agent import AgentFailedError
from factory_core.ports import ArtifactRef, SkillRequest


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path

    def resolve(self, ref: ArtifactRef) -> Path:
        return self.path


class Echo(SealedClaudeCli):
    """Answers with what it is given instead of calling a model, and keeps the command and the prompt."""

    def __init__(self, answer: object, folder: Path) -> None:
        super().__init__()
        self.reply, self.folder = answer, folder

    def command(self, workspace: Path, schema: Path, last_message: Path) -> list[str]:
        self.sent = super().command(workspace, schema, last_message)
        script = "import sys,json; open(sys.argv[1],'w').write(sys.stdin.read()); print(sys.argv[2])"
        return [sys.executable, "-c", script, str(self.folder / "prompt.txt"), json.dumps({"structured_output": self.reply, "total_cost_usd": 0.5})]


def request(workspace: Path) -> SkillRequest:
    ref = ArtifactRef(run_id="run", artifact_id="a", type="message", type_version="1.0.0", location="x", sha256="0" * 64)
    return SkillRequest("run", "reply.draft", 1, "skill", [ref], workspace, ("answer",), {"grounded": "The answer is grounded."})


class SealedAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.workspace = self.folder / "work"
        self.workspace.mkdir()
        self.input = self.folder / "message.json"
        self.input.write_text('{"text": "hours?"}', encoding="utf-8")

    def run_with(self, answer: object, source: Path | None = None):  # type: ignore[no-untyped-def]
        cli = Echo(answer, self.folder)
        executor = SealedAgentExecutor(cli, Store(source or self.input))
        return cli, executor.execute(request(self.workspace), "Answer the message.", ["skill"])

    def test_the_command_has_no_tool_and_no_setting_of_the_person(self) -> None:
        cli, _ = self.run_with({"outputs": {"answer": "{}"}, "verdicts": {}})
        self.assertEqual("", cli.sent[cli.sent.index("--tools") + 1])
        self.assertEqual("", cli.sent[cli.sent.index("--setting-sources") + 1])
        self.assertIn("--strict-mcp-config", cli.sent)
        self.assertNotIn("--allowedTools", cli.sent)
        self.assertNotIn("--add-dir", cli.sent)

    def test_the_input_travels_in_the_prompt_and_the_output_is_written_here(self) -> None:
        _, result = self.run_with({"outputs": {"answer": '{"content": "8 to 18"}'}, "verdicts": {"grounded": {"passed": True}}})
        self.assertIn('{"text": "hours?"}', (self.folder / "prompt.txt").read_text(encoding="utf-8"))
        self.assertEqual({"content": "8 to 18"}, json.loads(result.outputs["answer"].read_text(encoding="utf-8")))
        self.assertEqual(0.5, result.cost["amount"])  # type: ignore[index]

    def test_a_name_the_stage_did_not_ask_for_writes_nothing(self) -> None:
        _, result = self.run_with({"outputs": {"../escape": "x", "answer": "plain"}, "verdicts": {}})
        self.assertEqual(["answer"], list(result.outputs))
        self.assertFalse((self.folder / "escape.txt").exists())

    def test_a_directory_and_a_binary_input_are_refused(self) -> None:
        binary = self.folder / "image.bin"
        binary.write_bytes(b"\xff\xfe\x00")
        for source in (self.folder, binary):
            with self.assertRaisesRegex(AgentFailedError, "text and JSON only"):
                self.run_with({"outputs": {}, "verdicts": {}}, source)


class SealedRoutingTests(unittest.TestCase):
    def test_newsletter_text_stages_are_sealed_and_the_default_is_not(self) -> None:
        definitions = Path(__file__).resolve().parents[1] / "definitions" / "newsletter-video"
        config = routing.resolve(None, definitions, {})
        self.assertIsNone(config.default.files)
        self.assertEqual(
            ["none", "none", "none", "none"],
            [config.route_for(stage).files for stage in ("source.extract", "treatment.design", "finishing.plan", "content.adapt")],
        )

    def test_short_video_text_stages_are_sealed_but_the_media_stage_is_not(self) -> None:
        definitions = Path(__file__).resolve().parents[1] / "definitions" / "short-video"
        config = routing.resolve(None, definitions, {})
        self.assertEqual("none", config.route_for("recording.cut").files)
        self.assertEqual("none", config.route_for("script.write").files)
        self.assertIsNone(config.route_for("storyboard.design").files)

    def test_a_stage_inherits_files_none_unless_it_says_otherwise(self) -> None:
        config = routing.parse_config({"default": {"cli": "claude", "files": "none"}, "stages": {"a": {"cli": "claude", "model": "m"}, "b": {"cli": "claude", "files": "workspace"}}}, "t")
        self.assertEqual(["none", "none", "workspace"], [config.route_for(stage).files for stage in ("other", "a", "b")])
        saved = routing.from_saved(config.to_json())
        self.assertEqual(["none", "none", "workspace"], [saved.route_for(stage).files for stage in ("other", "a", "b")])

    def test_without_the_key_nothing_changes(self) -> None:
        config = routing.parse_config({"default": {"cli": "claude"}}, "t")
        self.assertEqual({"cli": "claude"}, config.default.to_json())
        executor = routing.build_executor(config, Store(Path("x")), environment={})
        self.assertNotIsInstance(executor.default, SealedAgentExecutor)

    def test_files_none_builds_the_sealed_executor(self) -> None:
        config = routing.parse_config({"default": {"cli": "claude", "files": "none"}}, "t")
        self.assertIsInstance(routing.build_executor(config, Store(Path("x")), environment={}).default, SealedAgentExecutor)

    def test_codex_and_unknown_values_are_refused(self) -> None:
        for route in ({"cli": "codex", "files": "none"}, {"cli": "claude", "files": "all"}):
            with self.assertRaises(routing.AgentsConfigError):
                routing.parse_config({"default": route}, "t")


if __name__ == "__main__":
    unittest.main()
