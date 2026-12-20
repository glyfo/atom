"""The same words are spoken and heard once per production, not once per Stage."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from atom_media import speech, speech_cache


class SpeechCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        patcher = mock.patch.dict(os.environ, {"ATOM_SPEECH_CACHE_DIR": str(self.root / "cache")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_same_text_and_rate_are_spoken_once(self) -> None:
        spoken: list[str] = []

        def synthesize(home, text, output, **keywords):  # type: ignore[no-untyped-def]
            spoken.append(text)
            output.write_bytes(b"RIFF....WAVE")
            return {"seconds": 1.0}

        with mock.patch.object(speech, "synthesize", side_effect=synthesize), mock.patch.object(speech, "models_status", return_value={"ready": True}):
            speech.speak("the model forgets", self.root / "a.wav", language="en", rate=145)
            report = speech.speak("the model forgets", self.root / "b.wav", language="en", rate=145)
            speech.speak("the model forgets", self.root / "c.wav", language="en", rate=150)  # another rate is another speech
        self.assertEqual(["the model forgets", "the model forgets"], spoken)
        self.assertEqual({"cache": "hit"}, report)
        self.assertEqual(b"RIFF....WAVE", (self.root / "b.wav").read_bytes())

    def test_the_same_audio_is_heard_once_and_another_audio_is_heard_again(self) -> None:
        heard: list[Path] = []

        def run(home, source, output, language=None):  # type: ignore[no-untyped-def]
            heard.append(source)
            output.write_text("1\n", encoding="utf-8")
            output.with_suffix(".json").write_text(json.dumps({"language": "en", "segments": [{"start": 0, "end": 1, "text": "hi", "words": []}]}), encoding="utf-8")

        first, second, other = self.root / "x.wav", self.root / "y.wav", self.root / "z.wav"
        first.write_bytes(b"same audio")
        second.write_bytes(b"same audio")  # another file, the same sound
        other.write_bytes(b"other audio")
        with mock.patch.object(speech, "run_transcription", side_effect=run):
            one = speech.transcribe(first, self.root / "one.srt")
            two = speech.transcribe(second, self.root / "two.srt")
            speech.transcribe(other, self.root / "three.srt")
        self.assertEqual([first, other], heard)
        self.assertEqual(one, two)
        self.assertTrue((self.root / "two.json").is_file())  # the words are beside the subtitles, as a call that heard would leave them

    def test_without_being_asked_nothing_is_kept(self) -> None:
        with mock.patch.dict(os.environ, {"ATOM_SPEECH_CACHE": "", "ATOM_SPEECH_CACHE_DIR": ""}):
            (self.root / "w.wav").write_bytes(b"x")
            speech_cache.keep_speech("k", self.root / "w.wav")
            self.assertFalse(speech_cache.take_speech("k", self.root / "out.wav"))


if __name__ == "__main__":
    unittest.main()
