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
from factory_core.recipe import all_choices, load_recipe, plan as make_plan
from tests.test_media_model import EXTERNAL, FACTORY, ROOT, lines


def make_content(directory: Path, artifact: str, format_: str, required: tuple[str, ...] = ()) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if format_ == "directory":
        target = directory / artifact
        target.mkdir(exist_ok=True)
        (target / "item.txt").write_text(artifact, encoding="utf-8")
        for name in required:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_text("{}", encoding="utf-8")
        return target
    suffix = {"json": ".json", "text/markdown": ".md", "text/plain": ".txt", "video/mp4": ".mp4", "audio/wav": ".wav", "image/png": ".png"}[format_]
    target = directory / f"{artifact}{suffix}"
    target.write_text(json.dumps({"artifact": artifact, **{field: "x" for field in required}}) if format_ == "json" else artifact, encoding="utf-8")
    return target


class StandIn:
    """Makes valid content for every output of a Stage and passes every criterion. It stands for all the Skills."""

    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot = snapshot
        self.calls: list[tuple[str, str]] = []

    def execute(self, request: SkillRequest, instructions: str | None = None, allowed_skills: object = None) -> SkillResult:
        stage = self.snapshot.stages[request.stage_id]
        self.calls.append((request.stage_id, request.skill_id))
        outputs = {artifact: make_content(request.workspace, artifact, self.snapshot.artifacts[artifact].format, self.snapshot.artifacts[artifact].required_fields) for artifact in stage.outputs}
        return SkillResult(outputs, [CriterionVerdict(name, True, "stand-in") for name in request.criteria])

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision:
        return GateDecision(True, "editor")


class MediaModelFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshots = lines()

    def run_plan(self, chosen_lines: tuple[str, ...], externals: tuple[str, ...]) -> tuple[dict[str, Path], list[str]]:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            records, store = RecordStore(root / "records"), FileArtifactStore(root / "store")
            formats = {artifact: definition.format for snapshot in self.snapshots.values() for artifact, definition in snapshot.artifacts.items()}
            required = {artifact: definition.required_fields for snapshot in self.snapshots.values() for artifact, definition in snapshot.artifacts.items()}
            pool = {artifact: make_content(root / "external", artifact, formats[artifact], required[artifact]) for artifact in externals}
            order = []
            for name in chosen_lines:
                snapshot = self.snapshots[name]
                stand_in = StandIn(snapshot)
                coordinator = Coordinator(snapshot, records, store, Executors(logic=stand_in, agent=stand_in, human=stand_in), FakeClock(), root / "work")  # type: ignore[arg-type]
                run_id = f"run-{name}"
                coordinator.start({artifact: pool[artifact] for artifact in snapshot.line.inputs}, run_id=run_id)
                self.assertEqual(coordinator.advance(run_id)["status"], "done", name)
                for stage_id in snapshot.line.stages:
                    for attempt in records.attempts(run_id, stage_id):
                        for instance_id in attempt["outputs"]:
                            ref = store.get(run_id, instance_id)
                            if ref.type in snapshot.line.outputs:
                                pool[ref.type] = Path(store.resolve(ref))
                for artifact in snapshot.line.outputs:
                    self.assertIn(artifact, pool, f"{name} did not deliver {artifact}")
                order.append(name)
            return pool, order

    def test_every_combination_of_the_recipe_runs_its_lines_in_turn_and_hands_each_result_to_the_next(self) -> None:
        recipe = load_recipe(FACTORY / "recipes" / "newsletter-video.yaml")
        combinations = list(all_choices(recipe))
        self.assertEqual(len(combinations), 12)
        for choices in combinations:
            with self.subTest(**choices):
                plan = make_plan(recipe, self.snapshots, choices)
                pool, order = self.run_plan(plan.lines, plan.externals)
                self.assertEqual(order, list(plan.lines))
                self.assertIn("video-package", pool)
                self.assertEqual(("narration-intake" in order) , choices["voice"] == "own")
                self.assertEqual(("soundtrack-music" in order), choices["soundtrack"] == "music")
                self.assertEqual(("content-adaptation" in order), choices["content"] == "adapt")
                self.assertEqual(("content-deliverables" in pool), choices["content"] == "adapt")

    def test_every_artifact_of_the_model_is_made_by_some_option_and_used_or_delivered(self) -> None:
        stages = [stage for snapshot in self.snapshots.values() for stage in snapshot.stages.values()]
        every_artifact = {path.parent.name for path in (ROOT / "artifacts").glob("*/artifact.yaml")}
        made = {artifact for stage in stages for artifact in stage.outputs}
        used = {artifact for stage in stages for artifact in stage.inputs}
        delivered = {artifact for snapshot in self.snapshots.values() for artifact in snapshot.line.outputs}
        self.assertEqual(every_artifact - made - EXTERNAL, set(), "an Artifact is defined and nobody produces it")
        self.assertEqual(made - used - delivered, set(), "an Artifact is produced and neither consumed nor delivered")

    def test_a_skill_of_a_stage_receives_what_the_skills_before_it_in_the_stage_produced(self) -> None:
        snapshot = self.snapshots["scene-assembly"]
        self.assertEqual(snapshot.stages["scenes.build"].skills, ("scene.composition", "scene.previewing"))
        seen: list[tuple[str, list[str]]] = []

        class Recorder(StandIn):
            def execute(self, request: SkillRequest, instructions: str | None = None, allowed_skills: object = None) -> SkillResult:
                seen.append((request.skill_id, sorted(request.produced)))
                return super().execute(request, instructions, allowed_skills)

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            records, store = RecordStore(root / "records"), FileArtifactStore(root / "store")
            recorder = Recorder(snapshot)
            coordinator = Coordinator(snapshot, records, store, Executors(logic=recorder, agent=recorder, human=recorder), FakeClock(), root / "work")  # type: ignore[arg-type]
            inputs = {artifact: make_content(root / "in", artifact, snapshot.artifacts[artifact].format, snapshot.artifacts[artifact].required_fields) for artifact in snapshot.line.inputs}
            coordinator.start(inputs, run_id="run-1")
            coordinator.advance("run-1")
        self.assertEqual(seen[0], ("scene.composition", []))
        self.assertEqual(seen[1], ("scene.previewing", ["scene-components", "scene-previews"]))

    def test_the_agents_are_the_stages_that_write_or_choose(self) -> None:
        agents = sorted(stage.id for snapshot in self.snapshots.values() for stage in snapshot.stages.values() if stage.executor == "agent")
        self.assertEqual(agents, ["cards.critique", "cards.design", "content.adapt", "finishing.plan", "source.extract", "story.design", "treatment.design"])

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
