import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from media_package import MediaPackageError, package_video


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools are required")
class MediaPackageTest(unittest.TestCase):
    def test_requires_human_review_and_creates_requested_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video = root / "final.mp4"
            subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=2", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True)
            review = root / "review"
            review.mkdir()
            report = {"result": "passed", "final_video_sampled": str(video), "final_video_sha256": hashlib.sha256(video.read_bytes()).hexdigest()}
            (review / "report.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(MediaPackageError, "requires --human-reviewed"):
                package_video(video, review, root / "package", human_reviewed=False)
            result = package_video(video, review, root / "package", human_reviewed=True, timestamp_seconds=.5, variants=["square"])
            self.assertTrue((root / "package/thumbnail.png").is_file())
            self.assertTrue((root / "package/video-square.mp4").is_file())
            self.assertTrue(Path(result["manifest"]).is_file())


if __name__ == "__main__":
    unittest.main()
