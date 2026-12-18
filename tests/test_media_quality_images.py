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
        from atom_media.image_checks import defects, difference_hash
        with TemporaryDirectory() as directory:
            root = Path(directory)
            Image.new("RGB", (64, 64), (90, 90, 90)).save(root / "a.png")
            Image.new("RGB", (64, 64), (91, 90, 90)).save(root / "b.png")
            found, measured = defects(root / "b.png", {"scene-1": difference_hash(root / "a.png")})
            self.assertEqual(["near-duplicate"], [item["defect"] for item in found])
            self.assertEqual("scene-1", found[0]["of"])
            self.assertEqual({"scene": "scene-1", "distance": 0}, measured["nearest_picture"])


if __name__ == "__main__":
    unittest.main()
