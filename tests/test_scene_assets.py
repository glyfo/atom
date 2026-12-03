import json
import tempfile
import unittest
from pathlib import Path

from scene_assets import SceneAssetError, build_scene_assets


def png_fixture() -> bytes:
    # A minimal header is sufficient for asset metadata validation here.
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + (320).to_bytes(4, "big") + (180).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"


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
            result = build_scene_assets(project, generate_missing=True, scene_ids=None, force=False, generate=fake_image, style_prompt_rules=["one clear subject"])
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
                build_scene_assets(project, generate_missing=False, scene_ids=["scene-1"], force=True, generate=lambda *_: {})


if __name__ == "__main__":
    unittest.main()
