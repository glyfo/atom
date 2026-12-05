from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from media_motion import MotionDesignError, SCHEMA, SKILLS, apply_skill, evaluate_render


class MotionSkillsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.project_dir = Path(self.temporary.name)
        project = {
            "schema_version": "atom.media-scene/v1",
            "title": "A newsletter story",
            "fps": 30,
            "target_duration_seconds": 12,
            "scenes": [
                {"id": "hook", "kind": "hook", "layout": "hero-image", "duration_seconds": 3, "image": "assets/a.png"},
                {"id": "result", "kind": "content", "layout": "metric-highlight", "duration_seconds": 6},
                {"id": "close", "kind": "cta", "layout": "closing-frame", "duration_seconds": 3},
            ],
        }
        (self.project_dir / "scene.json").write_text(json.dumps(project), encoding="utf-8")
        (self.project_dir / "caption-cues.json").write_text(json.dumps({"cues": [
            {"start_seconds": 0, "end_seconds": 2.5, "text": "The opening fact."},
            {"start_seconds": 2.5, "end_seconds": 8.5, "text": "The measured result."},
            {"start_seconds": 8.5, "end_seconds": 12, "text": "The conclusion."},
        ]}), encoding="utf-8")

    def test_skills_compose_into_one_deterministic_frame_timeline(self) -> None:
        results = [apply_skill(self.project_dir, skill) for skill in SKILLS]
        self.assertEqual(len(results), 9)
        plan = json.loads((self.project_dir / "motion-plan.json").read_text(encoding="utf-8"))
        project = json.loads((self.project_dir / "scene.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["schema"], SCHEMA)
        self.assertEqual(plan["fps"], 30)
        self.assertEqual(plan["duration_frames"], 360)
        self.assertEqual(set(plan["components"]), set(SKILLS))
        self.assertEqual(sum(track["duration_frames"] for track in plan["scene_tracks"]), 360)
        self.assertEqual(project["motion_timeline"]["duration_frames"], 360)
        self.assertEqual(plan["scene_tracks"][0]["synchronization"]["narration_cues"][0]["text"], "The opening fact.")
        self.assertEqual(plan["scene_tracks"][0]["synchronization"]["title_start_frame"], 0)
        self.assertEqual(plan["scene_tracks"][0]["choreography"]["entrance_start_frame"], 8)
        self.assertGreater(plan["scene_tracks"][-1]["choreography"]["entrance_start_frame"], 8)
        self.assertEqual([item["id"] for item in plan["persistent_elements"]], ["atom-progress", "section-marker"])

    def test_motion_config_rejects_unknown_parameters_before_writing(self) -> None:
        config_path = self.project_dir / "bad-config.json"
        config_path.write_text(json.dumps({
            "schema": "atom.motion-skill-config/v1",
            "skill": "motion.camera",
            "config": {"intensity": 0.9},
        }), encoding="utf-8")
        with self.assertRaisesRegex(MotionDesignError, "outside its supported range"):
            apply_skill(self.project_dir, "motion.camera", config_path=config_path)
        self.assertFalse((self.project_dir / "motion-plan.json").exists())

    def test_scene_specific_component_only_updates_selected_scene(self) -> None:
        apply_skill(self.project_dir, "motion.camera", scene_id="result")
        project = json.loads((self.project_dir / "scene.json").read_text(encoding="utf-8"))
        scenes = {scene["id"]: scene for scene in project["scenes"]}
        self.assertIn("default", scenes["result"]["motion"]["camera"])
        self.assertNotIn("default", scenes["hook"]["motion"]["camera"])

    def test_unknown_scene_is_rejected(self) -> None:
        with self.assertRaisesRegex(MotionDesignError, "Unknown scene id"):
            apply_skill(self.project_dir, "motion.typography", scene_id="missing")

    def test_render_evaluation_rejects_an_uncomposed_skill_plan(self) -> None:
        apply_skill(self.project_dir, "motion.scene")
        with self.assertRaisesRegex(MotionDesignError, "apply all design skills"):
            evaluate_render(self.project_dir, self.project_dir / "missing.mp4")


if __name__ == "__main__":
    unittest.main()
