import importlib.util
import tempfile
import unittest
from pathlib import Path

from atom_media.style_preview import render_style_preview


class MediaStylePreviewTest(unittest.TestCase):
    def test_preview_renders_mobile_sheets_for_both_styles_without_inference(self):
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed")
        with tempfile.TemporaryDirectory() as temporary:
            result = render_style_preview(None, Path(temporary))
            self.assertEqual(result["network_requests"], 0)
            self.assertEqual(result["inference_requests"], 0)
            self.assertEqual(
                {item["style_id"] for item in result["styles"]},
                {"cinematic-editorial", "cinematic-premium-v2", "data-newsroom"},
            )
            for style in result["styles"]:
                folder = Path(style["path"])
                self.assertTrue((folder / "contact-sheet.png").is_file())
                self.assertTrue((folder / "index.html").is_file())
                self.assertIn("data:image/png;base64,", (folder / "index.html").read_text(encoding="utf-8"))
                self.assertEqual(len(list(folder.glob("scene-*.png"))), 5)


if __name__ == "__main__":
    unittest.main()
