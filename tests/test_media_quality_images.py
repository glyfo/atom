"""The premium policy compares pictures, not file names."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from atom_media.quality import _image_fingerprint


class ImageFingerprintTest(unittest.TestCase):
    def test_two_names_for_one_picture_are_one_fingerprint(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (8, 8), (10, 20, 30)).save(root / "a.png")
            (root / "b.png").write_bytes((root / "a.png").read_bytes())
            Image.new("RGB", (8, 8), (11, 20, 30)).save(root / "c.png")
            self.assertEqual(_image_fingerprint(root, "a.png"), _image_fingerprint(root, "b.png"))
            self.assertNotEqual(_image_fingerprint(root, "a.png"), _image_fingerprint(root, "c.png"))

    def test_a_picture_carried_as_a_data_uri_of_megabytes_is_fingerprinted_at_once(self) -> None:
        import base64
        import os
        import time
        with TemporaryDirectory() as directory:
            uri = "data:image/png;base64," + base64.b64encode(os.urandom(2 * 1024 * 1024)).decode()
            started = time.monotonic()
            first = _image_fingerprint(Path(directory), uri)
            self.assertLess(time.monotonic() - started, 1.0)
            self.assertEqual(first, _image_fingerprint(Path(directory), uri))
            self.assertNotEqual(first, _image_fingerprint(Path(directory), uri[:-4] + "AAAA"))

    def test_a_missing_file_still_gives_a_fingerprint_of_its_name(self) -> None:
        with TemporaryDirectory() as directory:
            self.assertEqual(_image_fingerprint(Path(directory), "x.png"), _image_fingerprint(Path(directory), "x.png"))
            self.assertNotEqual(_image_fingerprint(Path(directory), "x.png"), _image_fingerprint(Path(directory), "y.png"))


class DefectsTest(unittest.TestCase):
    def test_a_file_that_does_not_decode_is_a_defect_and_not_a_crash(self) -> None:
        from atom_media.image_checks import defects
        with TemporaryDirectory() as directory:
            broken = Path(directory) / "broken.png"
            broken.write_bytes(b"\x89PNG\r\n\x1a\nnot an image")
            found, measured = defects(broken, {})
            self.assertEqual(["unreadable-image"], [item["defect"] for item in found])

    def test_a_flat_picture_that_repeats_another_is_a_near_duplicate(self) -> None:
        from atom_media.image_checks import defects, fingerprint
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (64, 64), (90, 90, 90)).save(root / "a.png")
            Image.new("RGB", (64, 64), (91, 90, 90)).save(root / "b.png")
            found, measured = defects(root / "b.png", {"scene-1": fingerprint(root / "a.png")})
            self.assertEqual(["near-duplicate"], [item["defect"] for item in found])
            self.assertEqual("scene-1", found[0]["of"])
            self.assertEqual({"scene": "scene-1", "distance": 0, "colour_distance": 0.3}, measured["nearest_picture"])


class ImageReviewTest(unittest.TestCase):
    def test_the_review_is_off_unless_it_is_asked_for_and_never_passes_a_picture_it_did_not_see(self) -> None:
        import os
        from unittest import mock
        from atom_media import image_review
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ATOM_IMAGE_REVIEW", None)
            self.assertFalse(image_review.available())
            judgment = image_review.review(Path("x.png"))
        self.assertIn("unavailable", judgment)
        self.assertEqual([], image_review.defects_of(judgment))  # nothing is claimed about a picture that was not seen

    def test_what_the_model_saw_becomes_defects(self) -> None:
        from atom_media.image_review import defects_of
        seen = {"single_photograph": False, "words_in_image": True, "flat_opaque_block": True, "notes": ["two photographs"]}
        self.assertEqual(["stacked-frames", "text-in-image", "flat-block"], [item["defect"] for item in defects_of(seen)])
        self.assertEqual(["weak-subject"], [item["defect"] for item in defects_of({**seen, "single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "subject_visible": False})])
        self.assertEqual([], defects_of({"single_photograph": True, "words_in_image": False, "flat_opaque_block": False, "notes": []}))


PICTURES = Path(__file__).resolve().parent / "fixtures" / "pictures"


@unittest.skipUnless(__import__("atom_media.image_checks", fromlist=["x"]).ocr_available(), "tesseract is not installed")
class RealDefectsTest(unittest.TestCase):
    """Pictures of the image model that the review rejected, and that the first version of the checks let pass. They are the cases that the checks must keep seeing."""

    def test_words_drawn_over_a_photograph_are_seen(self) -> None:
        from atom_media.image_checks import defects
        for name in ("words-and-two-panels", "words-over-conveyor"):  # "ICAECTA" in white over grass, and five invented words over a conveyor
            found, _ = defects(PICTURES / f"{name}.jpg", {})
            self.assertIn("text-in-image", [item["defect"] for item in found], name)

    def test_two_photographs_one_over_the_other_are_seen(self) -> None:
        from atom_media.image_checks import defects
        for name in ("words-and-two-panels", "two-panels-hands"):
            found, _ = defects(PICTURES / f"{name}.jpg", {})
            self.assertIn("stacked-frames", [item["defect"] for item in found], name)

    def test_the_noise_of_a_texture_is_not_a_word(self) -> None:
        """OCR read "ome", "Gag" and "lll" in pictures with no words, in three real productions: a word has four letters and at least three different ones."""
        from unittest import mock
        from atom_media import image_checks
        rows = "level\tconf\ttext\n5\t88\tome\n5\t75\tGag\n5\t92\tlll\n5\t95\tBUTE\n5\t92\tICAECTA\n5\t40\tfaint\n"
        with mock.patch.object(image_checks.subprocess, "run", return_value=mock.Mock(stdout=rows)):
            self.assertEqual(["BUTE", "ICAECTA"], image_checks._read(PICTURES / "clean-workbench.jpg"))

    def test_pictures_without_words_are_not_flagged(self) -> None:
        from atom_media.image_checks import defects
        for name in ("clean-workbench", "paper-stack-scene", "paper-stack-hook"):
            self.assertEqual([], defects(PICTURES / f"{name}.jpg", {})[0], name)

    def test_the_hook_that_is_the_same_paper_stack_as_the_scene_is_a_near_duplicate_and_a_different_scene_is_not(self) -> None:
        from atom_media.image_checks import defects, fingerprint
        scene = {"scene-1": fingerprint(PICTURES / "paper-stack-scene.jpg")}
        found, _ = defects(PICTURES / "paper-stack-hook.jpg", scene)
        self.assertEqual(["near-duplicate"], [item["defect"] for item in found])
        self.assertEqual([], defects(PICTURES / "clean-workbench.jpg", scene)[0])


if __name__ == "__main__":
    unittest.main()
