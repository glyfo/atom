import json
import tempfile
import unittest
from pathlib import Path

from newsletter_factory_reviews import consume_review_submission


class NewsletterFactoryReviewTest(unittest.TestCase):
    def _project(self, root: Path) -> tuple[Path, str]:
        project = root / "project"
        (project / "scene-previews").mkdir(parents=True)
        (project / "sequence-preview").mkdir(parents=True)
        (project / "scene-plan.json").write_text(json.dumps({"scenes": [{"scene_id": "scene-1"}, {"scene_id": "scene-2"}]}))
        digest = "a" * 64
        for name in ("scene-previews", "sequence-preview"):
            (project / name / "manifest.json").write_text(json.dumps({"render": {"sha256": digest}}))
        return project, digest

    def _evidence(self, root: Path, review: dict) -> Path:
        path = root / "evidence.json"
        path.write_text(json.dumps({"review": review, "submitted_at": "2026-12-06T00:00:00Z", "trace_id": "test-trace"}))
        return path

    def test_passed_scene_review_must_cover_each_scene_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, digest = self._project(root)
            review = {
                "reviewer": "Codex", "decision": "passed", "preview_sha256": digest,
                "scenes": [
                    {"scene_id": scene_id, "decision": "passed", "findings": [], "requested_changes": []}
                    for scene_id in ("scene-1", "scene-2")
                ],
            }
            report_path = root / "report.json"
            result = consume_review_submission(project, self._evidence(root, review), report_path, kind="scene")
            report = json.loads(report_path.read_text())
            self.assertEqual("passed", result["decision"])
            self.assertEqual(digest, report["preview_sha256"])
            self.assertEqual(2, len(report["scenes"]))

    def test_scene_revision_requires_structured_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, digest = self._project(root)
            review = {
                "reviewer": "Codex", "decision": "revise", "preview_sha256": digest,
                "scenes": [
                    {"scene_id": "scene-1", "decision": "revise", "findings": ["title too long"], "requested_changes": ["Shorten title"], "patch": {}},
                    {"scene_id": "scene-2", "decision": "passed", "findings": [], "requested_changes": []},
                ],
            }
            with self.assertRaisesRegex(ValueError, "nonempty structured patch"):
                consume_review_submission(project, self._evidence(root, review), root / "report.json", kind="scene")

    def test_sequence_revision_requires_patch_for_each_affected_scene(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, digest = self._project(root)
            review = {
                "reviewer": "Codex", "decision": "revise", "preview_sha256": digest,
                "findings": ["scene transition is abrupt"], "scene_ids": ["scene-1"], "scene_patches": [],
            }
            with self.assertRaisesRegex(ValueError, "requires scene_patches"):
                consume_review_submission(project, self._evidence(root, review), root / "report.json", kind="sequence")


if __name__ == "__main__":
    unittest.main()
