import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from atom_media.packaging import MediaPackageError, package_video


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

    def make(self, root: Path, bound_to: str | None = "digest", sampled_at: str | None = None):
        video = root / "final.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=2", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)], check=True)
        review = root / "review"
        review.mkdir()
        report = {"result": "passed", "final_video_sampled": sampled_at or str(video)}
        if bound_to == "digest":
            report["final_video_sha256"] = hashlib.sha256(video.read_bytes()).hexdigest()
        (review / "report.json").write_text(json.dumps(report))
        subtitles = root / "subtitles.srt"
        subtitles.write_text("1\n00:00:00,000 --> 00:00:01,000\nA caption\n", encoding="utf-8")
        return video, review, subtitles

    def test_the_review_is_bound_to_the_content_of_the_video_and_not_to_its_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video, review, subtitles = self.make(root, sampled_at="/where/the/video/was/when/it/was/sampled.mp4")
            moved = root / "kept" / "by" / "reference"
            moved.mkdir(parents=True)
            shutil.copy2(video, moved / "video.mp4")
            result = package_video(moved / "video.mp4", review, root / "package", human_reviewed=True, subtitles_path=subtitles)
            self.assertTrue(Path(result["manifest"]).is_file())

    def test_a_video_that_changed_after_the_review_or_a_review_without_a_digest_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video, review, subtitles = self.make(root)
            with video.open("ab") as handle:
                handle.write(b"x")
            with self.assertRaisesRegex(MediaPackageError, "Video changed after scene review"):
                package_video(video, review, root / "package", human_reviewed=True, subtitles_path=subtitles)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            video, review, subtitles = self.make(root, bound_to=None)
            with self.assertRaisesRegex(MediaPackageError, "must sample this exact final video"):
                package_video(video, review, root / "package", human_reviewed=True, subtitles_path=subtitles)


if __name__ == "__main__":
    unittest.main()
