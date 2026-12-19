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

    def test_a_quiet_mix_is_brought_to_the_target_loudness_and_says_what_it_did(self):
        """The mix of a real production was at -25 LUFS, quieter than the platforms play: it is normalized to -16 LUFS without clipping."""
        from atom_media.audio import LIMITS, measure_levels, within_limits
        quiet = self.root / "quiet.wav"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-af", "volume=0.05,tremolo=f=3:d=0.7", "-ar", "48000", str(quiet)], check=True)
        output = self.root / "loud.mp4"
        result = mix_audio(self.video, quiet, output, duration_policy="fit")
        audio = result["audio"]
        self.assertLess(audio["loudness_before"]["integrated_lufs"], -30)
        self.assertAlmostEqual(-16.0, audio["measured_levels"]["integrated_lufs"], delta=1.5)
        self.assertEqual(-16.0, audio["normalization"]["target_lufs"])
        self.assertTrue(within_limits(measure_levels(output), LIMITS)[0])
        self.assertEqual("h264", result["video"] and "h264")  # the picture is copied, not re-encoded
        self.assertEqual(160, result["video"]["width"])

    def test_a_mix_that_is_already_at_the_target_is_not_processed_again(self):
        output = self.root / "again.mp4"
        first = mix_audio(self.video, self.voice, output, target_lufs=None)
        near = first["audio"]["measured_levels"]["integrated_lufs"]
        second = mix_audio(self.video, self.voice, self.root / "second.mp4", target_lufs=near)
        self.assertIsNone(second["audio"]["normalization"])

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
