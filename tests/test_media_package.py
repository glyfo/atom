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
            subtitles = root / "subtitles.srt"
            subtitles.write_text("1\n00:00:00,000 --> 00:00:01,000\nA caption\n", encoding="utf-8")
            package_dir = root / "package"
            package_dir.mkdir()
            (package_dir / "package.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(MediaPackageError, "requires --human-reviewed"):
                package_video(video, review, package_dir, human_reviewed=False, subtitles_path=subtitles)
            result = package_video(video, review, package_dir, human_reviewed=True, timestamp_seconds=.5, variants=["square"], subtitles_path=subtitles)
            self.assertTrue((root / "package/video.mp4").is_file())
            self.assertTrue((root / "package/poster.png").is_file())
            self.assertTrue((root / "package/subtitles.srt").is_file())
            self.assertTrue((root / "package/thumbnail.png").is_file())
            self.assertTrue((root / "package/video-square.mp4").is_file())
            self.assertTrue(Path(result["manifest"]).is_file())
            self.assertEqual("manifest.json", Path(result["manifest"]).name)
            self.assertFalse((package_dir / "package.json").exists())


if __name__ == "__main__":
    unittest.main()
