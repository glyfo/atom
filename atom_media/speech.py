"""Speak a text and transcribe an audio with the local models, in this process.

These used to run as `atom skill voice-generate` and `atom skill audio-transcribe`, which started the whole command line for each call.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from atom_media import speech_cache
from atom_media.errors import MediaError
from atom_media.voice import VoiceRuntimeError, status as models_status, synthesize, transcribe as run_transcription


def client_home() -> Path:
    return Path(os.environ.get("ATOM_CLIENT_HOME", Path.home() / "Library" / "Application Support" / "Atom"))


def narration_text(document: dict) -> str:  # type: ignore[type-arg]
    """What the voice says: the opening, the beats and the closing of the narrative. The subtitles are made from the same text."""
    return " ".join(str(part) for part in (document.get("opening", ""), *document.get("beats", []), document.get("closing", "")) if str(part).strip())


def speak(text: str, output: Path, *, language: str = "en", rate: int = 180) -> dict[str, object]:
    """Write the speech of `text` to a WAV at `output` and return what the voice model reports."""
    key = speech_cache.speech_key(text, language, rate)
    if speech_cache.take_speech(key, output):  # the same words at the same rate were spoken before in this or another production
        return {"cache": "hit"}
    home = client_home()
    try:
        if not models_status(home)["ready"]:
            raise MediaError("The local voice models are not installed. Run `atom voice install` first.")
        report = synthesize(home, text, output, voice=None, language=language, rate=rate)
    except VoiceRuntimeError as error:
        raise MediaError(str(error)) from error
    speech_cache.keep_speech(key, output)
    return report


def transcribe(source: Path, output: Path) -> dict[str, object]:
    """Write timed subtitles (SRT) to `output` and the words with their times to its `.json`, and return the language and the segments."""
    key = speech_cache.audio_key(source) if not speech_cache.off() else ""
    heard = speech_cache.take_hearing(key, output) if key else None
    if heard is not None:  # the recognizer heard this very audio before
        return heard
    try:
        run_transcription(client_home(), source, output, language=None)
    except VoiceRuntimeError as error:
        raise MediaError(str(error)) from error
    if key:
        speech_cache.keep_hearing(key, output)
    return json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
