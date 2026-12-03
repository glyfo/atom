import json
import tempfile
import unittest
from pathlib import Path

from media_review import deterministic_review, scene_review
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

    def test_scene_review_writes_contact_sheet_and_human_review_report(self):
        result = scene_review(self.root / "project")
        self.assertTrue(Path(result["contact_sheet"]).is_file())
        self.assertTrue((Path(result["review_dir"]) / "report.md").is_file())
        self.assertEqual(len(result["frames"]), 5)


if __name__ == "__main__":
    unittest.main()
