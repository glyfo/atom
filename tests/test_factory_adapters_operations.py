"""What Atom records about a Run: the executor of each Stage, the configuration it started with and the Evidence about its Artifacts."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from factory_adapters import runtime_snapshot
from factory_adapters.evidence import EvidenceError, EvidenceStore
from factory_adapters.produce import DEFINITION_SETS, ProduceError, Workbench, require_explicit_executors
from factory_core.coordinator import Executors
from factory_core.definitions import DefinitionError, load_definitions

from tests.test_factory_produce import executors
from tests.test_short_video import make_content, lines

SHORT = DEFINITION_SETS["short-video"]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.definitions = self.root / "short-video"
        shutil.copytree(SHORT, self.definitions, ignore=shutil.ignore_patterns("__pycache__"))
        (self.definitions / "environment.json").write_text(json.dumps({"ATOM_SETTING": "one", "SERVICE_API_KEY": "from-file"}), encoding="utf-8")
        snapshots = lines()
        self.inputs = {name: make_content(self.root / "in", snapshots["faceless-intake"], name) for name in ("video-brief", "short-media-profile")}
        self.bench = Workbench(self.root / "productions", "p1", executors)

    def start(self) -> dict:
        return self.bench.produce(str(self.definitions), "short-video", self.inputs, {"source": "faceless"})

    def snapshots_written(self) -> dict[str, dict]:
        return {path.parent.name: json.loads(path.read_text(encoding="utf-8")) for path in (self.bench.directory / "records").glob("*/runtime.json")}


class ExecutorTests(Base):
    def stage_file(self, text: str) -> tuple[Path, str]:
        path = next(path for path in sorted((self.definitions / "factories").glob("*/stages/*.yaml")) if text in path.read_text(encoding="utf-8"))
        return path, path.read_text(encoding="utf-8")

    def test_every_set_that_atom_ships_declares_its_executors(self) -> None:
        for root in DEFINITION_SETS.values():
            factory = next(path for path in (root / "factories").iterdir() if path.is_dir())
            require_explicit_executors({path.stem: load_definitions(root, factory.name, path.stem) for path in (factory / "lines").glob("*.yaml")})

    def test_a_stage_without_an_executor_is_refused(self) -> None:
        path, text = self.stage_file("  executor: logic\n")
        path.write_text(text.replace("  executor: logic\n", ""), encoding="utf-8")
        with self.assertRaisesRegex(ProduceError, "execution.executor"):
            self.start()

    def test_a_deterministic_stage_that_is_not_logic_is_refused(self) -> None:
        path, text = self.stage_file("mode: deterministic\n  executor: logic\n")
        path.write_text(text.replace("mode: deterministic\n  executor: logic\n", "mode: deterministic\n  executor: agent\n"), encoding="utf-8")
        with self.assertRaisesRegex(DefinitionError, "deterministic"):
            self.start()

    def test_the_trace_tells_the_declared_executor_from_the_observed_one(self) -> None:
        self.start()
        trace = (self.bench.directory / "trace.json").read_text(encoding="utf-8")
        for key in ("aif.executor.declared", "aif.executor.observed", "aif.skills", "aif.runtime.digest"):
            self.assertIn(key, trace)


class SnapshotTests(Base):
    def test_a_new_run_keeps_a_snapshot_with_a_stable_digest(self) -> None:
        self.start()
        written = self.snapshots_written()
        self.assertTrue(written)
        for body in written.values():
            self.assertEqual(body["digest"], runtime_snapshot.digest_of(body["configuration"]))
            self.assertEqual("one", body["configuration"]["skill_environment"]["ATOM_SETTING"])

    def test_resuming_keeps_the_snapshot(self) -> None:
        self.start()
        before = self.snapshots_written()
        self.bench.decide(True, "editor")
        after = self.snapshots_written()
        for run, body in before.items():
            self.assertEqual(body, after[run])

    def test_a_changed_setting_refuses_the_decision_and_writes_nothing(self) -> None:
        self.start()
        with mock.patch.dict(os.environ, {"ATOM_SETTING": "two"}):
            with self.assertRaisesRegex(ProduceError, "ATOM_SETTING"):
                self.bench.decide(True, "editor")
        self.assertEqual([], list((self.bench.directory / "gates").rglob("*.json")))
        self.assertEqual("waiting", self.bench.progress()["status"])

    def test_a_changed_skill_program_refuses_to_continue(self) -> None:
        self.start()
        (self.definitions / "extra.py").write_text("changed = True\n", encoding="utf-8")
        with self.assertRaisesRegex(ProduceError, "code_digest"):
            self.bench.decide(True, "editor")

    def test_no_secret_is_written(self) -> None:
        secrets = {"SERVICE_API_KEY": "sk-secret-value", "ATOM_SETTING": "https://user:pass@host.example/path?signature=abc", "OTHER_TOKEN": "tok-value"}
        with mock.patch.dict(os.environ, secrets):
            self.start()
        text = json.dumps(self.snapshots_written())
        for value in ("sk-secret-value", "user:pass", "signature=abc", "tok-value", "from-file"):
            self.assertNotIn(value, text)


class EvidenceTests(Base):
    RECORD = {"id": "e1", "artifact": "a1", "kind": "quality_report", "recorded_at": "2026-12-21T10:00:00Z", "location": "x"}

    def test_valid_evidence_is_kept_and_read_by_run_and_artifact(self) -> None:
        store = EvidenceStore(self.root)
        store.append("r1", self.RECORD)
        store.append("r1", {**self.RECORD, "id": "e2", "artifact": "a2"})
        self.assertEqual(["e1", "e2"], [item["id"] for item in store.for_run("r1")])
        self.assertEqual(["e2"], [item["id"] for item in store.for_artifact("a2")])

    def test_invalid_evidence_is_refused(self) -> None:
        store = EvidenceStore(self.root)
        for change in ({"recorded_at": "yesterday"}, {"recorded_at": "2026-13-41T99:00:00Z"}, {"kind": "opinion"}, {"score": 5}, {"artifact": ""}):
            with self.assertRaises(EvidenceError):
                store.append("r1", {**self.RECORD, **change})
        self.assertEqual([], store.for_run("r1"))

    def test_a_record_is_never_replaced(self) -> None:
        store = EvidenceStore(self.root)
        store.append("r1", self.RECORD)
        with self.assertRaises(EvidenceError):
            store.append("r1", {**self.RECORD, "location": "other"})
        self.assertEqual("x", store.for_run("r1")[0]["location"])

    def test_a_failed_attempt_has_evidence_that_names_the_attempt(self) -> None:
        def failing(snapshot, artifacts, gate):  # type: ignore[no-untyped-def]
            made = executors(snapshot, artifacts, gate)

            class Broken:
                def execute(self, *arguments, **keywords):  # type: ignore[no-untyped-def]
                    raise RuntimeError("the tool broke")

            return Executors(logic=Broken(), agent=made.agent, human=gate)  # type: ignore[arg-type]

        self.bench = Workbench(self.root / "productions", "p1", failing)
        self.assertEqual("failed", self.start()["status"])
        self.bench.progress()
        records = [item for found in self.bench.evidence_of()["runs"].values() for item in found]  # type: ignore[union-attr]
        self.assertEqual(["failure_report"], [item["kind"] for item in records])
        self.assertNotIn("artifact", records[0])
        self.assertTrue((self.bench.directory / records[0]["location"]).is_file())

    def test_the_decision_of_a_person_is_evidence(self) -> None:
        self.start()
        self.bench.decide(False, "editor", "the track is wrong")
        records = [item for found in self.bench.evidence_of()["runs"].values() for item in found]  # type: ignore[union-attr]
        self.assertEqual(["human_feedback"], [item["kind"] for item in records])
        detail = json.loads((self.bench.directory / records[0]["location"]).read_text(encoding="utf-8"))
        self.assertEqual("the track is wrong", detail["reason"])


if __name__ == "__main__":
    unittest.main()
