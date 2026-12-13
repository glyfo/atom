"""Local macOS text-to-speech for Factory narration."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class MediaTtsError(ValueError):
    """A local narration file could not be synthesized."""


def synthesize_narration(text: str, output: Path, *, voice: str | None = None, rate: int = 180) -> dict[str, object]:
    text = " ".join(text.split())
    if not text:
        raise MediaTtsError("Narration text is empty")
    if not 80 <= rate <= 300:
        raise MediaTtsError("Narration rate must be from 80 through 300 words per minute")
    say, ffmpeg = shutil.which("say"), shutil.which("ffmpeg")
    if not say:
        raise MediaTtsError("macOS say is required for local TTS")
    if not ffmpeg:
        raise MediaTtsError("ffmpeg is required to convert local TTS to WAV")
    output = output.expanduser().resolve()
    if output.suffix.lower() != ".wav":
        raise MediaTtsError("TTS output must use the .wav extension")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="atom-tts-") as temporary:
        aiff = Path(temporary) / "narration.aiff"
        command = [say, "-r", str(rate)]
        if voice:
            command.extend(["-v", voice])
        command.extend(["-o", str(aiff), text])
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode or not aiff.is_file() or aiff.stat().st_size == 0:
            raise MediaTtsError(f"say failed: {result.stderr.strip() or 'no diagnostic output'}")
        result = subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(aiff), "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(output)], capture_output=True, text=True, check=False)
        if result.returncode or not output.is_file() or output.stat().st_size == 0:
            raise MediaTtsError(f"ffmpeg could not write narration WAV: {result.stderr.strip() or 'no diagnostic output'}")
    return {"status": "succeeded", "skill": "voice-generate", "output": str(output), "voice": voice or "system-default", "rate": rate}
