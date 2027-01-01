"""What an agent is told about its outputs and its Skills, with an invented Factory."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.definitions import DefinitionError, load_definitions
from factory_core.executors.agent import ClaudeCodeCli, HeadlessAgentExecutor, answer_schema, prompt_for
from factory_core.ports import SkillRequest


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def artifact(root: Path, name: str, required: str) -> None:
    write(root, f"artifacts/{name}/artifact.yaml", f"id: {name}\nversion: 0.0.1\nname: {name}\ndescription: Invented.\nformat: json\ncontract:\n  required_fields:\n    - {required}\n")


def invented(root: Path) -> None:
    write(root, "factories/garden/factory.yaml", "id: garden\nversion: 0.0.1\nname: Garden\npurpose: Plan a garden.\nlines:\n  - planning\noutputs:\n  - plan\n")
    write(root, "factories/garden/lines/planning.yaml", "id: planning\nversion: 0.0.1\nname: Planning\ndescription: Plan.\ninput_artifacts:\n  - wishes\noutput_artifacts:\n  - plan\nstages:\n  - plan.draft\n")
    write(root, "factories/garden/stages/plan.draft.yaml", "id: plan.draft\nversion: 0.0.1\nname: Draft\nobjective: Draft the plan.\ninput_artifacts:\n  - wishes\noutput_artifacts:\n  - plan\nexecution:\n  mode: adaptive\n  executor: agent\nskills:\n  - plan.method\nacceptance:\n  complete: Every wish is placed.\n")
    write(root, "skills/garden/plan.method/skill.yaml", "id: plan.method\nversion: 0.0.1\nname: Plan\ndescription: Plan.\nimplementation:\n  type: instructional\n  entrypoint: SKILL.md\n")
    write(root, "skills/garden/plan.method/SKILL.md", "Place the tallest plants first.\n")
    artifact(root, "wishes", "wishes")
    artifact(root, "plan", "beds")


SCHEMA = {"type": "object", "properties": {"beds": {"type": "array", "items": {"type": "string"}}}}


class AgentContractTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        invented(self.root)

    def load(self):
        return load_definitions(self.root, "garden", "planning")

    def request(self, snapshot) -> SkillRequest:
        from factory_core.coordinator import Coordinator

        coordinator = Coordinator.__new__(Coordinator)
        coordinator.snapshot = snapshot
        (self.root / "work").mkdir(exist_ok=True)
        return coordinator._request("r", snapshot.stages["plan.draft"], [], 1, self.root / "work", "plan.method")

    def prompt(self, request: SkillRequest) -> str:
        return prompt_for(request, "method", ("plan.method",), {})

    def test_the_agent_is_told_the_format_and_the_required_fields(self) -> None:
        text = self.prompt(self.request(self.load()))
        self.assertIn("- plan: format json", text)
        self.assertIn("required fields: beds", text)
        self.assertNotIn("JSON Schema", text)
        self.assertNotIn("skills/", text)

    def test_the_agent_is_told_the_schema_when_there_is_one(self) -> None:
        write(self.root, "artifacts/plan/schema.json", json.dumps(SCHEMA))
        text = self.prompt(self.request(self.load()))
        self.assertIn('"items":{"type":"string"}', text)

    def test_a_schema_or_an_example_changes_the_digest_and_its_absence_does_not(self) -> None:
        before = self.load().digest
        self.assertEqual(before, self.load().digest)
        write(self.root, "artifacts/plan/schema.json", json.dumps(SCHEMA))
        with_schema = self.load().digest
        write(self.root, "skills/garden/plan.method/examples/good.md", "A good plan.\n")
        with_example = self.load().digest
        write(self.root, "skills/garden/plan.method/examples/good.md", "A better plan.\n")
        self.assertEqual(4, len({before, with_schema, with_example, self.load().digest}))

    def test_a_schema_that_is_not_json_is_a_problem(self) -> None:
        write(self.root, "artifacts/plan/schema.json", "{")
        with self.assertRaises(DefinitionError):
            self.load()

    def test_an_example_that_leaves_the_skill_is_a_problem(self) -> None:
        write(self.root, "outside.md", "secret\n")
        folder = self.root / "skills/garden/plan.method/examples"
        folder.mkdir()
        (folder / "link.md").symlink_to(self.root / "outside.md")
        with self.assertRaises(DefinitionError):
            self.load()

    def test_a_remark_has_its_own_field(self) -> None:
        self.assertIn("notes", answer_schema(("plan",), {})["properties"])
        self.assertIn("put any remark in notes", self.prompt(self.request(self.load())))

    def test_an_artifact_may_say_what_it_is_and_about_what(self) -> None:
        path = self.root / "artifacts/plan/artifact.yaml"
        plain = path.read_text(encoding="utf-8")
        path.write_text("kind: state\nsubject: beds\n" + plain, encoding="utf-8")
        self.load()
        for wrong in ("kind: state\n", "subject: beds\n", "kind: state\nsubject: other\n", "kind: event\nsubject: beds\n"):
            path.write_text(wrong + plain, encoding="utf-8")
            with self.assertRaises(DefinitionError, msg=wrong):
                self.load()

    def test_the_examples_are_copied_into_the_workspace(self) -> None:
        write(self.root, "skills/garden/plan.method/references/soil/clay.md", "Clay holds water.\n")
        request = self.request(self.load())
        self.assertIn("- skills/plan.method/references/soil/clay.md", self.prompt(request))
        executor = HeadlessAgentExecutor(ClaudeCodeCli(), FileArtifactStore(self.root / "store"))
        executor._skill_files(request)
        executor._skill_files(request)  # a second attempt starts from a clean copy
        self.assertEqual("Clay holds water.\n", (self.root / "work/skills/plan.method/references/soil/clay.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
