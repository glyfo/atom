"""The opening and closing pictures move: the camera is planned in the asset plan and drawn by the render, and a failure leaves the still."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from atom_media.animation import animate_assets, camera_of
from atom_media.hyperframes import build_hyperframes_project
from tests.test_media_hyperframes import HyperFramesProjectTest


def project_with_stills(root: Path) -> dict:
    (root / "assets/generated").mkdir(parents=True)
    records = []
    for scene_id in ("hook", "scene-1", "cta"):
        Image.new("RGB", (8, 8), (10, 20, 30)).save(root / f"assets/generated/{scene_id}.png")
        records.append({"scene_id": scene_id, "path": f"assets/generated/{scene_id}.png"})
    (root / "scene-plan.json").write_text(json.dumps({"scenes": [{"scene_id": "hook", "duration_seconds": 3.2}, {"scene_id": "cta", "duration_seconds": 6.1}]}))
    return {"assets": records}


class AnimationTests(unittest.TestCase):
    def test_only_hook_and_cta_get_a_camera_move_and_each_is_traced(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan, events, saved = project_with_stills(root), [], []
            animate_assets(root, plan, events, lambda: saved.append(len(events)))
            by_scene = {item["scene_id"]: item for item in plan["assets"]}
            self.assertNotIn("animation", by_scene["scene-1"])
            self.assertEqual(("camera-push", 3.2), (by_scene["hook"]["animation"]["method"], by_scene["hook"]["animation"]["seconds"]))
            self.assertEqual(6.1, by_scene["cta"]["animation"]["seconds"])
            self.assertEqual("assets/generated/hook.png", by_scene["hook"]["animation"]["path"])
            self.assertEqual(["image.animation"] * 2, [event["name"] for event in events])
            self.assertTrue(all({"elapsed_ms", "method"} <= set(event["attributes"]) for event in events))
            self.assertEqual([1, 2], saved)  # saved after each scene, not at the end

    def test_a_failed_animation_leaves_the_still_and_never_raises(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan, events = project_with_stills(root), []

            def broken(scene_id: str, still: Path, seconds: float) -> dict:
                raise RuntimeError("the node did not answer")

            animate_assets(root, plan, events, lambda: None, broken)
            hook = next(item for item in plan["assets"] if item["scene_id"] == "hook")
            self.assertEqual("still", hook["animation"]["method"])
            self.assertIn("did not answer", hook["animation"]["failed"])
            self.assertIsNone(camera_of(plan, "hook"))
            self.assertIn("did not answer", events[0]["attributes"]["failed"])

    def test_a_missing_still_leaves_the_still_method(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan = project_with_stills(root)
            (root / "assets/generated/cta.png").unlink()
            animate_assets(root, plan, [], lambda: None)
            self.assertEqual("still", next(item for item in plan["assets"] if item["scene_id"] == "cta")["animation"]["method"])

    def test_the_render_draws_the_planned_camera_and_keeps_the_usual_one_without_it(self) -> None:
        helper = HyperFramesProjectTest()
        with tempfile.TemporaryDirectory() as temporary:
            def build(with_animation: bool) -> str:
                root = Path(temporary) / ("a" if with_animation else "b")
                root.mkdir()
                bundle = helper._bundle(root)
                story = json.loads((bundle / "storyboard.json").read_text())
                story["bookend_assets"] = {"hook": {"image_path": "assets/photo.png"}}
                (bundle / "storyboard.json").write_text(json.dumps(story))
                plan = {"approved_assets": [{"scene_id": "evidence"}, {"scene_id": "hook"}], "assets": [{"scene_id": "hook", "path": "assets/photo.png"}]}
                if with_animation:
                    animate_assets(bundle, plan, [], lambda: None)
                    (bundle / "scene-plan.json").unlink(missing_ok=True)
                (bundle / "asset-plan.json").write_text(json.dumps(plan))
                scene = json.loads((bundle / "scene.json").read_text())
                scene["assets"].append({"source_path": "assets/photo.png", "path": "assets/photo.png"})
                (bundle / "scene.json").write_text(json.dumps(scene))
                with patch("atom_media.hyperframes.require_premium_quality"), patch("atom_media.hyperframes.HYPERFRAMES_DIR", root / "runtime"):
                    runtime = root / "runtime/node_modules/gsap/dist"
                    runtime.mkdir(parents=True)
                    (runtime / "gsap.min.js").write_text("window.gsap={}")
                    return (build_hyperframes_project(bundle) / "index.html").read_text()

            self.assertIn("scale:1.08,xPercent:-1.5,yPercent:1.0", build(True))
            self.assertNotIn("yPercent:1.0", build(False))


if __name__ == "__main__":
    unittest.main()
