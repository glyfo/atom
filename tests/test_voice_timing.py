"""The scenes change when the voice changes idea."""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atom_media import voice_timing
from atom_media.errors import MediaError
from atom_media.speech import narration_text

NARRATIVE = {"language": "en", "opening": "One two three.", "beats": ["Four five six seven.", "Eight nine ten."], "closing": "Eleven twelve."}


def fake_transcribe(pauses: dict[int, float], step: float = 0.5):
    """A recognizer that hears every word of the narration, with a pause before the word numbers in `pauses`."""
    def run(source: Path, output: Path) -> dict:
        words, cursor = [], 0.0
        for index, word in enumerate(narration_text(NARRATIVE).split()):
            cursor += pauses.get(index, 0.0)
            words.append({"word": word, "start": cursor, "end": cursor + step - 0.05})
            cursor += step
        return {"segments": [{"start": 0.0, "end": cursor, "text": "", "words": words}]}
    return run


def scenes() -> dict:
    return {"scenes": [{"id": name, "duration_seconds": 1.0} for name in ("hook", "s1", "s2", "cta")]}


class VoiceTimingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, True)
        patcher = mock.patch.dict(os.environ, {voice_timing.DISABLE_VARIABLE: "on"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def retime(self, timeline: dict, pauses: dict[int, float], target: float = 12.0, **extra) -> dict:
        speak = mock.Mock()
        return voice_timing.retime(timeline, NARRATIVE, self.directory, target=target, pace=145, speak=speak, transcribe=fake_transcribe(pauses), length=lambda path: 6.0, **extra)

    def test_a_scene_starts_a_little_before_the_first_word_of_its_sentence(self) -> None:
        timeline = scenes()
        note = self.retime(timeline, {3: 2.0, 7: 0.5})  # words are 0.5 s apart; a pause of 2 s before "Four" and 0.5 s before "Eight"
        self.assertEqual("voice", note["source"])
        starts = [0.0]
        for scene in timeline["scenes"]:
            starts.append(starts[-1] + scene["duration_seconds"])
        self.assertAlmostEqual(1.5 + 2.0 - 0.2, starts[1], places=3)  # "Four" is the fourth word, spoken at 1.5 s plus the pause
        self.assertAlmostEqual(3.5 + 2.5 - 0.2, starts[2], places=3)
        self.assertAlmostEqual(12.0, starts[-1], places=3)  # the sum is the target

    def test_the_seconds_of_each_narration_come_from_the_voice(self) -> None:
        seconds = voice_timing.spoken_seconds(NARRATIVE["beats"], self.directory, speak=mock.Mock(), transcribe=self._transcribe_beats(), length=lambda path: 6.0)
        self.assertEqual([2.0, 1.45], seconds)  # the second beat starts at the fifth word (2.0 s) and the voice ends at 3.45 s

    def _transcribe_beats(self):
        def run(source: Path, output: Path) -> dict:
            words = [{"word": word, "start": index * 0.5, "end": index * 0.5 + 0.45} for index, word in enumerate(narration_text({"beats": NARRATIVE["beats"]}).split())]
            return {"segments": [{"start": 0.0, "end": 3.5, "text": "", "words": words}]}
        return run

    def test_without_the_voice_there_are_no_seconds_to_give(self) -> None:
        with mock.patch.dict(os.environ, {voice_timing.DISABLE_VARIABLE: "off"}):
            self.assertIsNone(voice_timing.spoken_seconds(["One two."], self.directory))

    def test_the_last_scene_takes_the_silence_at_the_tail(self) -> None:
        timeline = scenes()
        self.retime(timeline, {}, target=20.0)
        self.assertAlmostEqual(20.0, sum(scene["duration_seconds"] for scene in timeline["scenes"]), places=3)
        self.assertGreater(timeline["scenes"][-1]["duration_seconds"], 10)

    def test_a_scene_is_never_shorter_than_the_minimum(self) -> None:
        starts = [0.0, 1.0, 1.5, 6.0]
        found = voice_timing.durations(starts, 7.0, 10.0)
        self.assertTrue(all(value >= voice_timing.MINIMUM_SCENE_SECONDS - 1e-9 for value in found), found)
        self.assertAlmostEqual(10.0, sum(found), places=3)

    def test_a_narration_longer_than_the_target_is_refused_with_a_clear_message(self) -> None:
        with self.assertRaisesRegex(voice_timing.NarrationTooLong, "shorten the narration"):
            self.retime(scenes(), {}, target=4.0)

    def test_without_the_voice_models_the_estimate_stays_and_says_why(self) -> None:
        timeline = scenes()
        failing = mock.Mock(side_effect=MediaError("The local voice models are not installed."))
        note = voice_timing.retime(timeline, NARRATIVE, self.directory, target=12.0, pace=145, speak=failing, transcribe=fake_transcribe({}), length=lambda path: 6.0)
        self.assertEqual("estimate", note["source"])
        self.assertIn("not installed", note["reason"])
        self.assertEqual([1.0] * 4, [scene["duration_seconds"] for scene in timeline["scenes"]])

    def test_parts_and_scenes_that_do_not_match_keep_the_estimate(self) -> None:
        timeline = {"scenes": scenes()["scenes"][:3]}
        self.assertEqual("estimate", self.retime(timeline, {})["source"])

    def test_the_pace_is_calibrated_like_the_voice_step_does(self) -> None:
        calls = []
        lengths = iter([8.0, 6.0])
        voice_timing.calibrated_speech("a b c d e f g h i j k l", self.directory / "x.wav", language="en", pace=145, speak=lambda text, out, **kw: calls.append(kw["rate"]), length=lambda path: next(lengths))
        self.assertEqual([145, 234], calls)  # 90 wpm was heard: the rate rises to the one that gives 145


@unittest.skipUnless(os.environ.get("ATOM_VOICE_TESTS") == "1", "set ATOM_VOICE_TESTS=1 to run with the local voice models")
class VoiceTimingModelsTest(unittest.TestCase):
    def test_the_real_voice_starts_every_scene_at_its_sentence(self) -> None:
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {voice_timing.DISABLE_VARIABLE: "on"}):
            timeline = scenes()
            note = voice_timing.retime(timeline, NARRATIVE, Path(directory), target=12, pace=145)
            self.assertEqual("voice", note["source"], note)
            self.assertAlmostEqual(12.0, sum(scene["duration_seconds"] for scene in timeline["scenes"]), places=2)


if __name__ == "__main__":
    unittest.main()
