"""Scene durations that come from the voice, not from a word count.

The scenes of a first plan were timed by their share of the words, and the voice pauses and speeds up as it likes: the sentence of a scene began up to 3.4 s
before the picture changed. Here the narration is spoken the way the voice step will speak it (same text, same pace calibration), heard again, and every scene
starts where the first word of its sentence is spoken, a little early so the picture is already there when the idea begins.

The voice model is deterministic in length (the same text and rate give the same duration to the sample) and its audio differs only by noise; the recognizer put
the same word at the same place within 0.06 s on two runs. The respelling of acronyms (`heal`) is not done here: it changes a few words, not the boundaries
of the sentences."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from atom_media.captions import align, heard_words
from atom_skill.errors import AtomSkillError
from atom_media.speech import narration_text

LEAD_SECONDS = 0.2
MINIMUM_SCENE_SECONDS = 2.5
DISABLE_VARIABLE = "ATOM_VOICE_TIMING"  # set to "off" to plan with the estimate (the tests do, so they never need the voice models)

Speak = Callable[..., Any]
Transcribe = Callable[[Path, Path], Mapping[str, Any]]


class VoiceTimingError(ValueError):
    """The voice cannot give the scenes their time: the plan keeps its estimate."""


class NarrationTooLong(ValueError):
    """The voice runs past the target: no plan can hold it."""


def enabled() -> bool:
    return os.environ.get(DISABLE_VARIABLE, "").strip().lower() not in {"off", "0", "false", "no"}


def sentences(narrative: Mapping[str, Any]) -> list[str]:
    """The parts that the voice says, in order: the opening, every beat and the closing (empty ones are not said)."""
    parts = (narrative.get("opening", ""), *narrative.get("beats", []), narrative.get("closing", ""))  # type: ignore[misc]
    return [str(part) for part in parts if str(part).strip()]


def first_words(narrative: Mapping[str, Any], timed: Sequence[Mapping[str, Any]]) -> list[float]:
    """The second at which the first word of every part is spoken."""
    found, index = [], 0
    for part in sentences(narrative):
        if index >= len(timed):
            raise VoiceTimingError("the recognizer heard fewer words than the narration has")
        found.append(float(timed[index]["start"]))
        index += len(part.split())
    return found


def durations(starts: Sequence[float], spoken_end: float, target: float, *, lead: float = LEAD_SECONDS, minimum: float = MINIMUM_SCENE_SECONDS) -> list[float]:
    """The duration of every scene from the second of the first word of each one (the hook is the first, the closing the last).

    The hook begins at 0 and the other scenes `lead` seconds before their first word, never closer than `minimum` to the scene before. The last scene takes what
    is left, silence at the tail included. The sum is the target."""
    if spoken_end > target + 0.25:
        raise NarrationTooLong(f"the voice speaks for {spoken_end:.1f} s and the video lasts {target:.0f} s: shorten the narration")
    begins = [0.0]
    for start in starts[1:]:
        begins.append(max(start - lead, begins[-1] + minimum))
    if target - begins[-1] < minimum:
        raise VoiceTimingError(f"the voice leaves {target - begins[-1]:.1f} s for the last scene")
    begins.append(target)
    return [round(end - begin, 3) for begin, end in zip(begins, begins[1:])]


def calibrated_speech(text: str, output: Path, *, language: str, pace: int, speak: Speak, length: Callable[[Path], float]) -> int:
    """Speak `text` at the rate that gives `pace` words a minute, the way the voice step does. Returns the rate."""
    words, rate = len(text.split()), pace
    for attempt in range(2):
        speak(text, output, language=language, rate=rate)
        spoken = words / length(output) * 60
        if attempt == 0 and abs(spoken - pace) / pace > 0.04:
            rate = max(80, min(300, round(rate * pace / spoken)))
        else:
            break
    return rate


def voice_durations(narrative: Mapping[str, Any], workspace: Path, *, target: float, pace: int, speak: Speak, transcribe: Transcribe, length: Callable[[Path], float]) -> tuple[list[float], dict[str, Any]]:
    """Durations of the scenes (hook, one per beat, closing) from the voice, and a report of what was measured."""
    text = narration_text(dict(narrative))
    wav = workspace / "timing-voice.wav"
    rate = calibrated_speech(text, wav, language=str(narrative.get("language", "en")), pace=pace, speak=speak, length=length)
    segments = transcribe(wav, workspace / "timing-heard.srt")["segments"]
    timed, report = align(text, heard_words(segments))  # type: ignore[arg-type]
    if not timed or report["matched"] < 0.5 * report["total"]:
        raise VoiceTimingError(f"the recognizer matched {report['matched']} of {report['total']} words")
    starts = first_words(narrative, timed)
    result = durations(starts, float(timed[-1]["end"]), target)
    return result, {"source": "voice", "rate": rate, "first_words": [round(item, 2) for item in starts], "spoken_seconds": round(float(timed[-1]["end"]), 2), "words_matched": f"{report['matched']}/{report['total']}"}


def spoken_seconds(narrations: Sequence[str], workspace: Path, *, language: str = "en", pace: int = 145, speak: Speak | None = None, transcribe: Transcribe | None = None, length: Callable[[Path], float] | None = None) -> list[float] | None:
    """The seconds that the voice takes for each narration, from the voice itself (the estimate of words and figures is only a guess). None when the voice cannot be used."""
    if not enabled() or not narrations:
        return None
    if speak is None or transcribe is None or length is None:
        from atom_media.speech import speak as speak_text, transcribe as transcribe_audio
        from atom_media.tools import duration_of
        speak, transcribe, length = speak or speak_text, transcribe or transcribe_audio, length or duration_of
    narrative = {"language": language, "opening": "", "beats": [str(item) for item in narrations], "closing": ""}
    try:
        text = narration_text(narrative)
        wav = workspace / "check-voice.wav"
        calibrated_speech(text, wav, language=language, pace=pace, speak=speak, length=length)
        timed, report = align(text, heard_words(transcribe(wav, workspace / "check-heard.srt")["segments"]))  # type: ignore[arg-type]
        if not timed or report["matched"] < 0.5 * report["total"]:
            return None
        starts = first_words(narrative, timed)
    except (AtomSkillError, VoiceTimingError, OSError, KeyError):
        return None
    ends = [*starts[1:], float(timed[-1]["end"])]
    return [round(end - start, 2) for start, end in zip(starts, ends)]


def apply(scenes: list[dict[str, Any]], seconds: Sequence[float]) -> None:
    """Set the duration of the scenes of the timeline (hook, content scenes in order, cta)."""
    if len(scenes) != len(seconds):
        raise VoiceTimingError(f"{len(scenes)} scenes for {len(seconds)} spoken parts")
    for scene, value in zip(scenes, seconds):
        scene["duration_seconds"] = value


def retime(timeline: dict[str, Any], narrative: Mapping[str, Any], workspace: Path, *, target: float, pace: int, speak: Speak | None = None, transcribe: Transcribe | None = None, length: Callable[[Path], float] | None = None) -> dict[str, Any]:
    """Give the scenes of `timeline` (the content of `scene.json`) the time of the voice. Returns a note on how the time was found.

    The estimate stays, with the reason in the note, when the voice cannot be used: no narrative, other number of parts than scenes, models absent or failing.
    A narration that runs past the target raises `NarrationTooLong`."""
    scenes = timeline.get("scenes")
    if not isinstance(scenes, list) or not narrative:
        return {"source": "estimate", "reason": "no narrative to speak"}
    if not enabled():
        return {"source": "estimate", "reason": f"{DISABLE_VARIABLE}=off"}
    if len(sentences(narrative)) != len(scenes):
        return {"source": "estimate", "reason": f"{len(sentences(narrative))} spoken parts for {len(scenes)} scenes"}
    if speak is None or transcribe is None or length is None:
        from atom_media.speech import speak as speak_text, transcribe as transcribe_audio
        from atom_media.tools import duration_of
        speak, transcribe, length = speak or speak_text, transcribe or transcribe_audio, length or duration_of
    try:
        seconds, note = voice_durations(narrative, workspace, target=target, pace=pace, speak=speak, transcribe=transcribe, length=length)
        apply(scenes, seconds)
    except (AtomSkillError, VoiceTimingError, OSError, KeyError) as error:
        return {"source": "estimate", "reason": str(error)}
    return note
