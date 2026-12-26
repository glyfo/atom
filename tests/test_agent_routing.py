"""Each agent Stage runs on the CLI and model that the runtime configuration binds to it, and the production remembers it."""

from __future__ import annotations

import json
import subprocess
import unittest
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from factory_adapters import agents as routing
from factory_adapters.produce import DEFINITION_SETS, ProduceError, Workbench
from factory_core.coordinator import Executors
from factory_core.executors.agent import ClaudeCodeCli, CodexCli, RoutedAgentExecutor
from factory_core.ports import SkillRequest
from tests.test_factory_produce import Priced
from tests.test_short_video import lines, make_content

BYPASS = ("dangerously", "full-auto", "danger-full-access", "bypass", "yolo")


class CommandLineTests(unittest.TestCase):
    def command(self, cli):  # type: ignore[no-untyped-def]
        directory = Path("/work")  # the command only names the paths; nothing is read from the directory
        with mock.patch.object(Path, "read_text", return_value="{}"):
            return cli.command(directory, directory / "schema.json", directory / "last.txt")

    def test_claude_without_a_model_is_the_command_of_before(self) -> None:
        command = self.command(ClaudeCodeCli())
        self.assertNotIn("--model", command)
        self.assertEqual(["claude", "-p", "--output-format", "json"], command[:4])

    def test_claude_with_a_model_passes_it_before_the_options_that_take_a_list(self) -> None:
        command = self.command(ClaudeCodeCli(model="opus"))
        self.assertEqual(["claude", "-p", "--model", "opus", "--output-format", "json"], command[:6])
        self.assertLess(command.index("--model"), command.index("--allowedTools"))
        self.assertEqual(["Read", "Write"], command[command.index("--allowedTools") + 1:command.index("--allowedTools") + 3])

    def test_codex_with_and_without_a_model(self) -> None:
        plain, chosen = self.command(CodexCli()), self.command(CodexCli(model="gpt-5-codex"))
        self.assertNotIn("--model", plain)
        self.assertEqual(["codex", "exec", "--model", "gpt-5-codex", "--sandbox", "workspace-write"], chosen[:6])
        self.assertEqual([item for item in chosen if item not in ("--model", "gpt-5-codex")], plain)

    def test_no_command_ever_bypasses_the_permissions_or_the_sandbox(self) -> None:
        for cli in (ClaudeCodeCli(), ClaudeCodeCli(model="opus"), CodexCli(), CodexCli(model="x")):
            text = " ".join(self.command(cli)).lower()
            for word in BYPASS:
                self.assertNotIn(word, text)

    def test_each_cli_says_its_name_and_model(self) -> None:
        self.assertEqual(("claude", "opus"), (ClaudeCodeCli(model="opus").name, ClaudeCodeCli(model="opus").model))
        self.assertEqual(("codex", None), (CodexCli().name, CodexCli().model))


@dataclass
class Cli:
    name: str
    model: str | None = None


class FakeHeadless:
    def __init__(self, name: str, model: str | None = None) -> None:
        self.cli, self.calls = Cli(name, model), []

    def execute(self, request, instructions, allowed_skills):  # type: ignore[no-untyped-def]
        self.calls.append(request.stage_id)
        return f"answer of {self.cli.name}"


def request(stage: str) -> SkillRequest:
    return SkillRequest(run_id="r1", stage_id=stage, attempt=2, skill_id="s", inputs=(), workspace=Path("."))


class RoutedExecutorTests(unittest.TestCase):
    def test_a_stage_goes_to_its_cli_and_an_unknown_stage_to_the_default(self) -> None:
        claude, codex, default = FakeHeadless("claude", "opus"), FakeHeadless("codex"), FakeHeadless("claude")
        seen: list[tuple[str, str, str | None]] = []
        router = RoutedAgentExecutor(default, {"design": claude, "test": codex}, lambda req, name, model: seen.append((req.stage_id, name, model)))  # type: ignore[arg-type]
        self.assertEqual("answer of claude", router.execute(request("design"), "i", ()))
        self.assertEqual("answer of codex", router.execute(request("test"), "i", ()))
        router.execute(request("other"), "i", ())
        self.assertEqual((["design"], ["test"], ["other"]), (claude.calls, codex.calls, default.calls))
        self.assertEqual([("design", "claude", "opus"), ("test", "codex", None), ("other", "claude", None)], seen)


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_example_of_the_task_is_read_as_written(self) -> None:
        path = self.write("agents.yaml", "default: {cli: claude}\nstages:\n  presence.plan:   {cli: claude, model: opus}\n  presence.write:  {cli: claude, model: sonnet}\n  presence.test:   {cli: codex}\n")
        config = routing.resolve(path, None, {})
        self.assertEqual(routing.Route("claude"), config.default)
        self.assertEqual({"presence.plan": routing.Route("claude", "opus"), "presence.write": routing.Route("claude", "sonnet"), "presence.test": routing.Route("codex")}, dict(config.stages))

    def test_block_yaml_and_json_are_read_too(self) -> None:
        block = routing.resolve(self.write("a.yaml", "stages:\n  x:\n    cli: codex\n    model: m\n"), None, {})
        self.assertEqual(routing.Route("codex", "m"), block.stages["x"])
        as_json = routing.resolve(self.write("a.json", json.dumps({"default": {"cli": "codex"}, "stages": {"y": {"cli": "claude", "model": "haiku"}}})), None, {})
        self.assertEqual((routing.Route("codex"), routing.Route("claude", "haiku")), (as_json.default, as_json.stages["y"]))

    def test_lookup_order_is_the_flag_then_the_environment_then_the_file_of_the_definitions_then_the_default(self) -> None:
        flag, env, beside = (self.write(name, f"default: {{cli: codex, model: {name}}}\n") for name in ("flag.yaml", "env.yaml", routing.FILE_NAME))
        definitions = self.root
        environment = {routing.ENVIRONMENT_VARIABLE: str(env)}
        self.assertEqual("flag.yaml", routing.resolve(flag, definitions, environment).default.model)
        self.assertEqual("env.yaml", routing.resolve(None, definitions, environment).default.model)
        self.assertEqual(routing.FILE_NAME, routing.resolve(None, definitions, {}).default.model)
        beside.unlink()
        self.assertEqual(routing.AgentsConfig(), routing.resolve(None, definitions, {}))
        self.assertEqual(routing.Route("claude", None), routing.resolve(None, None, {}).default)

    def test_mistakes_are_refused_with_a_message_that_says_what_to_change(self) -> None:
        cases = {
            "default: {cli: gemini}\n": "unknown cli 'gemini'",
            "stages:\n  x: {cli: claude, temperature: 1}\n": "unknown key temperature",
            "agents: {}\n": "unknown key agents",
            "stages:\n  x: {cli: claude, model: ''}\n": "model must be a non-empty name",
            "stages:\n  x: claude\n": "must say",
        }
        for text, message in cases.items():
            with self.assertRaisesRegex(routing.AgentsConfigError, message):
                routing.resolve(self.write("bad.yaml", text), None, {})
        with self.assertRaisesRegex(routing.AgentsConfigError, "no file at"):
            routing.resolve(self.root / "missing.yaml", None, {})

    def test_a_stage_that_is_not_an_agent_stage_of_the_definitions_is_refused(self) -> None:
        snapshots = lines()
        routing.validate_against(routing.AgentsConfig(stages={"script.write": routing.Route("codex")}), snapshots)
        for stage in ("track.review", "no.such.stage"):  # a human Stage and a name that does not exist
            with self.assertRaisesRegex(routing.AgentsConfigError, f"{stage} is not an agent Stage"):
                routing.validate_against(routing.AgentsConfig(stages={stage: routing.Route("codex")}), snapshots)


class Fakes:
    """Builds, for each Stage, the routed executor that the production would, with stand-ins that do the work."""

    def __init__(self) -> None:
        self.configs: list[routing.AgentsConfig] = []

    def __call__(self, snapshot, artifacts, gate, agents=None, journal=None):  # type: ignore[no-untyped-def]
        self.configs.append(agents)
        stand_in = Priced(snapshot)

        class Headless:
            def __init__(self, route: routing.Route) -> None:
                self.cli = Cli(route.cli, route.model)

            def execute(self, request, instructions, allowed_skills):  # type: ignore[no-untyped-def]
                return stand_in.execute(request, instructions, allowed_skills)

        router = RoutedAgentExecutor(Headless(agents.default), {stage: Headless(route) for stage, route in agents.stages.items()}, journal)  # type: ignore[arg-type]
        return Executors(logic=stand_in, agent=router, human=gate)  # type: ignore[arg-type]


class ProductionTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        snapshots = lines()
        self.inputs = {name: make_content(self.root / "in", snapshots["faceless-intake"], name) for name in ("video-brief", "short-media-profile")}
        self.agents = self.root / "agents.yaml"
        self.agents.write_text("default: {cli: claude}\nstages:\n  script.write: {cli: codex, model: gpt-5-codex}\n", encoding="utf-8")
        self.fakes = Fakes()
        self.bench = Workbench(self.root / "productions", "p1", self.fakes)

    def start(self) -> dict:
        return self.bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"}, str(self.agents))

    def test_the_cost_says_which_cli_and_model_made_each_attempt(self) -> None:
        self.start()
        for _ in range(3):
            state = self.bench.decide(True, "editor")
        stages = {item["stage"]: item for item in state["cost"]["stages"]}
        self.assertEqual(("codex", "gpt-5-codex"), (stages["script.write"]["agent_cli"], stages["script.write"]["agent_model"]))
        other_agent = next(item for item in state["cost"]["stages"] if "agent_cli" in item and item["stage"] != "script.write")
        self.assertEqual(("claude", "default"), (other_agent["agent_cli"], other_agent["agent_model"]))
        self.assertNotIn("agent_cli", stages["track.review"])

    def test_the_routing_is_recorded_when_the_production_starts_and_a_resume_uses_it_even_if_the_file_changed(self) -> None:
        self.start()
        saved = json.loads((self.root / "productions" / "p1" / "production.json").read_text(encoding="utf-8"))["agents"]
        self.assertEqual({"cli": "codex", "model": "gpt-5-codex"}, saved["stages"]["script.write"])
        self.agents.write_text("default: {cli: codex}\nstages:\n  script.write: {cli: claude, model: opus}\n", encoding="utf-8")
        fakes = Fakes()
        again = Workbench(self.root / "productions", "p1", fakes)
        again.decide(True, "editor")
        self.assertTrue(fakes.configs)
        for config in fakes.configs:
            self.assertEqual(routing.Route("codex", "gpt-5-codex"), config.stages["script.write"])
            self.assertEqual(routing.Route("claude"), config.default)

    def test_progress_says_the_cli_and_model_of_the_stage_that_waits_and_the_whole_routing(self) -> None:
        state = self.start()
        self.assertEqual("codex", state["agents"]["stages"]["script.write"]["cli"])
        self.assertEqual(["track.review"], [item["stage"] for item in state["decisions_wanted"]])

    def test_a_bad_file_or_an_unknown_stage_stops_the_production_before_it_starts(self) -> None:
        self.agents.write_text("stages:\n  no.such.stage: {cli: codex}\n", encoding="utf-8")
        with self.assertRaisesRegex(ProduceError, "no.such.stage is not an agent Stage"):
            self.start()
        self.assertFalse((self.root / "productions" / "p1" / "production.json").exists())
        self.agents.write_text("default: {cli: nope}\n", encoding="utf-8")
        with self.assertRaisesRegex(ProduceError, "unknown cli 'nope'"):
            self.start()

    def test_an_existing_production_refuses_a_new_agents_file(self) -> None:
        self.start()
        with self.assertRaisesRegex(ProduceError, "keeps the agents it started with"):
            self.bench.produce("short-video", "short-video", {}, {}, str(self.agents))

    def test_without_an_override_the_production_uses_the_shipped_short_video_routes(self) -> None:
        bench = Workbench(self.root / "productions", "p2", self.fakes)
        with mock.patch.dict("os.environ", {}, clear=False) as env:
            env.pop(routing.ENVIRONMENT_VARIABLE, None)
            state = bench.produce("short-video", "short-video", self.inputs, {"source": "faceless"})
        self.assertEqual({"cli": "claude"}, state["agents"]["default"])
        self.assertEqual(
            {"recording.cut": {"cli": "claude", "files": "none"}, "script.write": {"cli": "claude", "files": "none"}},
            state["agents"]["stages"],
        )


class DoctorTests(unittest.TestCase):
    def test_only_the_clis_that_are_used_are_checked_and_each_reports_its_version(self) -> None:
        used = routing.uses([routing.AgentsConfig(routing.Route("claude"), {"a": routing.Route("claude", "opus")})])
        self.assertEqual({"claude": ["(default)", "a"]}, used)

        def run(command, **_options):  # type: ignore[no-untyped-def]
            return subprocess.CompletedProcess(command, 0, stdout="2.1.0 (Claude Code)\n", stderr="")

        with mock.patch("shutil.which", side_effect=lambda name: f"/bin/{name}"):
            report = routing.check_clis(used, run)
        self.assertEqual([("claude", "passed", "2.1.0 (Claude Code)")], [(item["cli"], item["result"], item["version"]) for item in report])

    def test_a_used_cli_that_is_missing_is_reported_and_an_unused_one_is_not_looked_for(self) -> None:
        used = routing.uses([routing.AgentsConfig(routing.Route("claude"), {"t": routing.Route("codex")})])
        with mock.patch("shutil.which", side_effect=lambda name: "/bin/claude" if name == "claude" else None):
            report = routing.check_clis(used, lambda command, **_o: subprocess.CompletedProcess(command, 0, stdout="v", stderr=""))
        self.assertEqual({"claude": "passed", "codex": "missing"}, {item["cli"]: item["result"] for item in report})
        only_claude = routing.uses([routing.AgentsConfig()])
        self.assertEqual(["claude"], list(only_claude))

    def test_the_doctor_command_reports_the_agents_of_the_file_it_is_given(self) -> None:
        import atom_cli.main as main

        with TemporaryDirectory() as directory:
            path = Path(directory) / "agents.yaml"
            path.write_text("default: {cli: claude}\nstages:\n  s: {cli: codex}\n", encoding="utf-8")
            with mock.patch("shutil.which", return_value=None):
                report = main.agents_report(str(path))
        self.assertEqual("failed", report["result"])
        self.assertEqual(["claude", "codex"], [item["cli"] for item in report["clis"]])
        self.assertEqual("failed", main.agents_report(str(Path(directory) / "nope.yaml"))["result"])

    def test_only_newsletter_chooses_models_and_short_video_seals_its_text_stages(self) -> None:
        for name, root in DEFINITION_SETS.items():
            config = routing.resolve(None, root, {})
            expected = {
                "newsletter-video": {"source.extract": "claude-haiku-5-5", "treatment.design": "claude-opus-5-6", "finishing.plan": "claude-haiku-5-5", "content.adapt": None},
                "short-video": {"recording.cut": None, "script.write": None},
            }.get(name, {})
            self.assertEqual(expected, {stage: route.model for stage, route in config.stages.items()}, name)


if __name__ == "__main__":
    unittest.main()
