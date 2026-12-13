"""Generate or record narration that matches an approved narrative."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.speech import speak
from atom_media.tools import duration_of
from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_skill.media import limits
from atom_skill.media import target_seconds


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    narrative = input_path(request, "narrative")
    language = str(json_object(narrative).get("language", "en"))
    # The scenes were timed for the pace of the brand voice (145 words a minute unless the profile says another). The rate that the voice
    # model takes is not that pace, so the narration is spoken once, measured, and spoken again at the rate that gives the pace.
    voice = json_object(input_path(request, "resolved-media-profile")).get("voice")
    pace = int(voice.get("pace_wpm", 145)) if isinstance(voice, dict) else 145
    document = json_object(narrative)
    text = " ".join(str(part) for part in (document.get("opening", ""), *document.get("beats", []), document.get("closing", "")) if str(part).strip())  # type: ignore[union-attr]
    words, rate = len(text.split()), pace
    for attempt in range(2):
        try:
            speak(text, workspace / "voice.wav", language=language, rate=rate)
        except MediaError as error:
            raise AtomSkillError(str(error)) from error
        spoken = words / duration_of(workspace / "voice.wav") * 60
        if attempt == 0 and abs(spoken - pace) / pace > 0.04:
            rate = max(80, min(300, round(rate * pace / spoken)))
        else:
            break
    seconds, target = duration_of(workspace / "voice.wav"), target_seconds(request)
    return {"outputs": {"voice-audio": "voice.wav"}, "verdicts": {"narration-matches-narrative": verdict(0 < seconds <= target + limits(request)["plan_tolerance_seconds"], f"{seconds:.1f} s for a target of {target:.0f} s")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
