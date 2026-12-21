import json
import tempfile
import unittest
from pathlib import Path

import json as _json
from pathlib import Path as _Path

from atom_media.assets import SceneAssetError, build_scene_assets, mark_scene_assets_reviewed

IMAGERY = _json.loads((_Path(__file__).resolve().parents[1] / "media_profiles" / "compositions" / "editorial.json").read_text())["imagery"]  # the words of the image model are the composition profile's


def png_fixture(width: int = 320, height: int = 180) -> bytes:
    # A minimal header is sufficient for asset metadata validation here.
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"


class SceneAssetsTest(unittest.TestCase):
    def make_project(self, root: Path):
        root.mkdir(parents=True)
        storyboard = {"schema_version": "atom.newsletter-storyboard/v1", "title": "Story", "scenes": [
            {"id": "scene-1", "visual_mode": "generated_image", "image_prompt": "A quiet editorial still, no text.", "visual_direction": "A quiet editorial still.", "on_screen_text": "A headline"},
            {"id": "scene-2", "visual_mode": "typography", "image_prompt": "", "visual_direction": "Typography.", "on_screen_text": "A quote"},
        ]}
        (root / "storyboard.json").write_text(json.dumps(storyboard))
        return storyboard

    def test_only_selected_still_endpoint_is_called_and_trace_is_saved(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self.make_project(project)
            calls = []
            def fake_image(prompt, output, width, height, steps):
                calls.append((prompt, width, height, steps))
                output.write_bytes(png_fixture())
                return {"profile": "test-image-model"}
            result = build_scene_assets(project, generate_missing=True, scene_ids=None, force=False, policy=IMAGERY, generate=fake_image, style_prompt_rules=["one clear subject"])
            self.assertEqual(len(calls), 1)
            self.assertIn("one clear subject", calls[0][0])
            self.assertEqual(result["generated"], 1)
            trace = json.loads((project / "asset-plan.json").read_text())
            self.assertEqual(trace["assets"][0]["model"], "test-image-model")
            self.assertEqual(trace["assets"][0]["width"], 320)
            story = json.loads((project / "storyboard.json").read_text())
            self.assertTrue(story["scenes"][0]["image_path"].startswith("assets/generated/"))
            self.assertTrue((project / "asset-review.html").is_file())

    def test_force_cannot_replace_a_supplied_image(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self.make_project(project)
            story = json.loads((project / "storyboard.json").read_text())
            story["scenes"][0]["image_path"] = "assets/source.png"
            (project / "storyboard.json").write_text(json.dumps(story))
            with self.assertRaisesRegex(SceneAssetError, "will not replace supplied images"):
                build_scene_assets(project, generate_missing=False, scene_ids=["scene-1"], force=True, policy=IMAGERY, generate=lambda *_: {})

    def test_premium_assets_use_portrait_dimensions_for_required_scenes(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self.make_project(project)
            storyboard_path = project / "storyboard.json"
            storyboard = json.loads(storyboard_path.read_text())
            storyboard["scenes"][0]["asset_required"] = True
            storyboard_path.write_text(json.dumps(storyboard))
            (project / "manifest.json").write_text(json.dumps({"style": {"id": "cinematic-premium-v2"}}))
            calls = []

            def fake_image(prompt, output, width, height, steps):
                calls.append((prompt, width, height, steps))
                output.write_bytes(png_fixture(width, height))
                return {"profile": "test-image-model"}

            result = build_scene_assets(project, generate_missing=True, scene_ids=None, force=False, policy=IMAGERY,
                                        generate=fake_image, style_id="cinematic-premium-v2")
            self.assertEqual(result["generated"], 1)
            self.assertEqual(calls[0][1:], (1280, 1920, 28))  # premium: larger and with more sampling than the minimum
            asset = result["assets"][0]
            self.assertEqual((asset["width"], asset["height"]), (1280, 1920))

    def test_brand_style_with_premium_quality_uses_premium_asset_dimensions(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            story = self.make_project(project)
            story["scenes"][0]["asset_required"] = True
            (project / "storyboard.json").write_text(json.dumps(story))
            (project / "scene.json").write_text(json.dumps({"style_profile": {
                "style_id": "fieldnote-editorial-linkedin-premium",
                "quality_profile": {"id": "premium"},
            }}))
            calls = []
            def fake_image(prompt, output, width, height, steps):
                calls.append((width, height))
                output.write_bytes(png_fixture(width, height))
                return {"profile": "test-image-model"}
            result = build_scene_assets(project, generate_missing=True, scene_ids=None, force=False, policy=IMAGERY,
                                        generate=fake_image, style_id="fieldnote-editorial-linkedin-premium")
            self.assertEqual(result["generated"], 1)
            self.assertEqual(calls, [(1280, 1920)])

    def test_regeneration_keeps_previous_image_and_sends_the_prompt_of_the_agent_as_it_is(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            story = self.make_project(project)
            story["scenes"][0]["image_prompt"] = "Close-up of soil sensor device on vine row, with digital display."
            story["scenes"][0]["image_path"] = "assets/generated/scene-1.png"
            old_image = project / "assets/generated/scene-1.png"
            old_image.parent.mkdir(parents=True)
            old_image.write_bytes(png_fixture())
            (project / "storyboard.json").write_text(json.dumps(story))
            (project / "asset-plan.json").write_text(json.dumps({"assets": [{
                "scene_id": "scene-1", "path": "assets/generated/scene-1.png", "sha256": "prior",
            }]}))
            prompts = []
            def fake_image(prompt, output, width, height, steps):
                prompts.append(prompt)
                output.write_bytes(png_fixture())
                return {"profile": "test-image-model"}
            result = build_scene_assets(project, generate_missing=True, scene_ids=None, force=True, policy=IMAGERY, generate=fake_image)
            self.assertEqual(1, result["generated"])
            self.assertTrue(old_image.is_file())
            self.assertNotEqual("assets/generated/scene-1.png", result["assets"][0]["path"])
            self.assertTrue(prompts[0].startswith("Close-up of soil sensor device on vine row, with digital display."))
            self.assertNotIn("matte sealed housing", prompts[0])
            self.assertIsNone(result["assets"][0].get("prompt_rewrite"))

    def test_premium_approval_rejects_landscape_or_missing_required_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self.make_project(project)
            storyboard_path = project / "storyboard.json"
            storyboard = json.loads(storyboard_path.read_text())
            storyboard["scenes"][0]["asset_required"] = True
            storyboard_path.write_text(json.dumps(storyboard))
            (project / "manifest.json").write_text(json.dumps({"style": {"id": "cinematic-premium-v2"}}))
            generated = project / "assets" / "generated" / "scene-1.png"
            generated.parent.mkdir(parents=True)
            generated.write_bytes(png_fixture(1536, 1024))
            (project / "asset-plan.json").write_text(json.dumps({"assets": [{
                "scene_id": "scene-1", "path": "assets/generated/scene-1.png", "sha256": "test",
                "width": 1536, "height": 1024,
            }]}))
            with self.assertRaisesRegex(SceneAssetError, "portrait"):
                mark_scene_assets_reviewed(project)


if __name__ == "__main__":
    unittest.main()
