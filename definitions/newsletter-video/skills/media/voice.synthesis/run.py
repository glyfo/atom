"""Generate or record narration that matches an approved narrative."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import limits
from atom_skill.media import target_seconds
from atom_capabilities.atom_server import AtomClientError, remote_voice_synthesis


def narration_text(document: dict) -> str:  # type: ignore[type-arg]
    return " ".join(str(part) for part in (document.get("opening", ""), *document.get("beats", []), document.get("closing", "")) if str(part).strip())


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    narrative = input_path(request, "narrative")
    language = str(json_object(narrative).get("language", "en"))
    # The Windows Kokoro worker measures and corrects its pace before returning the WAV.
    voice = json_object(input_path(request, "resolved-media-profile")).get("voice")
    pace = int(voice.get("pace_wpm", 145)) if isinstance(voice, dict) else 145
    document = json_object(narrative)
    text = narration_text(document)  # type: ignore[arg-type]
    rate = pace
    try:
        remote = remote_voice_synthesis(text, language, rate, target_seconds(request), workspace / "voice.wav")
    except AtomClientError as error:
        raise AtomSkillError(str(error)) from error
    metadata = remote.get("metadata", {})
    pronunciation = metadata.get("pronunciation", {}) if isinstance(metadata, dict) else {}
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "narration.pronunciation", "attributes": {key: (", ".join(value) if isinstance(value, list) else value) for key, value in pronunciation.items() if value is not None}}]), encoding="utf-8")
    seconds = float(metadata.get("duration_seconds", 0)) if isinstance(metadata, dict) else 0
    target = target_seconds(request)
    return {"outputs": {"voice-audio": "voice.wav"}, "execution": remote.get("execution", {}), "verdicts": {"narration-matches-narrative": verdict(0 < seconds <= target + limits(request)["plan_tolerance_seconds"], f"{seconds:.1f} s for a target of {target:.0f} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
