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


if __name__ == "__main__":
    unittest.main()
