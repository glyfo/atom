import json
import tempfile
import unittest
from pathlib import Path

from atom_media.style import StyleError, available_profiles, load_style_profile


class MediaStyleTest(unittest.TestCase):
    def test_both_candidate_profiles_are_valid_and_hash_stably(self):
        self.assertEqual(available_profiles(), ["cinematic-editorial", "cinematic-premium-v2", "data-newsroom"])
        for name in available_profiles():
            with self.subTest(style=name):
                first = load_style_profile(name)
                second = load_style_profile(name)
                self.assertEqual(first["sha256"], second["sha256"])
                self.assertGreaterEqual(first["contrast_ratio"], 4.5)
                self.assertTrue(all(size >= 32 for size in first["type_scale"].values()))
                self.assertTrue(first["font_hashes"])

    def test_rejects_undersized_text_and_low_contrast(self):
        source = Path(load_style_profile("cinematic-editorial")["profile_path"])
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "bad.json"
            profile = json.loads(source.read_text())
            profile["fonts"] = {"sans": {"family": "Test", "file": "font.ttf", "weights": [400]}}
            (Path(temporary) / "font.ttf").write_bytes((source.parent / "fonts/source-sans-3.ttf").read_bytes())
            profile["type_scale"]["body"] = 28
            target.write_text(json.dumps(profile))
            with self.assertRaisesRegex(StyleError, "at least 32"):
                load_style_profile(target)
            profile["type_scale"]["body"] = 42
            profile["palette"]["foreground"] = profile["palette"]["background"]
            target.write_text(json.dumps(profile))
            with self.assertRaisesRegex(StyleError, "Insufficient text contrast"):
                load_style_profile(target)

    def test_missing_font_is_rejected(self):
        source = Path(load_style_profile("cinematic-editorial")["profile_path"])
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "missing-font.json"
            value = json.loads(source.read_text())
            target.write_text(json.dumps(value))
            with self.assertRaisesRegex(StyleError, "Missing bundled font"):
                load_style_profile(target)

    def test_unknown_motion_preset_is_rejected(self):
        source = Path(load_style_profile("cinematic-editorial")["profile_path"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            profile = json.loads(source.read_text())
            profile["fonts"] = {"sans": {"family": "Test", "file": "font.ttf", "weights": [400]}}
            (root / "font.ttf").write_bytes((source.parent / "fonts/source-sans-3.ttf").read_bytes())
            profile["motion"]["default_image_motion"] = "jitter"
            (root / "invalid.json").write_text(json.dumps(profile))
            with self.assertRaisesRegex(StyleError, "unsupported preset"):
                load_style_profile(root / "invalid.json")


if __name__ == "__main__":
    unittest.main()
