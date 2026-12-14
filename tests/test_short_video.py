"""The short-video strategy of the Media Factory: two ways in that deliver one base-track, and one production after it."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import Coordinator, Executors
from factory_core.definitions import Snapshot, load_definitions
from factory_core.ports import ArtifactRef, CriterionVerdict, GateDecision, SkillRequest, SkillResult
from factory_core.recipe import all_choices, load_recipe, plan as make_plan
from factory_core.records import RecordStore
from tests.test_factory_core_scenarios import FakeClock

ROOT = Path(__file__).resolve().parents[1] / "definitions" / "short-video"
FACTORY = ROOT / "factories" / "short-video"
EXTERNAL = {"video-brief", "source-recording"}


def lines() -> dict[str, Snapshot]:
    return {path.stem: load_definitions(ROOT, "short-video", path.stem) for path in sorted((FACTORY / "lines").glob("*.yaml"))}


def make_content(directory: Path, snapshot: Snapshot, artifact: str) -> Path:
    """Valid content for an Artifact: its required fields or files, and the suffix of its format."""
    definition = snapshot.artifacts[artifact]
    directory.mkdir(parents=True, exist_ok=True)
    if definition.format == "directory":
        target = directory / artifact
        target.mkdir(exist_ok=True)
        for name in definition.required_fields:
            (target / name).write_text("{}", encoding="utf-8")
        return target
    suffix = {"json": ".json", "video/mp4": ".mp4"}[definition.format]
    target = directory / f"{artifact}{suffix}"
    target.write_text(json.dumps({field: "x" for field in definition.required_fields}) if definition.format == "json" else artifact, encoding="utf-8")
    return target


class StandIn:
    def __init__(self, snapshot: Snapshot) -> None:
        self.snapshot, self.calls = snapshot, []

    def execute(self, request: SkillRequest, instructions: str | None = None, allowed_skills: object = None) -> SkillResult:
        self.calls.append((request.stage_id, request.skill_id))
        stage = self.snapshot.stages[request.stage_id]
        outputs = {artifact: make_content(request.workspace, self.snapshot, artifact) for artifact in stage.outputs}
        return SkillResult(outputs, [CriterionVerdict(name, True, "stand-in") for name in request.criteria])

    def decision(self, run_id: str, gate_id: str, artifact: ArtifactRef) -> GateDecision:
        self.calls.append((gate_id, "decision"))
        return GateDecision(True, "editor")


class ShortVideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshots = lines()
        cls.recipe = load_recipe(FACTORY / "recipes" / "short-video.yaml")

    def test_the_strategy_has_three_lines_and_no_stage_in_two_of_them(self) -> None:
        self.assertEqual(sorted(self.snapshots), ["faceless-intake", "short-video-production", "talking-head-intake"])
        listed = [stage for snapshot in self.snapshots.values() for stage in snapshot.line.stages]
        self.assertEqual(len(listed), len(set(listed)))

    def test_only_the_two_ways_in_make_the_base_track_and_the_recipe_offers_them_as_alternatives(self) -> None:
        makers = sorted(name for name, snapshot in self.snapshots.items() if "base-track" in snapshot.line.outputs)
        self.assertEqual(makers, ["faceless-intake", "talking-head-intake"])
        offered = sorted(line for option in self.recipe.slots["source"].values() for line in option)
        self.assertEqual(offered, makers)
        for name in makers:
            self.assertEqual(sum("base-track" in stage.outputs for stage in self.snapshots[name].stages.values()), 1)

    def test_a_person_decides_on_one_thing_and_the_decision_carries_it(self) -> None:
        stages = self.snapshots["short-video-production"].stages
        for gate, inputs, outputs in (("track.review", "base-track", "approved-base-track"), ("storyboard.review", "storyboard-preview", "approved-short-storyboard"), ("video.approve", "short-video", "approved-short-video")):
            review = stages[gate]
            self.assertEqual((review.executor, review.inputs, review.outputs, review.skills), ("human", (inputs,), (outputs,), ()))

    def test_nothing_is_built_on_a_track_or_a_storyboard_that_nobody_approved(self) -> None:
        for stage in self.snapshots["short-video-production"].stages.values():
            if stage.executor != "human":
                self.assertNotIn("base-track", stage.inputs, stage.id)
                self.assertNotIn("storyboard-preview", stage.inputs, stage.id)
        self.assertEqual(("approved-short-video",), self.snapshots["short-video-production"].line.outputs)

    def test_the_brand_profile_reaches_the_script_and_the_storyboard(self) -> None:
        self.assertIn("short-media-profile", self.snapshots["faceless-intake"].stages["script.write"].inputs)
        self.assertIn("short-media-profile", self.snapshots["short-video-production"].stages["storyboard.design"].inputs)

    def test_both_producers_of_the_base_track_make_the_audio_its_contract_requires(self) -> None:
        self.assertEqual(("manifest.json", "audio.wav", "picture.mp4"), self.snapshots["faceless-intake"].artifacts["base-track"].required_fields)

    def test_stages_that_run_commands_have_commands_and_agents_only_have_instructions(self) -> None:
        for snapshot in self.snapshots.values():
            for stage in snapshot.stages.values():
                kinds = {snapshot.skills[name].kind for name in stage.skills}
                if stage.executor == "logic":
                    self.assertTrue(kinds and "instructional" not in kinds, stage.id)
                if stage.executor == "agent":
                    self.assertEqual(kinds, {"instructional"}, stage.id)

    def test_both_options_run_to_a_short_video_and_each_runs_only_its_own_stages(self) -> None:
        for choices in all_choices(self.recipe):
            with self.subTest(**choices), TemporaryDirectory() as temporary:
                root = Path(temporary)
                plan = make_plan(self.recipe, self.snapshots, choices)
                self.assertEqual(len(plan.lines), 2)
                records, store = RecordStore(root / "records"), FileArtifactStore(root / "store")
                pool = {artifact: make_content(root / "external", next(snapshot for snapshot in self.snapshots.values() if artifact in snapshot.artifacts), artifact) for artifact in plan.externals}
                ran: list[str] = []
                for name in plan.lines:
                    snapshot = self.snapshots[name]
                    stand_in = StandIn(snapshot)
                    coordinator = Coordinator(snapshot, records, store, Executors(logic=stand_in, agent=stand_in, human=stand_in), FakeClock(), root / "work")  # type: ignore[arg-type]
                    coordinator.start({artifact: pool[artifact] for artifact in snapshot.line.inputs}, run_id=f"run-{name}")
                    self.assertEqual("done", coordinator.advance(f"run-{name}")["status"], name)
                    ran += [stage for stage, _skill in stand_in.calls]
                    for stage_id in snapshot.line.stages:
                        for attempt in records.attempts(f"run-{name}", stage_id):
                            for instance_id in attempt["outputs"]:
                                ref = store.get(f"run-{name}", instance_id)
                                pool[ref.type] = Path(store.resolve(ref))
                self.assertEqual(sorted(plan.externals), sorted({"video-brief", "short-media-profile"} if choices["source"] == "faceless" else {"source-recording", "short-media-profile"}))
                self.assertIn("approved-short-video", pool)
                self.assertTrue({"track.review", "storyboard.review", "video.approve"} <= set(ran))
                self.assertEqual("recording.cut" in ran, choices["source"] == "talking-head")
                self.assertEqual("script.write" in ran, choices["source"] == "faceless")
                self.assertEqual(ran[-1], "video.approve")


if __name__ == "__main__":
    unittest.main()
