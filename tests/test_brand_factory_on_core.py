"""The Brand Factory, written in the Core format, runs on the runtime core with its real Skill."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import load_definitions
from factory_core.executors.command import CommandSkillExecutor, commands_from_definitions
from factory_core.records import RecordStore
from factory_core.trace import build_trace, minimum_problems

from tests.test_factory_core_scenarios import FakeClock

ROOT = Path(__file__).resolve().parents[1]


def write_source(directory: Path, brief: dict | None = None, font_license: bool = True) -> Path:
    directory.mkdir(parents=True)
    (directory / "logo.svg").write_text('<svg><rect fill="#10131E"/><path stroke="#F7F0E4"/><circle fill="#FF7757"/></svg>', encoding="utf-8")
    (directory / "Sans.ttf").write_bytes(b"not a real font")
    if font_license:
        (directory / "Sans.ttf.license").write_text("SIL Open Font License", encoding="utf-8")
    body = brief if brief is not None else {
        "brand": {"id": "sample", "name": "Sample"}, "typography": {"sans": {"file": "Sans.ttf"}}, "voice": {"tone": "clear and calm"},
    }
    (directory / "brand-brief.json").write_text(json.dumps(body), encoding="utf-8")
    return directory


class BrandOnCoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.snapshot = load_definitions(ROOT / "definitions" / "brand", "brand", "identity-to-profile")
        self.records = RecordStore(self.root / "records")
        self.artifacts = FileArtifactStore(self.root / "store")
        logic = CommandSkillExecutor(commands_from_definitions(self.snapshot), self.artifacts, timeout_seconds=120, environment={"PYTHONPATH": str(ROOT)})
        self.coordinator = Coordinator(self.snapshot, self.records, self.artifacts, Executors(logic=logic), FakeClock(), self.root / "work")

    def run_line(self, source: Path) -> str:
        run_id = self.coordinator.start({"brand-source": source}, run_id="run-1")
        return self.coordinator.advance(run_id)["status"]

    def test_the_definitions_are_in_the_core_format_and_name_the_skill_by_what_it_does(self) -> None:
        self.assertEqual(list(self.snapshot.stages), ["brand.profile.extract"])
        self.assertEqual(list(self.snapshot.skills), ["identity.profile.derive"])
        self.assertEqual(self.snapshot.stages["brand.profile.extract"].executor, "logic")
        self.assertEqual(list(commands_from_definitions(self.snapshot)), ["identity.profile.derive"])

    def test_a_brand_source_becomes_a_candidate_profile_that_is_not_approved(self) -> None:
        self.assertEqual(self.run_line(write_source(self.root / "source")), "done")
        attempt = self.records.attempts("run-1", "brand.profile.extract")[0]
        self.assertEqual(attempt["outcome"], "accepted")
        self.assertEqual({item["id"]: item["passed"] for item in attempt["criteria"]}, {
            "palette-and-type-roles-valid": True, "assets-hashed": True, "font-licenses-recorded": True, "profile-remains-unapproved": True})
        self.assertTrue(all(item["source"] == "deterministic" for item in attempt["criteria"]))
        profile = json.loads(self.artifacts.resolve(self.artifacts.get("run-1", attempt["outputs"][0])).read_text(encoding="utf-8"))
        self.assertEqual(profile["approval"], {"status": "candidate"})
        self.assertEqual(profile["palette"], {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"})
        self.assertIn("assets/Sans.ttf", {asset["path"] for asset in profile["assets"]})

    def test_the_source_is_stored_as_a_directory_artifact_with_a_tree_digest(self) -> None:
        source = write_source(self.root / "source")
        self.run_line(source)
        ref = self.artifacts.get("run-1", self.records.latest_run("run-1")["inputs"][0])
        self.assertTrue(self.artifacts.resolve(ref).is_dir())
        self.assertTrue(self.artifacts.verify(ref))
        stored = self.artifacts.resolve(ref) / "logo.svg"
        os.chmod(stored, 0o644)
        stored.write_text("changed", encoding="utf-8")
        self.assertFalse(self.artifacts.verify(ref))

    def test_a_source_without_its_brief_does_not_meet_its_contract_and_no_run_starts(self) -> None:
        source = write_source(self.root / "source")
        (source / "brand-brief.json").unlink()
        with self.assertRaises(Exception) as raised:
            self.coordinator.start({"brand-source": source}, run_id="run-1")
        self.assertIn("brand-brief.json", str(raised.exception))

    def test_a_font_without_a_license_fails_the_stage_with_the_reason_of_the_skill(self) -> None:
        self.assertEqual(self.run_line(write_source(self.root / "source", font_license=False)), "failed")
        attempt = self.records.attempts("run-1", "brand.profile.extract")[0]
        self.assertEqual(attempt["outcome"], "failed")
        self.assertIn("Font license is missing", attempt["executors"][0]["reason"])

    def test_a_brief_that_lacks_what_the_profile_needs_fails_with_the_reason(self) -> None:
        self.assertEqual(self.run_line(write_source(self.root / "source", {"brand": {"id": "x", "name": "X"}})), "failed")
        self.assertIn("typography and voice.tone", self.records.attempts("run-1", "brand.profile.extract")[0]["executors"][0]["reason"])

    def test_the_trace_of_the_brand_run_meets_the_minimum(self) -> None:
        self.run_line(write_source(self.root / "source"))
        trace = build_trace(self.records, self.artifacts, "run-1", list(self.snapshot.line.stages))
        self.assertEqual(minimum_problems(trace), [])
        resource = {item["key"]: item["value"]["stringValue"] for item in trace["resourceSpans"][0]["resource"]["attributes"]}
        self.assertEqual((resource["aif.factory.id"], resource["aif.line.id"], resource["aif.line.version"]), ("brand", "identity-to-profile", "2.0.0"))


if __name__ == "__main__":
    unittest.main()
