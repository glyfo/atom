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

    def test_a_pale_picture_gets_a_stronger_veil(self):
        from atom_media.hyperframes import text_zone_scrim
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            pale, dark = Path(directory) / "pale.png", Path(directory) / "dark.png"
            Image.new("RGB", (100, 200), (225, 225, 225)).save(pale)
            Image.new("RGB", (100, 200), (20, 30, 25)).save(dark)
            self.assertEqual((0.24, 0.88), text_zone_scrim(dark))  # a dark picture keeps the usual veil
            middle, end = text_zone_scrim(pale)
            self.assertGreater(middle, 0.55)
            self.assertGreater(end, 0.9)
            self.assertEqual((0.24, 0.88), text_zone_scrim(Path(directory) / "missing.png"))

    def test_layout_and_metric_display(self):
        from atom_media.hyperframes import _display_qualifiers_removed, _repeats_figure
        self.assertEqual(_display_qualifiers_removed("(about) of pull requests"), "of pull requests")
        self.assertEqual(_display_qualifiers_removed("15% (approx.)"), "15%")
        self.assertTrue(_repeats_figure("About 15% of Uber's pull requests", "15%"))
        self.assertFalse(_repeats_figure("Pull requests at Uber", "15%"))
        with tempfile.TemporaryDirectory() as temporary:
            bundle = self._bundle(Path(temporary))
            scene_path = bundle / "scene.json"
            project = json.loads(scene_path.read_text())
            project["scenes"].insert(1, {"id": "metric", "layout": "metric-highlight", "headline": "About 15% of Uber's pull requests", "duration_seconds": 5, "effects": [],
                                         "metric": {"value": "15%", "label": "(about) of pull requests come from agents"}})
            project["scenes"][2]["duration_seconds"] = 15
            scene_path.write_text(json.dumps(project))
            runtime = Path(temporary) / "runtime/node_modules/gsap/dist"
            runtime.mkdir(parents=True)
            (runtime / "gsap.min.js").write_text("gsap")
            with patch("atom_media.hyperframes.require_premium_quality"), patch("atom_media.hyperframes.HYPERFRAMES_DIR", Path(temporary) / "runtime"):
                document = (build_hyperframes_project(bundle) / "index.html").read_text()
        self.assertIn('<h1 class="headline is-repeat">', document)
        self.assertNotIn("(about)", document)
        self.assertIn("of pull requests come from agents", document)
        self.assertIn(".split-editorial .image-layer{bottom:auto;height:1076px", document)  # the photograph keeps the upper 56% of the frame
        roles = json.loads((Path(__file__).resolve().parents[1] / "media_profiles/compositions/editorial.json").read_text())["editorial_system"]["typography"]["roles"]
        self.assertGreaterEqual(roles["headline"]["min_size"], 84)
        self.assertGreater(roles["closing_action"]["min_size"], roles["headline"]["max_size"])  # bookend headlines are larger than the content ones
        self.assertIn("font-size:max(var(--type-label),var(--step-size,46px))", document)  # step labels: 46 px, smaller when a step is long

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
