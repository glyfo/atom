"""The master video, rendered from the approved timeline, its motion check, and its mix with the sound."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions
from atom_media.audio_files import mix_audio

from tests.media_support import DEFINITIONS, Pipeline, request, up_to_timeline
from tests.skills import skill


class MasterRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.pipeline = up_to_timeline(Pipeline(Path(cls._directory.name)))

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def test_the_timeline_is_rendered_checked_against_its_motion_plan_and_mixed_with_the_sound(self) -> None:
        files, snapshot = self.pipeline.files, load_definitions(DEFINITIONS, "newsletter-video", "master-render")
        work = self.pipeline.work("render")
        inputs = {name: files[name] for name in ("approved-timeline", "voice-audio", "resolved-media-profile")}
        rendered = skill("video.rendering").handle(request(work, inputs), work)
        self.assertTrue(all(item["passed"] for item in rendered["verdicts"].values()), rendered)
        video = work / rendered["outputs"]["rendered-video"]
        checked = skill("motion.evaluation").handle(request(work, inputs, {"rendered-video": video}), work)
        self.assertTrue(checked["verdicts"]["motion-consistent"]["passed"], checked)
        self.assertEqual([], contract_problems(snapshot.artifacts["motion-report"], work / checked["outputs"]["motion-report"]))
        silence = self.pipeline.work("silence")
        skill("silence.generation").handle(request(silence, {"scene-plan": files["scene-plan"], "resolved-media-profile": files["resolved-media-profile"]}), silence)
        mixing = self.pipeline.work("mix")
        mix_inputs = {"rendered-video": video, "voice-audio": files["voice-audio"], "soundtrack": silence / "soundtrack.wav", "resolved-media-profile": files["resolved-media-profile"]}
        def fake_remote_mix(video_path: Path, voice_path: Path, music_path: Path, output_path: Path) -> dict[str, object]:
            metadata = mix_audio(video_path, voice_path, output_path, music=music_path, duration_policy="fit")
            return {"execution": {"location": "test"}, "metadata": metadata}
        with patch.object(skill("audio.mixing"), "remote_audio_mix", side_effect=fake_remote_mix):
            mixed = skill("audio.mixing").handle(request(mixing, mix_inputs, outputs=("video", "audio-report")), mixing)
        report = skill("mix.evaluation").handle(request(mixing, mix_inputs, {"video": mixing / mixed["outputs"]["video"]}, outputs=("video", "audio-report")), mixing)
        self.assertTrue(all(item["passed"] for item in report["verdicts"].values()), report)


if __name__ == "__main__":
    unittest.main()
