"""A decision of a person that reads or gives several documents, with an invented Factory."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import load_definitions
from factory_core.gates import FileHumanGate
from factory_adapters.produce import ProduceError, Workbench
from factory_core.records import RecordStore

from tests.test_factory_core_agent_contract import artifact, write
from tests.test_factory_core_scenarios import FakeClock


def invented(root: Path, inputs: tuple[str, ...], outputs: tuple[str, ...]) -> None:
    def listed(names: tuple[str, ...]) -> str:
        return "".join(f"  - {name}\n" for name in names)

    write(root, "factories/garden/factory.yaml", "id: garden\nversion: 0.0.1\nname: Garden\npurpose: Plan a garden.\nlines:\n  - planning\noutputs:\n" + listed(outputs))
    write(root, "factories/garden/lines/planning.yaml", "id: planning\nversion: 0.0.1\nname: Planning\ndescription: Plan.\ninput_artifacts:\n" + listed(inputs) + "output_artifacts:\n" + listed(outputs) + "stages:\n  - plan.confirm\n")
    write(root, "factories/garden/stages/plan.confirm.yaml", "id: plan.confirm\nversion: 0.0.1\nname: Confirm\nobjective: Confirm the plan.\ninput_artifacts:\n" + listed(inputs) + "output_artifacts:\n" + listed(outputs) + "execution:\n  mode: guided\n  executor: human\nacceptance:\n  recorded: The decision is recorded.\n")
    for name in inputs + outputs:
        artifact(root, name, "text")


class GateDocumentTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def start(self, inputs: tuple[str, ...], outputs: tuple[str, ...]) -> tuple[Coordinator, FileHumanGate, str]:
        invented(self.root, inputs, outputs)
        gate = FileHumanGate(self.root / "gates")
        coordinator = Coordinator(load_definitions(self.root, "garden", "planning"), RecordStore(self.root / "records"), FileArtifactStore(self.root / "store"),
                                  Executors(human=gate), FakeClock(), self.root / "work")
        run = coordinator.start({name: self.document(name) for name in inputs})
        coordinator.advance(run)
        return coordinator, gate, run

    def document(self, name: str, text: str = "x") -> Path:
        write(self.root, f"given/{name}.json", '{"text": "%s"}' % text)
        return self.root / f"given/{name}.json"

    def test_an_approval_gives_every_output(self) -> None:
        coordinator, gate, run = self.start(("draft", "notes"), ("model", "plan"))
        gate.record(run, "plan.confirm", coordinator.gate_input(run, "plan.confirm"), True, "owner", outputs={"model": self.document("model"), "plan": self.document("plan")})
        self.assertEqual("done", coordinator.advance(run)["status"])

    def test_several_inputs_are_never_carried_forward_as_the_output(self) -> None:
        coordinator, gate, run = self.start(("draft", "notes"), ("plan",))
        gate.record(run, "plan.confirm", coordinator.gate_input(run, "plan.confirm"), True, "owner")
        self.assertEqual("failed", coordinator.advance(run)["status"])

    def test_a_decision_is_bound_to_every_input(self) -> None:
        coordinator, _gate, run = self.start(("draft", "notes"), ("plan",))
        first, second = coordinator.gate_inputs(run, "plan.confirm")
        self.assertNotIn(coordinator.gate_input(run, "plan.confirm").sha256, (first.sha256, second.sha256))

    def test_one_input_and_one_output_work_as_before(self) -> None:
        coordinator, gate, run = self.start(("draft",), ("plan",))
        subject = coordinator.gate_input(run, "plan.confirm")
        self.assertEqual(coordinator.gate_inputs(run, "plan.confirm")[0], subject)
        gate.record(run, "plan.confirm", subject, True, "owner")
        self.assertEqual("done", coordinator.advance(run)["status"])

    def test_the_approved_document_is_a_copy(self) -> None:
        coordinator, gate, run = self.start(("draft",), ("model", "plan"))
        given = {"model": self.document("model"), "plan": self.document("plan")}
        subject = coordinator.gate_input(run, "plan.confirm")
        gate.record(run, "plan.confirm", subject, True, "owner", outputs=given)
        self.document("plan", "changed afterwards")
        self.assertIn('"x"', gate.decision(run, "plan.confirm", subject).outputs["plan"].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class WorkbenchChecksTests(unittest.TestCase):
    """What is refused before a decision is written, because a decision is never replaced."""

    def test_documents_that_could_not_be_accepted_are_refused(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            invented(root, ("draft",), ("model", "plan"))
            snapshot = load_definitions(root, "garden", "planning")
            write(root, "good.json", '{"text": "x"}')
            write(root, "bad.json", "{}")
            good = {"model": root / "good.json", "plan": root / "good.json"}
            Workbench._check_documents(snapshot, "plan.confirm", True, good)
            for approved, outputs in ((True, {}), (True, {"model": root / "good.json"}), (True, {**good, "plan": root / "bad.json"}), (False, good)):
                with self.assertRaises(ProduceError):
                    Workbench._check_documents(snapshot, "plan.confirm", approved, outputs)
