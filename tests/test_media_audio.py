import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from atom_media.audio_files import MediaAudioError, mix_audio


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools are required")
class MediaAudioTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.video = self.root / "silent.mp4"
        self.voice = self.root / "voice.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=160x90:r=30:d=2", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(self.video)], check=True)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "pcm_s16le", str(self.voice)], check=True)

    def tearDown(self):
        self.temporary.cleanup()

    def test_mixes_voice_and_preserves_video_stream(self):
        output = self.root / "final.mp4"
        result = mix_audio(self.video, self.voice, output)
        self.assertTrue(output.is_file())
        self.assertEqual(result["video"]["width"], 160)
        self.assertEqual(result["video"]["height"], 90)
        self.assertEqual(result["audio"]["codec"], "aac")
        self.assertIn("measured_levels", result["audio"])

    def test_duration_mismatch_requires_explicit_fit_policy(self):
        long_voice = self.root / "long.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:a", "pcm_s16le", str(long_voice)], check=True)
        with self.assertRaisesRegex(MediaAudioError, "differs from video"):
            mix_audio(self.video, long_voice, self.root / "rejected.mp4")
        result = mix_audio(self.video, long_voice, self.root / "fit.mp4", duration_policy="fit")
        self.assertEqual(result["audio"]["duration_policy"], "fit")


if __name__ == "__main__":
    unittest.main()
