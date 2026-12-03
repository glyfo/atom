import unittest

from newsletter_storyboard import StoryboardError, validate_storyboard


class StoryboardImagePathTest(unittest.TestCase):
    def make_storyboard(self, image_path=None):
        source = "A clear claim. A second clear claim. A third clear claim."
        return source, {
            "title": "A short story",
            "hook": "A clear hook",
            "narration": "Three supported claims make a short story.",
            "closing_cta": "Review the evidence",
            "scenes": [
                {"narration": "First claim.", "source_quotes": ["A clear claim."], "image_path": image_path},
                {"narration": "Second claim.", "source_quotes": ["A second clear claim."], "image_path": None},
                {"narration": "Third claim.", "source_quotes": ["A third clear claim."], "image_path": None},
            ],
        }

    def test_null_image_paths_remain_empty(self):
        source, storyboard = self.make_storyboard()
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertIsNone(normalized["scenes"][0]["image_path"])
        self.assertIsNone(normalized["scenes"][1]["image_path"])

    def test_relative_image_path_is_preserved(self):
        source, storyboard = self.make_storyboard(" assets/hero.png ")
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["image_path"], "assets/hero.png")

    def test_non_string_image_path_is_rejected(self):
        source, storyboard = self.make_storyboard(123)
        with self.assertRaisesRegex(StoryboardError, "relative path or null"):
            validate_storyboard(storyboard, source, 30)

    def test_scene_visual_modes_are_explicit_and_image_prompt_is_required(self):
        source, storyboard = self.make_storyboard()
        storyboard["scenes"][0].update({"visual_mode": "generated_image", "image_prompt": "Photorealistic still, one subject, natural light, no text."})
        normalized = validate_storyboard(storyboard, source, 30)
        self.assertEqual(normalized["scenes"][0]["visual_mode"], "generated_image")
        self.assertTrue(normalized["scenes"][0]["visual_direction"])
        storyboard["scenes"][1]["visual_mode"] = "generated_image"
        with self.assertRaisesRegex(StoryboardError, "requires an image_prompt"):
            validate_storyboard(storyboard, source, 30)


if __name__ == "__main__":
    unittest.main()
