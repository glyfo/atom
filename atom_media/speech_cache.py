"""The same words are spoken and heard several times in one production; the second time costs nothing.

The narration is spoken to time the scenes (storyboard.plan), spoken again to be the voice of the video (narration.produce), and listened to by the recognizer in both; the
mixed audio is transcribed by the subtitles and again by the captions. The voice model gives the same durations for the same text and rate, and the recognizer the same words
for the same audio, so the result of each call is kept under the hash of what was asked, and the next call takes it.

Like the picture cache it works only when it is asked for (ATOM_SPEECH_CACHE=on, or a folder in ATOM_SPEECH_CACHE_DIR), so that the tests never share a voice."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
from pathlib import Path


def off() -> bool:
    return os.environ.get("ATOM_SPEECH_CACHE", "").lower() != "on" and not os.environ.get("ATOM_SPEECH_CACHE_DIR")


def directory() -> Path:
    return Path(os.environ.get("ATOM_SPEECH_CACHE_DIR") or Path.home() / ".cache" / "atom" / "speech")


def _salt() -> str:
    """What changes the voice or the recognizer: the code of their worker."""
    worker = Path(__file__).resolve().parents[1] / "voice" / "worker.py"
    try:
        return hashlib.sha256(worker.read_bytes()).hexdigest()[:12]
    except OSError:
        return "no-worker"


def speech_key(text: str, language: str, rate: int) -> str:
    return hashlib.sha256(json.dumps(["speak", text, language, rate, _salt()]).encode("utf-8")).hexdigest()[:32]


def audio_key(source: Path) -> str:
    digest = hashlib.sha256()
    with source.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return hashlib.sha256(json.dumps(["hear", digest.hexdigest(), _salt()]).encode("utf-8")).hexdigest()[:32]


def take_speech(key: str, output: Path) -> bool:
    if off():
        return False
    found = directory() / f"{key}.wav"
    if not found.is_file() or found.stat().st_size == 0:
        return False
    shutil.copyfile(found, output)
    return True


def keep_speech(key: str, output: Path) -> None:
    if off() or not output.is_file():
        return
    directory().mkdir(parents=True, exist_ok=True)
    partial = directory() / f"{key}.{os.getpid()}.{threading.get_ident()}.partial"
    try:
        shutil.copyfile(output, partial)
        partial.replace(directory() / f"{key}.wav")
    except OSError:
        partial.unlink(missing_ok=True)  # the cache never fails a Stage


def take_hearing(key: str, output: Path) -> dict[str, object] | None:
    """The transcription of an audio heard before: the SRT is written at `output` and the words beside it, and the words are returned."""
    if off():
        return None
    srt, words = directory() / f"{key}.srt", directory() / f"{key}.json"
    if not srt.is_file() or not words.is_file():
        return None
    shutil.copyfile(srt, output)
    shutil.copyfile(words, output.with_suffix(".json"))
    return json.loads(words.read_text(encoding="utf-8"))


def keep_hearing(key: str, output: Path) -> None:
    if off() or not output.is_file() or not output.with_suffix(".json").is_file():
        return
    directory().mkdir(parents=True, exist_ok=True)
    shutil.copyfile(output, directory() / f"{key}.srt")
    shutil.copyfile(output.with_suffix(".json"), directory() / f"{key}.json")
