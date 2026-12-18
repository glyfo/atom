import importlib.util
import json
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

from atom_media.quality import premium_quality_report
from atom_media.review import _capture_premium_frames, _write_premium_contact_sheet, deterministic_review, scene_review
from atom_media.scene import compose
from atom_media.storyboard import validate_storyboard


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

    def test_final_video_transition_samples_stay_inside_video_duration(self):
        project = self.root / "project"
        scene_data = json.loads((project / "scene.json").read_text())
        duration = sum(float(scene["duration_seconds"]) for scene in scene_data["scenes"])
        video = self.root / "final.mp4"
        video.write_bytes(b"video")
        samples = []

        def extract(_video, seconds, target):
            samples.append(seconds)
            target.write_bytes(b"frame")

        with mock.patch("atom_media.review._extract_video_frame", side_effect=extract):
            result = scene_review(project, output_dir=self.root / "video-review", video_path=video)

        self.assertTrue(samples)
        self.assertTrue(all(0 <= seconds < duration for seconds in samples))
        self.assertTrue(Path(result["contact_sheet"]).is_file())

    @unittest.skipUnless(importlib.util.find_spec("playwright"), "Playwright is not installed")
    def test_scene_review_writes_contact_sheet_and_human_review_report(self):
        result = scene_review(self.root / "project")
        self.assertTrue(Path(result["contact_sheet"]).is_file())
        self.assertTrue((Path(result["review_dir"]) / "report.md").is_file())
        self.assertEqual(len(result["frames"]), 5)

    def _write_premium_project(self, *, flat: bool = False, one_picture: bool = False) -> Path:
        project = self.root / ("flat-premium" if flat else "one-picture" if one_picture else "premium")
        project.mkdir()
        scene_ids = ["hook", "scene-1", "scene-2", "scene-3", "scene-4", "cta"]
        layouts = ["hero-image", "split-editorial", "process-flow", "evidence-card", "split-editorial", "closing-frame"]
        transition_modes = ["push", "wipe", "cut", "push", "wipe", "cut"]
        content = []
        scenes = []
        for index, scene_id in enumerate(scene_ids):
            image = f"data:image/png;base64,AA{0 if one_picture else index}==" if scene_id in {"scene-1", "scene-2", "scene-3"} and not flat else None
            effects = [{"type": "scene-transition", "mode": "cut" if flat else transition_modes[index]}]
            if image:
                effects += [{"type": "image-motion", "mode": "slow-push"}, {"type": "image-treatment", "style": "cinematic"}]
            if scene_id == "scene-3" and not flat:
                effects.append({"type": "quote-card"})
            scene = {"id": scene_id, "duration_seconds": 5, "layout": layouts[index] if not flat else "evidence-card", "image": image, "effects": effects}
            if scene_id == "scene-2":
                scene["diagram_steps"] = ["Collect field data", "Verify water use", "Report measured change"]
            scenes.append(scene)
            if scene_id.startswith("scene-"):
                visual_mode = "diagram" if scene_id == "scene-2" else "generated_image" if image else "typography"
                content.append({"id": scene_id, "visual_mode": visual_mode, "asset_required": bool(image), "layout": layouts[index] if not flat else "evidence-card"})
        (project / "scene.json").write_text(json.dumps({"style_profile": {"style_id": "cinematic-premium-v2"}, "scenes": scenes}))
        (project / "storyboard.json").write_text(json.dumps({"scenes": content}))
        approved = [{"scene_id": scene_id, "sha256": scene_id} for scene_id in ("scene-1", "scene-2", "scene-3")]
        (project / "asset-plan.json").write_text(json.dumps({"review_status": "approved_by_operator", "approved_assets": approved}))
        return project

    def test_premium_policy_accepts_assets_layouts_and_motion(self):
        result = premium_quality_report(self._write_premium_project())
        self.assertEqual(result["result"], "passed")
        self.assertTrue(all(check["passed"] for check in result["checks"]))

    def test_premium_policy_rejects_one_picture_used_for_several_scenes(self):
        result = premium_quality_report(self._write_premium_project(one_picture=True))
        self.assertEqual(result["result"], "failed")
        failed = [check["id"] for check in result["checks"] if not check["passed"]]
        self.assertEqual(["unique_scene_images"], failed)

    def test_premium_policy_rejects_the_old_flat_project(self):
        result = premium_quality_report(self._write_premium_project(flat=True))
        failed = {check["id"] for check in result["checks"] if not check["passed"]}
        self.assertTrue({"approved_image_assets", "layout_variety", "motion_and_transition_variety"}.issubset(failed))

    def test_scene_preview_defers_checks_owned_by_motion_stage(self):
        project = self._write_premium_project()
        scene_data = json.loads((project / "scene.json").read_text())
        for scene in scene_data["scenes"]:
            scene["effects"] = []
        (project / "scene.json").write_text(json.dumps(scene_data))
        report = premium_quality_report(project, scope="scene-preview")
        motion = next(check for check in report["checks"] if check["id"] == "motion_and_transition_variety")
        self.assertTrue(motion["passed"])
        self.assertTrue(motion["deferred"])

    def test_premium_policy_counts_approved_images_not_marked_required(self):
        project = self.root / "standard-approved-image"
        project.mkdir()
        style = {
            "style_id": "test-standard",
            "quality_profile": {"id": "premium"},
            "quality_policy": {
                "minimum_approved_image_scenes": 1,
                "minimum_distinct_layouts": 2,
                "maximum_layout_repetitions": 4,
                "maximum_typography_scenes": 5,
                "maximum_quote_cards": 3,
                "required_hook_layout": "",
                "required_closing_layout": "",
            },
        }
        effects = [
            {"type": "scene-transition", "mode": "wipe"},
            {"type": "image-motion", "mode": "slow-push"},
            {"type": "image-treatment", "style": "editorial"},
        ]
        (project / "scene.json").write_text(json.dumps({
            "style_profile": style,
            "scenes": [
                {"id": "hook", "layout": "hero-image", "effects": [{"type": "scene-transition", "mode": "dissolve"}]},
                {"id": "scene-1", "layout": "split-editorial", "image": "data:image/png;base64,AA==", "effects": effects},
                {"id": "cta", "layout": "closing-frame", "effects": [{"type": "scene-transition", "mode": "push"}]},
            ],
        }))
        (project / "storyboard.json").write_text(json.dumps({"scenes": [
            {"id": "scene-1", "visual_mode": "generated_image", "asset_required": False},
        ]}))
        (project / "asset-plan.json").write_text(json.dumps({
            "review_status": "approved_by_operator",
            "approved_assets": [{"scene_id": "scene-1", "sha256": "image-hash"}],
        }))

        report = premium_quality_report(project)
        self.assertEqual(report["result"], "passed")
        self.assertEqual(report["subject"], "media-project")
        self.assertTrue(all({"criterion", "method", "result", "evidence"}.issubset(check) for check in report["checks"]))
        approved = next(check for check in report["checks"] if check["id"] == "approved_image_assets")
        self.assertEqual(approved["image_scene_count"], 1)

    def test_quality_policy_rejects_portrait_scene_copy_that_exceeds_format_contract(self):
        project = self.root / "project"
        scene_path = project / "scene.json"
        scene_data = json.loads(scene_path.read_text())
        scene_data["style_profile"]["quality_profile"] = {"id": "premium"}
        scene_data["style_profile"]["screen_text"] = {"max_characters": 56, "max_words": 9, "max_lines": 4}
        scene_path.write_text(json.dumps(scene_data))
        storyboard_path = project / "storyboard.json"
        storyboard = json.loads(storyboard_path.read_text())
        storyboard["scenes"][0]["on_screen_text"] = "A long scene headline that explains the entire paragraph instead of a short visual thought and exceeds the portrait format contract"
        storyboard_path.write_text(json.dumps(storyboard))
        report = premium_quality_report(project)
        check = next(item for item in report["checks"] if item["id"] == "screen_copy_fit")
        self.assertFalse(check["passed"])
        self.assertEqual(check["findings"][0]["scene_id"], "scene-1")

    def test_quality_policy_rejects_diagram_layout_with_generic_or_missing_steps(self):
        project = self._write_premium_project()
        scene_path = project / "scene.json"
        scene_data = json.loads(scene_path.read_text())
        scene = next(item for item in scene_data["scenes"] if item["id"] == "scene-2")
        scene["layout"] = "process-flow"
        scene["visual_mode"] = "diagram"
        scene["diagram_steps"] = []
        scene_path.write_text(json.dumps(scene_data))
        storyboard_path = project / "storyboard.json"
        storyboard = json.loads(storyboard_path.read_text())
        next(item for item in storyboard["scenes"] if item["id"] == "scene-2")["visual_mode"] = "diagram"
        storyboard_path.write_text(json.dumps(storyboard))
        report = premium_quality_report(project)
        check = next(item for item in report["checks"] if item["id"] == "scene_layout_semantics")
        self.assertFalse(check["passed"])
        self.assertEqual(check["findings"][0]["scene_id"], "scene-2")

    def test_premium_scene_frames_use_the_hyperframes_bridge(self):
        project = self.root / "premium-frames"
        project.mkdir()
        (project / "scene.json").write_text(json.dumps({"fps": 30}))
        calls = []

        def render_hyperframes_stills(bundle, frames):
            calls.append((bundle, frames))
            for _, output in frames:
                output.write_bytes(b"hyperframes-frame")

        fake_bridge = types.SimpleNamespace(render_hyperframes_stills=render_hyperframes_stills, HyperFramesRenderError=RuntimeError)
        scenes = [
            {"id": "hook", "duration_seconds": 4},
            {"id": "scene-1", "duration_seconds": 5},
        ]
        with mock.patch.dict(sys.modules, {"atom_media.hyperframes": fake_bridge}):
            frames = _capture_premium_frames(project, scenes, project)
        self.assertEqual([frame for frame, _ in calls[0][1]], [60, 195])
        self.assertEqual([item["scene_id"] for item in frames], ["hook", "scene-1"])

    def test_premium_contact_sheet_scales_frames_before_stacking(self):
        target = self.root / "contact-sheet.png"
        frames = [{"path": str(self.root / f"scene-{index}.png")} for index in range(5)]

        def fake_run(command, **_kwargs):
            target.write_bytes(b"contact-sheet")
            return types.SimpleNamespace(returncode=0, stderr="")

        with mock.patch("atom_media.review.subprocess.run", side_effect=fake_run) as run:
            _write_premium_contact_sheet(frames, target)
        filter_complex = run.call_args.args[0][run.call_args.args[0].index("-filter_complex") + 1]
        self.assertIn("[0:v]scale=360:640[s0]", filter_complex)
        self.assertIn("[4:v]scale=360:640[s4]", filter_complex)
        self.assertIn("xstack=inputs=5:layout=0_0|360_0|720_0|0_640|360_640", filter_complex)
        self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
