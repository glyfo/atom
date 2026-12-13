"""The planning of the scenes from a blueprint that was checked against the newsletter."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_adapters.media import editorial
from factory_adapters.media.atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, request, resolved_profile, sample_blueprint, sample_brief, sample_treatment


class ScenePlanningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.profile = resolved_profile(self.root)
        self.work = self.root / "work"
        self.work.mkdir()

    def write(self, name: str, value: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def plan(self, blueprint: dict | None = None, treatment: dict | None = None) -> dict:
        inputs = {
            "content-brief": self.write("brief.json", sample_brief()), "resolved-media-profile": self.profile,
            "video-blueprint": self.write("blueprint.json", blueprint or sample_blueprint()), "approved-treatment": self.write("treatment.json", treatment or sample_treatment()),
        }
        return editorial.scene_planning(request(self.work, inputs), self.work)

    def test_a_sourced_blueprint_becomes_a_scene_plan_and_a_storyboard_that_meet_their_contracts(self) -> None:
        result = self.plan()
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        snapshot = load_definitions(DEFINITIONS, "media", "editorial-development")
        plan, storyboard = self.work / result["outputs"]["scene-plan"], self.work / result["outputs"]["storyboard"]
        self.assertEqual([], contract_problems(snapshot.artifacts["scene-plan"], plan))
        self.assertEqual([], contract_problems(snapshot.artifacts["storyboard"], storyboard))
        scenes = json.loads(plan.read_text())["scenes"]
        self.assertEqual(["hook", "scene-1", "scene-2", "scene-3", "cta"], [scene["scene_id"] for scene in scenes])

    def test_a_scene_whose_evidence_is_not_in_the_newsletter_is_refused(self) -> None:
        blueprint = copy.deepcopy(sample_blueprint())
        blueprint["scenes"][1]["source_quotes"] = ["The pilot report recorded 40% less water use."]
        with self.assertRaises(AtomSkillError) as caught:
            self.plan(blueprint)
        self.assertIn("newsletter", str(caught.exception))

    def test_a_treatment_that_does_not_cover_the_scenes_is_refused(self) -> None:
        treatment = copy.deepcopy(sample_treatment())
        treatment["narrative_progression"] = treatment["narrative_progression"][:-2] + treatment["narrative_progression"][-1:]
        with self.assertRaises(AtomSkillError):
            self.plan(treatment=treatment)


if __name__ == "__main__":
    unittest.main()
