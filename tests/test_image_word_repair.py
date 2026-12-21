"""A word drawn into a picture is blurred where it is, and a reviewer's claim of words needs a word as evidence."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from atom_media import image_checks, image_review


def _picture_with_word(path: Path) -> None:
    image = Image.new("RGB", (1088, 1920), (70, 90, 110))
    draw = ImageDraw.Draw(image)
    for y in range(0, 1920, 40):
        draw.line([(0, y), (1088, y + 30)], fill=(90, 110, 130), width=6)
    font = None
    for candidate in ("/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(candidate).is_file():
            font = ImageFont.truetype(candidate, 150)
            break
    draw.text((120, 800), "GOVERNANCE", fill=(245, 245, 245), font=font)
    image.save(path)


@unittest.skipUnless(image_checks.ocr_available(), "tesseract is not installed")
class SuppressWordsTests(unittest.TestCase):
    def test_a_readable_word_is_blurred_and_reads_clean_afterwards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.png"
            _picture_with_word(path)
            before = image_checks.drawn_words(path)
            self.assertTrue(before, "the fixture must be read as a word first")
            blurred = image_checks.suppress_words(path, 12)
            self.assertTrue(blurred)
            self.assertFalse(image_checks.drawn_words(path))

    def test_a_picture_without_words_is_left_alone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.png"
            Image.new("RGB", (1088, 1920), (70, 90, 110)).save(path)
            before = path.read_bytes()
            self.assertEqual(image_checks.suppress_words(path, 12), [])
            self.assertEqual(path.read_bytes(), before)


class WordsEvidenceTests(unittest.TestCase):
    def _kinds(self, judgment: dict) -> list[str]:
        base = {"single_photograph": True, "flat_opaque_block": False, "subject_visible": True, "in_focus": True}
        return [item["defect"] for item in image_review.defects_of({**base, **judgment})]

    def test_a_claim_without_a_word_is_not_a_defect(self) -> None:
        self.assertEqual(self._kinds({"words_in_image": True, "words_read": []}), [])
        self.assertEqual(self._kinds({"words_in_image": True, "words_read": ["a", "1"]}), [])

    def test_a_claim_with_a_word_is_a_defect(self) -> None:
        self.assertEqual(self._kinds({"words_in_image": True, "words_read": ["SAFETY"]}), ["text-in-image"])

    def test_an_old_answer_without_evidence_still_counts(self) -> None:
        self.assertEqual(self._kinds({"words_in_image": True}), ["text-in-image"])


class VotingTests(unittest.TestCase):
    def _run(self, answers: list[dict], votes: str = "3") -> dict:
        from unittest import mock
        import os
        base = {"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": True, "in_focus": True, "supports_message": True, "cost_usd": 0.04, "tokens": {"input": 10, "output": 5}}
        replies = iter({**base, **answer} for answer in answers)
        with mock.patch.dict(os.environ, {"ATOM_IMAGE_REVIEW_VOTES": votes}), mock.patch.object(image_review, "_review_once", side_effect=lambda *_: next(replies)):
            return image_review.review(Path("x.png"), {"on_screen_text": "a"})

    def test_a_defect_that_only_one_reading_names_is_dropped(self) -> None:
        verdict = self._run([{"supports_message": False}, {}, {}])
        self.assertEqual([], image_review.defects_of(verdict))
        self.assertAlmostEqual(0.12, verdict["cost_usd"])

    def test_a_defect_that_most_readings_name_stays(self) -> None:
        verdict = self._run([{"supports_message": False}, {"supports_message": False}, {}])
        self.assertEqual(["off-message"], [item["defect"] for item in image_review.defects_of(verdict)])

    def test_a_clean_first_reading_costs_one_call_and_one_vote_reads_once(self) -> None:
        self.assertEqual(0.04, self._run([{}])["cost_usd"])
        verdict = self._run([{"supports_message": False}], votes="1")
        self.assertEqual(["off-message"], [item["defect"] for item in image_review.defects_of(verdict)])


if __name__ == "__main__":
    unittest.main()
