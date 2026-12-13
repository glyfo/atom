"""Run every Line of the Media model, one after the other, with stand-in Skills that make valid content.

This checks that what one Line delivers is what the next Line receives, which the rules of a single Line cannot check.
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import Snapshot, load_definitions
from factory_core.ports import ArtifactRef, CriterionVerdict, GateDecision, SkillRequest, SkillResult
from factory_core.records import RecordStore

from tests.test_factory_core_scenarios import FakeClock
from tests.test_media_model import EXTERNAL, ROOT, lines


def make_content(directory: Path, artifact: str, format_: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if format_ == "directory":
        target = directory / artifact
        target.mkdir(exist_ok=True)
        (target / "item.txt").write_text(artifact, encoding="utf-8")
        return target
    suffix = {"json": ".json", "text/markdown": ".md", "text/plain": ".txt", "video/mp4": ".mp4", "audio/wav": ".wav", "image/png": ".png"}[format_]
    target = directory / f"{artifact}{suffix}"
    target.write_text(json.dumps({"artifact": artifact}) if format_ == "json" else artifact, encoding="utf-8")
    return target


class StandIn:
    """Makes valid content for every output of a Stage and passes every criterion. It stands for all the Skills."""

    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.calls: list[tuple[str, str]] = []

    def execute(self, request: SkillRequest, instructions: str | None = None, allowed_skills: object = None) -> SkillResult:
        stage = self.snapshot.stages[request.stage_id]
        self.calls.append((request.stage_id, request.skill_id))
        outputs = {artifact: make_content(request.workspace, artifact, self.snapshot.artifacts[artifact].format) for artifact in stage.outputs}
        return SkillResult(outputs, [CriterionVerdict(name, True, "stand-in") for name in request.criteria])

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision:
        return GateDecision(True, "editor")


class MediaModelFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshots = lines()

    def test_every_line_runs_in_turn_and_hands_its_result_to_the_next(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            records, store = RecordStore(root / "records"), FileArtifactStore(root / "store")
            pool: dict[str, Path] = {}
            any_snapshot = next(iter(self.snapshots.values()))
            for artifact in sorted(EXTERNAL):
                pool[artifact] = make_content(root / "external", artifact, any_snapshot.artifacts[artifact].format) if artifact in any_snapshot.artifacts else make_content(root / "external", artifact, "json")
            pending = dict(self.snapshots)
            order: list[str] = []
            produced_by: dict[str, str] = {}
            while pending:
                ready = sorted(name for name, snapshot in pending.items() if all(artifact in pool for artifact in snapshot.line.inputs))
                self.assertTrue(ready, f"these Lines wait for something nobody delivers: {sorted(pending)}")
                name = ready[0]
                snapshot = pending.pop(name)
                stand_in = StandIn(snapshot)
                coordinator = Coordinator(snapshot, records, store, Executors(logic=stand_in, agent=stand_in, human=stand_in), FakeClock(), root / "work")  # type: ignore[arg-type]
                run_id = f"run-{name}"
                coordinator.start({artifact: pool[artifact] for artifact in snapshot.line.inputs}, run_id=run_id)
                self.assertEqual(coordinator.advance(run_id)["status"], "done", name)
                self.assertEqual({stage for stage, _skill in stand_in.calls} | {stage for stage, stage_def in snapshot.stages.items() if stage_def.executor == "human"}, set(snapshot.line.stages), name)
                for artifact in snapshot.line.outputs:
                    for stage_id in snapshot.line.stages:
                        for attempt in records.attempts(run_id, stage_id):
                            for instance_id in attempt["outputs"]:
                                ref = store.get(run_id, instance_id)
                                if ref.type == artifact:
                                    pool[artifact] = store.resolve(ref)
                                    produced_by[artifact] = name
                    self.assertIn(artifact, pool, f"{name} did not deliver {artifact}")
                order.append(name)
            self.assertEqual(order[0] in ("newsletter-intake", "profile-resolution"), True)
            self.assertIn("video-package", pool)
            every_artifact = {path.parent.name for path in (ROOT / "artifacts").glob("*/artifact.yaml")}
            stages = [stage for snapshot in self.snapshots.values() for stage in snapshot.stages.values()]
            made = {artifact for stage in stages for artifact in stage.outputs}
            used = {artifact for stage in stages for artifact in stage.inputs}
            delivered = {artifact for snapshot in self.snapshots.values() for artifact in snapshot.line.outputs}
            self.assertEqual(every_artifact - made - EXTERNAL, set(), "an Artifact is defined and nobody produces it")
            self.assertEqual(made - used - delivered, set(), "an Artifact is produced and neither consumed nor delivered")
            self.assertEqual(delivered - set(pool), set())
            self.assertEqual(len(order), 9)

    def test_the_only_agent_is_the_stage_that_designs_the_treatment(self) -> None:
        agents = sorted(stage.id for snapshot in self.snapshots.values() for stage in snapshot.stages.values() if stage.executor == "agent")
        self.assertEqual(agents, ["treatment.design"])

    def test_every_stage_that_is_not_a_person_runs_commands_or_gets_instructions_and_never_both(self) -> None:
        for snapshot in self.snapshots.values():
            for stage in snapshot.stages.values():
                kinds = {snapshot.skills[name].kind for name in stage.skills}
                if stage.executor == "logic":
                    self.assertNotIn("instructional", kinds, stage.id)
                if stage.executor == "agent":
                    self.assertEqual(kinds, {"instructional"}, stage.id)


if __name__ == "__main__":
    unittest.main()
