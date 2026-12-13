"""The Skills of the Lines that make the sound of a video: its narration, its soundtrack and the check of the mix.

The limits come from the profile (`format_rules.audio`) and fall back to the values below, which keep a mix from clipping and
from going quiet.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.speech import speak
from factory_adapters.media.atom_skill import AtomSkillError, input_path, produced_path
from factory_adapters.media.short_video import _ffmpeg, _json, _verdict, duration_of
from media_audio import MediaAudioError, _loudness, mix_audio

LIMITS = {"max_true_peak_dbtp": 0.0, "min_integrated_lufs": -30.0, "music_target_lufs": -24.0, "max_silence_seconds": 2.0, "max_tail_silence_seconds": 5.0, "plan_tolerance_seconds": 0.6}


def limits(request: Mapping[str, object]) -> dict[str, float]:
    try:
        profile = _json(input_path(request, "resolved-media-profile"))
    except AtomSkillError:
        return dict(LIMITS)
    audio = (profile.get("format_rules") or {}).get("audio") or {}  # type: ignore[union-attr]
    return {name: float(audio.get(name, default)) for name, default in LIMITS.items()}


def planned_seconds(request: Mapping[str, object]) -> float:
    plan = _json(input_path(request, "scene-plan"))
    try:
        return float(plan["duration_seconds"])  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError) as error:
        raise AtomSkillError(f"the scene plan has no duration: {error}") from error


def target_seconds(request: Mapping[str, object]) -> float:
    format_ = _json(input_path(request, "resolved-media-profile")).get("format")
    seconds = format_.get("target_duration_seconds") if isinstance(format_, dict) else None
    if not isinstance(seconds, (int, float)):
        raise AtomSkillError("the profile has no target duration")
    return float(seconds)


def _levels(path: Path) -> dict[str, object]:
    return dict(_loudness(path))


def _within(levels: Mapping[str, object], bound: Mapping[str, float]) -> tuple[bool, str]:
    peak, lufs = levels.get("true_peak_dbtp"), levels.get("integrated_lufs")
    if peak is None or lufs is None:
        return False, "loudness could not be measured"
    ok = float(peak) <= bound["max_true_peak_dbtp"] and float(lufs) >= bound["min_integrated_lufs"]  # type: ignore[arg-type]
    return ok, f"{float(lufs):.1f} LUFS, true peak {float(peak):.1f} dBTP"  # type: ignore[arg-type]


def _wav(source: Path, target: Path, *filters: str) -> None:
    arguments = ["-i", str(source), "-vn"]
    if filters:
        arguments += ["-af", ",".join(filters)]
    _ffmpeg(*arguments, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(target))


# --- voice.synthesis: narration.produce -------------------------------------------------------------------------------

def voice_synthesis(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    narrative = input_path(request, "narrative")
    language = str(_json(narrative).get("language", "en"))
    # The scenes were timed for the pace of the brand voice (145 words a minute unless the profile says another). The rate that the voice
    # model takes is not that pace, so the narration is spoken once, measured, and spoken again at the rate that gives the pace.
    voice = _json(input_path(request, "resolved-media-profile")).get("voice")
    pace = int(voice.get("pace_wpm", 145)) if isinstance(voice, dict) else 145
    document = _json(narrative)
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
    return {"outputs": {"voice-audio": "voice.wav"}, "verdicts": {"narration-matches-narrative": _verdict(0 < seconds <= target + limits(request)["plan_tolerance_seconds"], f"{seconds:.1f} s for a target of {target:.0f} s")}}


# --- silence.generation: soundtrack.silence ---------------------------------------------------------------------------

def silence_generation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    seconds = planned_seconds(request)
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", f"{seconds:.3f}", "-c:a", "pcm_s16le", str(workspace / "soundtrack.wav"))
    length = duration_of(workspace / "soundtrack.wav")
    return {"outputs": {"soundtrack": "soundtrack.wav"}, "verdicts": {"length-matches-plan": _verdict(abs(length - seconds) <= limits(request)["plan_tolerance_seconds"], f"{length:.2f} s for a plan of {seconds:.2f} s")}}


# --- narration.preparation: narration.accept; music.preparation: soundtrack.prepare ---------------------------------------

def narration_preparation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    _wav(input_path(request, "operator-narration"), workspace / "voice.wav")
    return {"outputs": {"voice-audio": "voice.wav"}, "verdicts": {}}


def music_preparation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    seconds, bound = planned_seconds(request), limits(request)
    music = workspace / "music.wav"
    _wav(input_path(request, "music-audio"), music, f"loudnorm=I={bound['music_target_lufs']}:TP=-3:LRA=11")
    fade = max(0.0, seconds - 0.8)
    _ffmpeg("-stream_loop", "-1", "-i", str(music), "-af", f"atrim=duration={seconds:.3f},afade=t=in:st=0:d=0.6,afade=t=out:st={fade:.3f}:d=0.8", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(workspace / "soundtrack.wav"))
    length, levels = duration_of(workspace / "soundtrack.wav"), _levels(workspace / "soundtrack.wav")
    lufs = levels.get("integrated_lufs")
    quiet = lufs is not None and float(lufs) <= -20.0  # type: ignore[arg-type]
    return {"outputs": {"soundtrack": "soundtrack.wav"}, "verdicts": {
        "length-matches-plan": _verdict(abs(length - seconds) <= bound["plan_tolerance_seconds"], f"{length:.2f} s for a plan of {seconds:.2f} s"),
        "level-within-limits": _verdict(quiet, f"music at {lufs} LUFS, under the narration at -16"),
    }}


# --- mix.evaluation: audio.mix; narration.evaluation: narration.accept -----------------------------------------------------------------

def _silences(path: Path, total: float, longest: float, longest_tail: float) -> list[dict[str, float]]:
    """The silences that nobody planned. One inside the video must be shorter than `longest`; the quiet at the very end may last up to
    `longest_tail`, because a closing scene often outlasts the narration."""
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", f"silencedetect=noise=-50dB:d={min(longest, longest_tail)}", "-f", "null", "-"], capture_output=True, text=True, check=False)
    starts = [float(value) for value in re.findall(r"silence_start: ([0-9.]+)", completed.stderr)]
    ends = [float(value) for value in re.findall(r"silence_end: ([0-9.]+)", completed.stderr)]
    found = []
    for index, start in enumerate(starts):
        end = ends[index] if index < len(ends) else total
        length = end - start
        at_tail = end >= total - 0.15
        if length > (longest_tail if at_tail else longest):
            found.append({"start": round(start, 2), "seconds": round(length, 2)})
    return found


def mix_evaluation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    bound = limits(request)
    video = produced_path(request, "video")
    total = duration_of(video)
    levels, silences = _levels(video), _silences(video, total, bound["max_silence_seconds"], bound["max_tail_silence_seconds"])
    within, detail = _within(levels, bound)
    report = {"status": "succeeded", "skill": "audio-evaluate", "result": "passed" if within and not silences else "failed", "audio": {"measured_levels": levels, "silences": silences, "limits": bound}, "video_duration_seconds": total}
    (workspace / "audio-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return {"outputs": {"audio-report": "audio-report.json"}, "verdicts": {"audio-within-limits": _verdict(within, detail), "no-unplanned-silence": _verdict(not silences, f"{len(silences)} silences that nobody planned (more than {bound['max_silence_seconds']} s inside, or {bound['max_tail_silence_seconds']} s at the end)")}}


def narration_evaluation(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    bound = limits(request)
    voice, seconds = produced_path(request, "voice-audio"), planned_seconds(request)
    within, detail = _within(_levels(voice), bound)
    length = duration_of(voice)
    return {"outputs": {}, "verdicts": {"narration-fits-plan": _verdict(length <= seconds + bound["plan_tolerance_seconds"], f"{length:.1f} s for a plan of {seconds:.1f} s"), "audio-within-limits": _verdict(within, detail)}}


# --- audio.mixing: audio.mix --------------------------------------------------------------------------------------------

def audio_mixing(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        mix_audio(input_path(request, "rendered-video"), input_path(request, "voice-audio"), workspace / "video.mp4", music=input_path(request, "soundtrack"), duration_policy="fit")
    except MediaAudioError as error:
        raise AtomSkillError(str(error)) from error
    return {"outputs": {"video": "video.mp4"}, "verdicts": {}}
