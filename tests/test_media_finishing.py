"""The finishing of a video in its composition: short captions, the variants of the profile and a layer that builds for each of them."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atom_media import finishing

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "media_profiles" / "compositions" / "editorial.json").read_text(encoding="utf-8"))


def words(text: str, start: float = 0.0) -> list[dict]:
    return [{"word": word, "start": start + index * 0.4, "end": start + index * 0.4 + 0.35} for index, word in enumerate(text.split())]


class CaptionPagesTest(unittest.TestCase):
    def test_pages_are_short_end_with_their_sentence_and_not_on_a_hanging_word(self) -> None:
        rules = PROFILE["captions"]
        pages = finishing.caption_pages(words("Your AI aces the demo, then forgets the rule of yesterday at work. MIT found only a few reach production."), [], rules, 28)
        texts = [" ".join(word["word"] for word in page["words"]) for page in pages]
        self.assertTrue(all(len(text) <= 44 for text in texts), texts)
        self.assertTrue(any(text.endswith("work.") for text in texts), texts)
        self.assertFalse(any(text.split()[-1].lower() in ("the", "of", "a") for text in texts), texts)
        self.assertEqual(sorted(page["start"] for page in pages), [page["start"] for page in pages])
        self.assertTrue(all(first["end"] <= second["start"] for first, second in zip(pages, pages[1:])))


class CaptionsSeenTest(unittest.TestCase):
    def test_a_dark_word_on_the_accent_is_lettering_and_an_empty_band_is_not(self) -> None:
        def frame(*boxes: tuple[int, int, int, int, int]) -> bytes:
            pixels = bytearray([20]) * (270 * 480)
            for left, top, right, bottom, value in boxes:
                for row in range(top, bottom):
                    pixels[row * 270 + left:row * 270 + right] = bytes([value]) * (right - left)
            return bytes(pixels)

        top = finishing.caption_burn.top_of_band() // 4
        pill = frame((110, top + 4, 160, top + 22, 150), (118, top + 9, 124, top + 17, 25), (130, top + 9, 136, top + 17, 25), (142, top + 9, 148, top + 17, 25))
        page = [{"start": 0.0, "end": 1.0}]
        for drawn, expected in ((pill, 1), (frame(), 0)):
            with patch.object(finishing.caption_burn, "_frame_gray", return_value=drawn):
                self.assertEqual((1, expected), finishing.captions_seen(Path("v.mp4"), page))

    def test_no_page_is_left_with_one_word_of_a_sentence(self) -> None:
        pages = finishing.caption_pages(words("As its pile of notes grows and grows it only gets much worse."), [], PROFILE["captions"], 28)
        self.assertTrue(all(len(page["words"]) > 1 for page in pages), pages)


class VariantsTest(unittest.TestCase):
    def test_every_variant_of_the_profile_builds_its_composition(self) -> None:
        config = finishing.settings(PROFILE["layout"])
        self.assertIn(config["default"], config["variants"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            timeline = root / "timeline"
            timeline.mkdir()
            (timeline / "source.md").write_text("# The real title\n\ntext\n", encoding="utf-8")
            (timeline / "scene.json").write_text(json.dumps({"title": "fallback", "target_duration_seconds": 30, "style_profile": {"layout": PROFILE["layout"], "call_to_action": {"label": "Read </script>", "detail": "Link in the first comment"}},
                                                              "scenes": [{"id": "a", "layout": "closing-frame", "headline": "See how", "duration_seconds": 30, "effects": []}]}), encoding="utf-8")

            def built(bundle: Path) -> Path:
                project = bundle / "hyperframes-project"
                project.mkdir()
                (project / "index.html").write_text("<html><head><style></style></head><body></body></html>", encoding="utf-8")
                return project

            for name in config["variants"]:
                with patch.object(finishing, "build_hyperframes_project", side_effect=built):
                    project, data = finishing.build(timeline, words("See how in the first comment."), root / "work", name, rules=PROFILE["captions"])
                page = (project / "index.html").read_text(encoding="utf-8")
                self.assertEqual("The real title", data["title"])
                self.assertEqual(config["variants"][name], data["variant"])
                self.assertIn('<script src="atom-finish.js"></script>', page)
                self.assertNotIn("Read </script>", page)  # a text of the brand cannot close the script
                self.assertTrue((project / "atom-finish.js").is_file())
            with self.assertRaises(finishing.FinishingError):
                finishing.build(timeline, [], root / "work", "no-such-variant", rules={})


if __name__ == "__main__":
    unittest.main()
