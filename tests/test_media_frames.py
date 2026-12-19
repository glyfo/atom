"""An empty frame at a cut is found."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from atom_media.frames import blank_runs


DETAIL = "testsrc2=s=180x320:r=30:d={seconds}"
FLAT = "color=c=0x0c1018:s=180x320:r=30:d={seconds}"


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required")
class BlankFramesTest(unittest.TestCase):
    def make(self, root: Path, name: str, flat_seconds: float) -> Path:
        # a scene with detail (noise), then a flat stretch, then a scene with detail
        def part(file: str, source: str, seconds: float) -> None:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source.format(seconds=seconds), "-pix_fmt", "yuv420p", str(root / file)], check=True)

        part("a.mp4", DETAIL, 1.0)
        parts = ["a.mp4"]
        if flat_seconds:
            part("flat.mp4", FLAT, flat_seconds)
            parts.append("flat.mp4")
        part("b.mp4", DETAIL, 1.0)
        parts.append("b.mp4")
        (root / "list.txt").write_text("".join(f"file '{item}'\n" for item in parts), encoding="utf-8")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(root / "list.txt"), "-c", "copy", str(root / name)], check=True)
        return root / name

    def test_a_flat_stretch_between_two_scenes_is_found_and_a_video_without_one_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            found = blank_runs(self.make(root, "with.mp4", 0.1))
            self.assertEqual(1, len(found), found)
            self.assertAlmostEqual(1.0, found[0]["start"], delta=0.07)
            self.assertGreaterEqual(found[0]["seconds"], 0.09)
            self.assertEqual([], blank_runs(self.make(root, "without.mp4", 0)))


if __name__ == "__main__":
    unittest.main()
