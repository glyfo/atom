"""Install and invoke pinned, local CPU voice models."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv
from typing import Any, Callable


class VoiceRuntimeError(ValueError):
    """Voice models are unavailable or failed to run."""


SOURCE_DIR = Path(__file__).resolve().parents[1] / "voice"


def _paths(home: Path) -> dict[str, Path]:
    root = home / "voice"
    env = root / "venv"
    return {"root": root, "env": env, "python": env / "bin" / "python", "models": root / "models", "report": root / "install-report.json"}


def _manifest() -> dict[str, Any]:
    return json.loads((SOURCE_DIR / "models.json").read_text(encoding="utf-8"))


def _python310() -> str:
    candidates = [shutil.which(f"python3.{minor}") for minor in (10, 11, 12)] + [sys.executable]
    for candidate in candidates:
        if not candidate:
            continue
        result = subprocess.run([candidate, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"], capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip() in {"3.10", "3.11", "3.12"}:
            return candidate
    raise VoiceRuntimeError("Local voice models require Python 3.10, 3.11, or 3.12. Install one and retry `atom voice install`.")


def _run(command: list[str], *, input_text: str | None = None, timeout: int = 3600) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(command, input=input_text, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise VoiceRuntimeError(f"Could not run {Path(command[0]).name}: {error}") from error
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or "no diagnostic output"
        raise VoiceRuntimeError(f"{Path(command[0]).name} failed: {detail[-2500:]}")
    return result


def install(home: Path, progress: Callable[[str], None] = print) -> dict[str, Any]:
    paths = _paths(home)
    paths["root"].mkdir(parents=True, exist_ok=True)
    progress("Preparing the local voice environment…")
    if not paths["python"].is_file():
        _run([_python310(), "-m", "venv", str(paths["env"])], timeout=120)
    progress("Installing pinned CPU speech packages…")
    _run([str(paths["python"]), "-m", "pip", "install", "-r", str(SOURCE_DIR / "requirements.txt")], timeout=1800)
    paths["models"].mkdir(parents=True, exist_ok=True)
    progress("Downloading Kokoro narration and Whisper transcription models…")
    _run([str(paths["python"]), str(SOURCE_DIR / "download_models.py"), str(SOURCE_DIR / "models.json"), str(paths["models"])], timeout=3600)
    report = status(home)
    if not report["ready"]:
        raise VoiceRuntimeError("Voice setup finished but the required model files are incomplete")
    hashes = {}
    for name, relative_files in (("tts", ["kokoro-v1_0.pth", "voices/af_heart.pt", "voices/ef_dora.pt", "voices/em_alex.pt"]), ("transcription", ["model.bin"])):
        hashes[name] = {}
        for relative in relative_files:
            path = paths["models"] / name / relative
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            hashes[name][relative] = digest.hexdigest()
    record = {"schema": "atom.voice-install/v1", "ready": True, "models": report["models"], "packages": report["packages"], "sha256": hashes, "install_report": str(paths["report"])}
    paths["report"].write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def status(home: Path) -> dict[str, Any]:
    paths = _paths(home)
    manifest = _manifest()
    required = {
        "tts": ["config.json", "kokoro-v1_0.pth", "voices/af_heart.pt", "voices/ef_dora.pt", "voices/em_alex.pt"],
        "transcription": ["config.json", "model.bin", "tokenizer.json"],
    }
    files = {model: all((paths["models"] / model / file).is_file() for file in items) for model, items in required.items()}
    packages: dict[str, str] = {}
    if paths["python"].is_file():
        code = "import importlib.metadata as m,json; print(json.dumps({n:m.version(n) for n in ['torch','kokoro','faster-whisper']}))"
        result = subprocess.run([str(paths["python"]), "-c", code], capture_output=True, text=True)
        if result.returncode == 0:
            try:
                packages = json.loads(result.stdout)
            except json.JSONDecodeError:
                pass
    return {
        "ready": all(files.values()) and len(packages) == 3,
        "execution": "local CPU",
        "models": {name: {"id": model["id"], "revision": model["revision"], "license": model["license"], "ready": files[name]} for name, model in (("tts", manifest["models"]["tts"]), ("transcription", manifest["models"]["transcription"]))},
        "packages": packages,
        "install_report": str(paths["report"]) if paths["report"].is_file() else None,
        "install_command": "atom voice install",
    }


def _worker(home: Path, action: str, request: dict[str, object]) -> dict[str, Any]:
    paths = _paths(home)
    if not status(home)["ready"]:
        raise VoiceRuntimeError("Voice models are not installed. Run `atom voice install` first.")
    result = _run([str(paths["python"]), str(SOURCE_DIR / "worker.py"), action, "--models", str(paths["models"])], input_text=json.dumps(request), timeout=1800)
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise VoiceRuntimeError("Voice worker returned invalid JSON") from error
    return value


def synthesize(home: Path, text: str, output: Path, *, voice: str | None = None, language: str = "en", rate: int = 180) -> dict[str, object]:
    text = " ".join(text.split())
    if not text:
        raise VoiceRuntimeError("Narration text is empty")
    if not 80 <= rate <= 300:
        raise VoiceRuntimeError("Narration rate must be from 80 through 300 words per minute")
    selected = voice or {"en": "af_heart", "es": "ef_dora"}.get(language)
    if selected is None:
        raise VoiceRuntimeError("Language must be en or es")
    output = output.expanduser().resolve()
    if output.suffix.lower() != ".wav":
        raise VoiceRuntimeError("TTS output must use the .wav extension")
    result = _worker(home, "generate", {"text": text, "output": str(output), "voice": selected, "rate": rate})
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        output.unlink(missing_ok=True)
        raise VoiceRuntimeError("ffmpeg is required to format narration WAV")
    temporary = output.with_name(output.stem + ".48k.wav")
    _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(output), "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(temporary)], timeout=180)
    temporary.replace(output)
    result.update({"output": str(output), "sample_rate_hz": 48000, "rate_wpm": rate})
    return result


def transcribe(home: Path, source: Path, output: Path, *, language: str | None = None) -> dict[str, object]:
    source = source.expanduser().resolve()
    if not source.is_file() or source.stat().st_size == 0:
        raise VoiceRuntimeError(f"Audio input is missing or empty: {source}")
    if language not in (None, "en", "es"):
        raise VoiceRuntimeError("Language must be en, es, or omitted for automatic detection")
    result = _worker(home, "transcribe", {"input": str(source), "language": language})
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    def timestamp(seconds: float) -> str:
        total_ms = round(seconds * 1000)
        hours, remainder = divmod(total_ms, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds_ms, milliseconds = divmod(remainder, 1000)
        return f"{hours:02}:{minutes:02}:{seconds_ms:02},{milliseconds:03}"
    blocks = [f"{index}\n{timestamp(float(item['start']))} --> {timestamp(float(item['end']))}\n{item['text']}" for index, item in enumerate(result["segments"], 1)]
    output.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    evidence = output.with_suffix(".json")
    payload = {**result, "input": str(source), "output": str(output), "format": "srt", "segments": result["segments"]}
    evidence.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": "succeeded", "skill": "audio-transcribe", "output": str(output), "evidence": str(evidence), "language": result["language"], "segments": len(result["segments"])}
