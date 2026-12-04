import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from media_remotion import build_remotion_props
from media_render import render


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADElEQVR42mNk+M/wHwAF/gL+f3RZ2QAAAABJRU5ErkJggg==")


class RemotionBridgeTest(unittest.TestCase):
    def _bundle(self, root: Path) -> Path:
        bundle = root / "bundle"
        asset_dir = bundle / "assets/generated"
        asset_dir.mkdir(parents=True)
        asset = asset_dir / "editorial-desk.png"
        asset.write_bytes(PNG)
        uri = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")
        (bundle / "scene.json").write_text(json.dumps({
            "title": "Premium", "fps": 30, "target_duration_seconds": 30,
            "assets": [{"source_path": "assets/generated/editorial-desk.png", "path": "assets/generated/editorial-desk.png"}],
            "scenes": [{"id": "scene-1", "layout": "split-editorial", "headline": "A story", "duration_seconds": 30, "image": uri, "effects": []}],
        }))
        (bundle / "storyboard.json").write_text(json.dumps({"scenes": [{"id": "scene-1", "image_path": "assets/generated/editorial-desk.png"}]}))
        (bundle / "asset-plan.json").write_text(json.dumps({"approved_assets": [{"scene_id": "scene-1"}]}))
        return bundle

    def test_build_remotion_props_copies_only_approved_bundle_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch("media_remotion.require_premium_quality"):
                props_path = build_remotion_props(self._bundle(root), root / "workspace")
            props = json.loads(props_path.read_text())
            self.assertEqual(props["scenes"][0]["imagePath"].split("/")[0], "assets")
            self.assertEqual(len(list((root / "workspace/public/assets").iterdir())), 1)

    def test_premium_render_routes_to_remotion_not_playwright(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary) / "project"
            bundle.mkdir()
            (bundle / "scene.json").write_text(json.dumps({
                "schema_version": "atom.media-scene/v1", "canvas": {"width": 1080, "height": 1920}, "fps": 30,
                "target_duration_seconds": 30, "style_profile": {"style_id": "cinematic-premium-v2"},
                "scenes": [{"id": "hook", "duration_seconds": 30}],
            }))
            (bundle / "manifest.json").write_text(json.dumps({}))
            (bundle / "index.html").write_text("<!doctype html>")
            output = bundle / "output.mp4"
            result = {"path": str(output), "bytes": 1, "sha256": "a", "codec": "h264", "container": "mp4", "width": 1080, "height": 1920, "fps": 30, "frames": 900, "duration_seconds": 30, "render_elapsed_ms": 1, "engine": "remotion"}
            with patch("media_render.require_premium_quality"), patch("media_render.render_premium", return_value=result) as premium:
                render(bundle, output)
            premium.assert_called_once_with(bundle.resolve(), output, None)


if __name__ == "__main__":
    unittest.main()
