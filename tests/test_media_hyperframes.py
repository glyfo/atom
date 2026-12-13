import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media.hyperframes import build_hyperframes_project


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADElEQVR42mNk+M/wHwAF/gL+f3RZ2QAAAABJRU5ErkJggg==")


class HyperFramesProjectTest(unittest.TestCase):
    def _bundle(self, root: Path) -> Path:
        bundle = root / "bundle"
        (bundle / "assets").mkdir(parents=True)
        (bundle / "assets/photo.png").write_bytes(PNG)
        (bundle / "scene.json").write_text(json.dumps({
            "schema_version": "atom.media-scene/v1",
            "canvas": {"width": 1080, "height": 1920},
            "fps": 30,
            "target_duration_seconds": 30,
            "title": "A measured story",
            "theme": {"background": "#0b241b", "accent": "#efa94f"},
            "assets": [{"source_path": "assets/photo.png", "path": "assets/photo.png"}],
            "scenes": [
                {"id": "hook", "layout": "hero-image", "kind": "hook", "headline": "A clear opening", "body": "A short explanation", "duration_seconds": 5, "effects": []},
                {"id": "evidence", "layout": "process-flow", "headline": "The process", "diagram_steps": ["Measure", "Compare", "Improve"], "duration_seconds": 20, "effects": [{"type": "scene-transition", "mode": "dissolve"}]},
                {"id": "close", "layout": "closing-frame", "headline": "Take the next step", "duration_seconds": 5, "effects": []},
            ],
        }))
        (bundle / "storyboard.json").write_text(json.dumps({"scenes": [
            {"id": "evidence", "image_path": "assets/photo.png"},
        ]}))
        (bundle / "asset-plan.json").write_text(json.dumps({"approved_assets": [{"scene_id": "evidence"}]}))
        return bundle

    def test_builds_self_contained_root_relative_hyperframes_html(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = self._bundle(Path(temporary))
            with patch("atom_media.hyperframes.require_premium_quality"), patch("atom_media.hyperframes.HYPERFRAMES_DIR", Path(temporary) / "runtime"):
                runtime = Path(temporary) / "runtime/node_modules/gsap/dist"
                runtime.mkdir(parents=True)
                (runtime / "gsap.min.js").write_text("window.gsap={timeline:()=>({set(){},fromTo(){},to(){},seek(){}})}")
                output = build_hyperframes_project(bundle)
            document = (output / "index.html").read_text()
            self.assertIn('data-composition-id="atom-newsletter-video"', document)
            self.assertIn('data-duration="30.0000"', document)
            self.assertIn("window.__timelines[\"atom-newsletter-video\"]", document)
            self.assertIn("The process", document)
            self.assertIn("assets/", document)
            self.assertTrue((output / "assets/gsap.min.js").is_file())
            self.assertEqual(len(list((output / "assets").glob("*.png"))), 1)

    def test_rejects_diagrams_outside_supported_step_count(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = self._bundle(Path(temporary))
            scene_path = bundle / "scene.json"
            project = json.loads(scene_path.read_text())
            project["scenes"][1]["diagram_steps"] = ["Only one"]
            scene_path.write_text(json.dumps(project))
            runtime = Path(temporary) / "runtime/node_modules/gsap/dist"
            runtime.mkdir(parents=True)
            (runtime / "gsap.min.js").write_text("gsap")
            with patch("atom_media.hyperframes.require_premium_quality"), patch("atom_media.hyperframes.HYPERFRAMES_DIR", Path(temporary) / "runtime"):
                with self.assertRaisesRegex(Exception, "2–5 steps"):
                    build_hyperframes_project(bundle)


if __name__ == "__main__":
    unittest.main()
