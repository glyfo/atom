"""The Skills of the profile and sound Lines of the Media Factory, on the real models and ffmpeg."""

from __future__ import annotations

import json
import math
import struct
import wave
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions
from atom_media.voice import status as voice_status

from tests.media_support import DEFINITIONS, BRAND, profile_inputs, request, resolved_profile, tone, video
from tests.skills import skill
from atom_media.tools import duration_of
from atom_media.audio import measure_levels
from atom_media.errors import MediaError
from atom_media.music import render

HOME = Path.home() / "Library" / "Application Support" / "Atom"
NEEDS_FFMPEG = unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg is needed")


def artifact(line: str, name: str):  # type: ignore[no-untyped-def]
    return load_definitions(DEFINITIONS, "newsletter-video", line).artifacts[name]


def target_seconds_of(profile: Path) -> float:
    return float(json.loads(profile.read_text())["format"]["target_duration_seconds"])


class ProfileTests(unittest.TestCase):
    def test_four_profiles_become_the_one_profile_with_the_style_the_renderer_reads(self) -> None:
        with TemporaryDirectory() as directory:
            path = resolved_profile(Path(directory))
            self.assertEqual([], contract_problems(artifact("profile-resolution", "resolved-media-profile"), path))
            document = json.loads(path.read_text())
            self.assertEqual(1080, document["render_style"]["canvas"]["width"])
            self.assertEqual("test-brand", document["brand"]["id"])

    def test_a_profile_whose_id_is_not_its_name_or_a_brand_with_font_files_is_refused(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = profile_inputs(root / "a")
            work = root / "w"
            work.mkdir()
            (root / "brand-fonts.json").write_text(json.dumps({**BRAND, "typography": {"fonts": {"sans": {"family": "X", "file": "x.ttf"}}}}), encoding="utf-8")
            with self.assertRaises(AtomSkillError):
                skill("profile.resolution").handle(request(work, {**inputs, "brand-profile": root / "brand-fonts.json"}), work)
            broken = root / "format.json"
            broken.write_text(json.dumps({"id": "linkedin-vertical", "version": "1", "canvas": {"width": 720, "height": 1280, "fps": 30}}), encoding="utf-8")
            with self.assertRaises(AtomSkillError):
                skill("profile.resolution").handle(request(work, {**inputs, "format-profile": broken}), work)


@NEEDS_FFMPEG
class SoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        cls.profile = resolved_profile(cls.root)
        cls.plan = cls.root / "scene-plan.json"
        cls.plan.write_text(json.dumps({"duration_seconds": 6}), encoding="utf-8")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def work(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(exist_ok=True)
        return path

    def silent(self) -> Path:
        work = self.work("silence")
        skill("silence.generation").handle(request(work, {"scene-plan": self.plan, "resolved-media-profile": self.profile}), work)
        return work / "soundtrack.wav"

    def test_a_narration_that_is_too_quiet_is_not_accepted(self) -> None:
        work = self.work("quiet-voice")
        faint = tone(self.root / "faint.wav", 4, 220, 0.02)
        inputs = {"operator-narration": faint, "scene-plan": self.plan, "resolved-media-profile": self.profile}
        prepared = skill("narration.preparation").handle(request(work, inputs, outputs=("voice-audio",)), work)
        result = skill("narration.evaluation").handle(request(work, inputs, {"voice-audio": work / prepared["outputs"]["voice-audio"]}, outputs=("voice-audio",)), work)  # type: ignore[arg-type]
        self.assertFalse(result["verdicts"]["audio-within-limits"]["passed"])

    def test_silence_is_as_long_as_the_plan(self) -> None:
        work = self.work("silence")
        result = skill("silence.generation").handle(request(work, {"scene-plan": self.plan, "resolved-media-profile": self.profile}), work)
        self.assertTrue(result["verdicts"]["length-matches-plan"]["passed"], result)

    def test_an_original_ambient_bed_is_as_long_as_the_target_quiet_unclipped_and_dark(self) -> None:
        work = self.work("ambient")
        result = skill("music.generation").handle(request(work, {"resolved-media-profile": self.profile}, outputs=("soundtrack",)), work)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        self.assertEqual({"length-matches-target", "level-within-window", "true-peak-below-limit", "not-silent"}, set(result["verdicts"]))
        bed = work / "soundtrack.wav"
        self.assertAlmostEqual(target_seconds_of(self.profile) + 0.5, duration_of(bed), delta=0.1)
        levels = measure_levels(bed)
        self.assertAlmostEqual(-26.0, float(levels["integrated_lufs"]), delta=1.0)  # type: ignore[arg-type]
        self.assertLess(float(levels["true_peak_dbtp"]), -3.0)  # type: ignore[arg-type]
        self.assertEqual([], contract_problems(artifact("soundtrack-ambient", "soundtrack"), bed))

    def test_the_bed_is_deterministic_for_a_seed_and_differs_between_seeds(self) -> None:
        a, b, c = (self.root / name for name in ("a.wav", "b.wav", "c.wav"))
        render(a, 6, seed=3); render(b, 6, seed=3); render(c, 6, seed=4)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertNotEqual(a.read_bytes(), c.read_bytes())

    def test_the_bed_is_a_soft_pad_with_its_energy_low_and_fades_at_both_ends(self) -> None:
        path = self.root / "pad.wav"
        render(path, 8, seed=1)
        with wave.open(str(path)) as handle:
            self.assertEqual((48000, 2), (handle.getframerate(), handle.getnchannels()))
            samples = struct.unpack(f"<{handle.getnframes() * 2}h", handle.readframes(handle.getnframes()))
        mono = [(samples[i] + samples[i + 1]) / 65536 for i in range(0, len(samples), 2)]
        self.assertLess(max(abs(x) for x in mono), 0.5)
        rms = lambda part: (sum(x * x for x in part) / len(part)) ** 0.5  # noqa: E731
        self.assertLess(rms(mono[:2400]), rms(mono[96000:100000]) / 3)  # the first 50 ms are still fading in
        self.assertLess(rms(mono[-2400:]), rms(mono[96000:100000]) / 3)
        # nothing harsh: the energy above 2 kHz, found by differencing, is a tiny fraction of the whole
        edges = [mono[i + 1] - mono[i] for i in range(len(mono) - 1)]
        self.assertLess(rms(edges), 0.25 * rms(mono) * 2 * math.pi * 1000 / 48000 * 3)

    def test_a_bed_shorter_than_its_fades_is_refused(self) -> None:
        with self.assertRaises(MediaError):
            render(self.root / "short.wav", 3)

    def test_music_is_trimmed_to_the_plan_and_kept_under_the_narration(self) -> None:
        work = self.work("music")
        music = tone(self.root / "music.wav", 2, 330, 0.9)
        result = skill("music.preparation").handle(request(work, {"music-audio": music, "scene-plan": self.plan, "resolved-media-profile": self.profile}, outputs=("soundtrack",)), work)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        self.assertAlmostEqual(6, duration_of(work / "soundtrack.wav"), delta=0.2)

    def test_a_narration_that_a_person_recorded_is_taken_when_it_fits_the_plan_and_the_limits(self) -> None:
        recording = tone(self.root / "voice-in.wav", 4, 220, 0.8)
        work = self.work("accept")
        inputs = {"operator-narration": recording, "scene-plan": self.plan, "resolved-media-profile": self.profile}
        prepared = skill("narration.preparation").handle(request(work, inputs, outputs=("voice-audio",)), work)
        result = skill("narration.evaluation").handle(request(work, inputs, {"voice-audio": work / prepared["outputs"]["voice-audio"]}, outputs=("voice-audio",)), work)  # type: ignore[arg-type]
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)

    def test_a_narration_longer_than_the_plan_is_not_accepted(self) -> None:
        long = tone(self.root / "long.wav", 9, 220, 0.8)
        work = self.work("long")
        inputs = {"operator-narration": long, "scene-plan": self.plan, "resolved-media-profile": self.profile}
        prepared = skill("narration.preparation").handle(request(work, inputs, outputs=("voice-audio",)), work)
        result = skill("narration.evaluation").handle(request(work, inputs, {"voice-audio": work / prepared["outputs"]["voice-audio"]}, outputs=("voice-audio",)), work)  # type: ignore[arg-type]
        self.assertFalse(result["verdicts"]["narration-fits-plan"]["passed"])

    def test_the_mix_has_the_picture_and_the_sound_and_its_report_says_whether_the_levels_hold(self) -> None:
        work = self.work("mix")
        picture = video(self.root / "picture.mp4", 6, audio=False)
        voice = tone(self.root / "narration.wav", 5, 220, 0.8)
        silence = self.silent()
        inputs = {"rendered-video": picture, "voice-audio": voice, "soundtrack": silence, "resolved-media-profile": self.profile}
        mixed = skill("audio.mixing").handle(request(work, inputs, outputs=("video", "audio-report")), work)
        report = skill("mix.evaluation").handle(request(work, inputs, {"video": work / mixed["outputs"]["video"]}, outputs=("video", "audio-report")), work)  # type: ignore[arg-type]
        self.assertEqual({"audio-within-limits", "no-unplanned-silence"}, set(report["verdicts"]))
        self.assertEqual([], contract_problems(artifact("master-render", "audio-report"), work / "audio-report.json"))

    def test_a_quiet_ending_shorter_than_the_limit_is_not_a_silence_nobody_planned(self) -> None:
        work = self.work("tail")
        picture = video(self.root / "picture3.mp4", 6, audio=False)
        silent = self.silent()
        voice = tone(self.root / "tail-voice.wav", 3, 220, 0.8)
        inputs = {"rendered-video": picture, "voice-audio": voice, "soundtrack": silent, "resolved-media-profile": self.profile}
        mixed = skill("audio.mixing").handle(request(work, inputs, outputs=("video", "audio-report")), work)
        report = skill("mix.evaluation").handle(request(work, inputs, {"video": work / mixed["outputs"]["video"]}, outputs=("video", "audio-report")), work)  # type: ignore[arg-type]
        self.assertTrue(report["verdicts"]["no-unplanned-silence"]["passed"], report)

    def test_a_mix_with_a_long_silence_is_not_accepted(self) -> None:
        work = self.work("quiet")
        picture = video(self.root / "picture2.mp4", 9, audio=False)
        silent = self.silent()
        voice = tone(self.root / "short-voice.wav", 1, 220, 0.8)
        inputs = {"rendered-video": picture, "voice-audio": voice, "soundtrack": silent, "resolved-media-profile": self.profile}
        mixed = skill("audio.mixing").handle(request(work, inputs, outputs=("video", "audio-report")), work)
        report = skill("mix.evaluation").handle(request(work, inputs, {"video": work / mixed["outputs"]["video"]}, outputs=("video", "audio-report")), work)  # type: ignore[arg-type]
        self.assertFalse(report["verdicts"]["no-unplanned-silence"]["passed"])


@NEEDS_FFMPEG
@unittest.skipUnless(voice_status(HOME)["ready"], "the local voice models are needed")
class VoiceTests(unittest.TestCase):
    def test_a_narrative_is_spoken_in_the_planned_time(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            profile, work = resolved_profile(root), root / "w"
            work.mkdir()
            narrative = root / "narrative.json"
            narrative.write_text(json.dumps({"opening": "Small shops try to say everything.", "beats": ["One idea is easier to follow."], "closing": "Pick one."}), encoding="utf-8")
            result = skill("voice.synthesis").handle(request(work, {"narrative": narrative, "approved-treatment": narrative, "resolved-media-profile": profile}), work)
            self.assertTrue(result["verdicts"]["narration-matches-narrative"]["passed"], result)


if __name__ == "__main__":
    unittest.main()
