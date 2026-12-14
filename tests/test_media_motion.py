"""The timeline of a video, the motion of its scenes and the check of the whole, on a project made by the real Skills."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, Pipeline, request, tone
from tests.skills import skill
from atom_media.motion import MOTION_SKILLS


class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.pipeline = Pipeline(Path(cls._directory.name)).up_to_components()
        files = cls.pipeline.files
        files["voice-audio"] = tone(cls.pipeline.root / "voice.wav", 30)
        cls.pipeline.run(skill("timeline.composition").handle, "timeline", {name: files[name] for name in ("approved-scene-components", "approved-asset-set", "voice-audio", "video-blueprint", "resolved-media-profile")})

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def test_the_timeline_draft_follows_the_plan(self) -> None:
        folder = self.pipeline.files["timeline-draft"]
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "video-composition").artifacts["timeline-draft"], folder))

    def test_each_technique_builds_on_the_work_of_the_one_before_and_the_evaluation_judges_the_result(self) -> None:
        work = self.pipeline.work("motion")
        produced: dict[str, Path] = {}
        for name in MOTION_SKILLS:
            inputs = {"timeline-draft": self.pipeline.files["timeline-draft"]}
            result = skill(name).handle(request(work, inputs, produced, outputs=("motion-plan", "timeline", "sequence-preview")), work)
            produced["timeline"] = work / result["outputs"]["timeline"]
        final = skill("composition.evaluation").handle(request(work, {}, produced, outputs=("motion-plan", "timeline", "sequence-preview")), work)
        self.assertEqual({"quality-policy-passes", "motion-plan-valid", "motion-synchronized", "preview-plays"}, set(final["verdicts"]))
        self.assertTrue(all(item["passed"] for item in final["verdicts"].values()), final)
        snapshot = load_definitions(DEFINITIONS, "newsletter-video", "video-composition")
        self.assertEqual([], contract_problems(snapshot.artifacts["motion-plan"], work / final["outputs"]["motion-plan"]))
        self.assertEqual([], contract_problems(snapshot.artifacts["timeline"], work / final["outputs"]["timeline"]))

    def test_a_technique_without_the_motion_scene_before_it_has_nothing_to_work_on(self) -> None:
        work = self.pipeline.work("alone")
        with self.assertRaises(AtomSkillError):
            skill("motion.camera").handle(request(work, {"timeline-draft": self.pipeline.files["timeline-draft"]}), work)


if __name__ == "__main__":
    unittest.main()
