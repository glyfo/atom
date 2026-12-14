"""The executable Skills of the short-video Factory on the real local models and ffmpeg, from a script to a rendered video."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions
from atom_media.voice import status as voice_status

from tests.test_media_delivery import request
from tests.skills import skill
from atom_media.tools import duration_of, has_audio

ROOT = Path(__file__).resolve().parents[1]
DEFINITIONS = ROOT / "definitions" / "short-video"
HOME = Path.home() / "Library" / "Application Support" / "Atom"
PROFILE = {"schema": "1", "brand": {"background": "#102030", "text": "#FFFFFF", "accent": "#C0392B", "voice": "plain and direct"},
           "format": {"width": 360, "height": 640, "fps": 24, "max_overlay_characters": 40}}


def dimensions(path: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    width, height = out.split(",")
    return int(width), int(height)


def definition(artifact: str):
    return load_definitions(DEFINITIONS, "short-video", "short-video-production").artifacts.get(artifact) or load_definitions(DEFINITIONS, "short-video", "faceless-intake").artifacts[artifact]


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and voice_status(HOME)["ready"], "ffmpeg and the local voice models are needed")
class ShortVideoSkillsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        cls.profile = cls.root / "profile.json"
        cls.profile.write_text(json.dumps(PROFILE), encoding="utf-8")
        script = cls.root / "script.json"
        script.write_text(json.dumps({"language": "en", "hook": "Short videos win attention.", "lines": ["Start with the promise.", "Then say one thing at a time."]}), encoding="utf-8")
        cls.work = cls.root / "voice"
        cls.work.mkdir()
        cls.voice = skill("script.narration").handle(request(cls.work, {"video-script": script, "short-media-profile": cls.profile}), cls.work)
        cls.track = cls.work / "track"

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def workspace(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(exist_ok=True)
        return path

    def test_the_voice_track_has_audio_a_plain_picture_and_timed_lines(self) -> None:
        self.assertTrue(all(item["passed"] for item in self.voice["verdicts"].values()), self.voice)
        self.assertEqual([], contract_problems(definition("base-track"), self.track))
        manifest = json.loads((self.track / "manifest.json").read_text())
        self.assertEqual(3, len(manifest["lines"]))
        self.assertEqual((360, 640), dimensions(self.track / "picture.mp4"))
        self.assertAlmostEqual(manifest["duration_seconds"], duration_of(self.track / "audio.wav"), delta=0.2)

    def test_a_profile_without_a_format_is_refused(self) -> None:
        broken = self.root / "broken.json"
        broken.write_text(json.dumps({"brand": PROFILE["brand"], "format": {"width": 360}}), encoding="utf-8")
        with self.assertRaises(AtomSkillError):
            skill("script.narration").handle(request(self.workspace("broken"), {"video-script": self.root / "script.json", "short-media-profile": broken}), self.workspace("broken"))

    def make_recording(self) -> Path:
        recording = self.root / "recording.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(self.track / "picture.mp4"), "-i", str(self.track / "audio.wav"), "-c:v", "copy", "-c:a", "aac", "-shortest", str(recording)], check=True)
        return recording

    def test_a_recording_is_transcribed_cut_and_assembled_into_a_track(self) -> None:
        recording = self.make_recording()
        work = self.workspace("transcribe")
        transcribed = skill("recording.transcription").handle(request(work, {"source-recording": recording}), work)
        self.assertTrue(transcribed["verdicts"]["transcript-timed"]["passed"], transcribed)
        transcript = work / "transcript.json"
        segments = json.loads(transcript.read_text())["segments"]
        self.assertIn("attention", " ".join(item["text"].lower() for item in segments))
        plan = self.root / "plan.json"
        plan.write_text(json.dumps({"keep": [{"start": segments[0]["start"], "end": segments[0]["end"]}]}), encoding="utf-8")
        assemble = self.workspace("assemble")
        result = skill("track.assembly").handle(request(assemble, {"source-recording": recording, "transcript": transcript, "cut-plan": plan, "short-media-profile": self.profile}), assemble)
        self.assertTrue(all(item["passed"] for item in result["verdicts"].values()), result)
        track = assemble / "track"
        self.assertEqual([], contract_problems(definition("base-track"), track))
        self.assertAlmostEqual(segments[0]["end"] - segments[0]["start"], json.loads((track / "manifest.json").read_text())["duration_seconds"], delta=0.3)
        self.assertEqual((360, 640), dimensions(track / "picture.mp4"))
        late = self.root / "late.json"
        late.write_text(json.dumps({"keep": [{"start": 500, "end": 501}]}), encoding="utf-8")
        with self.assertRaises(AtomSkillError):
            skill("track.assembly").handle(request(assemble, {"source-recording": recording, "transcript": transcript, "cut-plan": late, "short-media-profile": self.profile}), assemble)

    def storyboard(self, overlay: str = "Attention first") -> Path:
        seconds = json.loads((self.track / "manifest.json").read_text())["duration_seconds"]
        middle = round(seconds / 2, 3)
        path = self.root / "storyboard.json"
        path.write_text(json.dumps({"scenes": [
            {"id": "s1", "start": 0, "end": middle, "overlays": [{"text": overlay, "position": "center"}]},
            {"id": "s2", "start": middle, "end": seconds, "overlays": [{"text": "One thing at a time", "position": "bottom"}]},
        ]}), encoding="utf-8")
        return path

    def test_the_storyboard_is_previewed_and_rendered_into_a_video_with_sound(self) -> None:
        storyboard = self.storyboard()
        preview_work = self.workspace("preview")
        preview = skill("overlay.rendering").handle(request(preview_work, {"short-storyboard": storyboard, "approved-base-track": self.track, "short-media-profile": self.profile}), preview_work)
        self.assertTrue(preview["verdicts"]["every-scene-has-a-still"]["passed"], preview)
        folder = preview_work / "preview"
        self.assertEqual([], contract_problems(definition("storyboard-preview"), folder))
        self.assertEqual(2, len(list(folder.glob("scene-*.png"))))
        render_work = self.workspace("render")
        rendered = skill("storyboard.rendering").handle(request(render_work, {"approved-short-storyboard": folder, "approved-base-track": self.track, "short-media-profile": self.profile}), render_work)
        self.assertTrue(all(item["passed"] for item in rendered["verdicts"].values()), rendered)
        video = render_work / "short-video.mp4"
        self.assertEqual((360, 640), dimensions(video))
        self.assertTrue(has_audio(video))

    def test_a_storyboard_with_a_gap_or_a_long_overlay_is_refused(self) -> None:
        work = self.workspace("refused")
        inputs = {"approved-base-track": self.track, "short-media-profile": self.profile}
        with self.assertRaises(AtomSkillError):
            skill("overlay.rendering").handle(request(work, {"short-storyboard": self.storyboard("x" * 41), **inputs}), work)
        seconds = json.loads((self.track / "manifest.json").read_text())["duration_seconds"]
        gap = self.root / "gap.json"
        gap.write_text(json.dumps({"scenes": [{"id": "s1", "start": 0, "end": 1, "overlays": []}, {"id": "s2", "start": 2, "end": seconds, "overlays": []}]}), encoding="utf-8")
        with self.assertRaises(AtomSkillError):
            skill("overlay.rendering").handle(request(work, {"short-storyboard": gap, **inputs}), work)


if __name__ == "__main__":
    unittest.main()
