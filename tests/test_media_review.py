import importlib.util
import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

from media_quality import premium_quality_report
from media_review import _capture_premium_frames, deterministic_review, scene_review
from media_scene import compose
from newsletter_storyboard import validate_storyboard


class MediaReviewTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = "A clear claim. A second clear claim. A third clear claim."
        self.storyboard = validate_storyboard({
            "title": "A short story", "hook": "A clear hook", "narration": "Three supported claims make a short story.", "closing_cta": "Review the evidence",
            "scenes": [
                {"narration": "First claim.", "source_quotes": ["A clear claim."], "visual_mode": "typography"},
                {"narration": "Second claim.", "source_quotes": ["A second clear claim."], "visual_mode": "typography"},
                {"narration": "Third claim.", "source_quotes": ["A third clear claim."], "visual_mode": "typography"},
            ],
        }, self.source, 30)
        compose(self.storyboard, "hook-story-cta", self.root / "project", source_text=self.source, style_id="data-newsroom")

    def tearDown(self):
        self.temporary.cleanup()

    def test_reports_source_style_and_asset_checks_separately(self):
        result = deterministic_review(self.root / "project")
        self.assertEqual(result["result"], "passed")
        self.assertTrue(all(check["passed"] for check in result["checks"]))
        self.assertEqual(result["style"]["id"], "data-newsroom")
        self.assertIn("does not prove semantic support", result["checks"][0]["meaning"])

    def test_reports_unsupported_number_and_changed_style_profile(self):
        project = self.root / "project"
        storyboard_path = project / "storyboard.json"
        storyboard = json.loads(storyboard_path.read_text())
        storyboard["scenes"][0]["narration"] = "In 2099, the claim changed."
        storyboard_path.write_text(json.dumps(storyboard))
        scene_path = project / "scene.json"
        scene = json.loads(scene_path.read_text())
        scene["style_profile"]["sha256"] = "tampered"
        scene_path.write_text(json.dumps(scene))
        result = deterministic_review(project)
        self.assertEqual(result["result"], "needs_review")
        self.assertFalse(next(item for item in result["checks"] if item["id"] == "numeric_tokens_source_presence")["passed"])
        self.assertFalse(next(item for item in result["checks"] if item["id"] == "style_profile_and_fonts")["passed"])

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright is not installed")
    def test_scene_review_writes_contact_sheet_and_human_review_report(self):
        result = scene_review(self.root / "project")
        self.assertTrue(Path(result["contact_sheet"]).is_file())
        self.assertTrue((Path(result["review_dir"]) / "report.md").is_file())
        self.assertEqual(len(result["frames"]), 5)

    def _write_premium_project(self, *, flat: bool = False) -> Path:
        project = self.root / ("flat-premium" if flat else "premium")
        project.mkdir()
        scene_ids = ["hook", "scene-1", "scene-2", "scene-3", "scene-4", "cta"]
        layouts = ["hero-image", "split-editorial", "process-flow", "evidence-card", "split-editorial", "closing-frame"]
        transition_modes = ["push", "wipe", "cut", "push", "wipe", "cut"]
        content = []
        scenes = []
        for index, scene_id in enumerate(scene_ids):
            image = "data:image/png;base64,AA==" if scene_id in {"scene-1", "scene-2", "scene-3"} and not flat else None
            effects = [{"type": "scene-transition", "mode": "cut" if flat else transition_modes[index]}]
            if image:
                effects += [{"type": "image-motion", "mode": "slow-push"}, {"type": "image-treatment", "style": "cinematic"}]
            if scene_id == "scene-3" and not flat:
                effects.append({"type": "quote-card"})
            scenes.append({"id": scene_id, "duration_seconds": 5, "layout": layouts[index] if not flat else "evidence-card", "image": image, "effects": effects})
            if scene_id.startswith("scene-"):
                content.append({"id": scene_id, "visual_mode": "generated_image" if image else "diagram", "asset_required": bool(image), "layout": layouts[index] if not flat else "evidence-card"})
        (project / "scene.json").write_text(json.dumps({"style_profile": {"style_id": "cinematic-premium-v2"}, "scenes": scenes}))
        (project / "storyboard.json").write_text(json.dumps({"scenes": content}))
        approved = [{"scene_id": scene_id, "sha256": scene_id} for scene_id in ("scene-1", "scene-2", "scene-3")]
        (project / "asset-plan.json").write_text(json.dumps({"review_status": "approved_by_operator", "approved_assets": approved}))
        return project

    def test_premium_policy_accepts_assets_layouts_and_motion(self):
        result = premium_quality_report(self._write_premium_project())
        self.assertEqual(result["result"], "passed")
        self.assertTrue(all(check["passed"] for check in result["checks"]))

    def test_premium_policy_rejects_the_old_flat_project(self):
        result = premium_quality_report(self._write_premium_project(flat=True))
        failed = {check["id"] for check in result["checks"] if not check["passed"]}
        self.assertTrue({"approved_image_assets", "layout_variety", "motion_and_transition_variety"}.issubset(failed))

    def test_premium_scene_frames_use_the_remotion_bridge(self):
        project = self.root / "premium-frames"
        project.mkdir()
        (project / "scene.json").write_text(json.dumps({"fps": 30}))
        calls = []

        def render_premium_still(bundle, frame, output):
            calls.append((bundle, frame))
            output.write_bytes(b"remotion-frame")

        fake_bridge = types.SimpleNamespace(render_premium_still=render_premium_still)
        scenes = [
            {"id": "hook", "duration_seconds": 4},
            {"id": "scene-1", "duration_seconds": 5},
        ]
        with mock.patch.dict(sys.modules, {"media_remotion": fake_bridge}):
            frames = _capture_premium_frames(project, scenes, project)
        self.assertEqual([frame for _, frame in calls], [60, 195])
        self.assertEqual([item["scene_id"] for item in frames], ["hook", "scene-1"])


if __name__ == "__main__":
    unittest.main()
