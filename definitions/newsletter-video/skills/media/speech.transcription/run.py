"""Transcribe speech into timed subtitles."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Mapping

from atom_media.captions import align, cues, heard_words, srt
from atom_media.errors import MediaError
from atom_media.speech import narration_text, transcribe
from atom_media.tools import duration_of, json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Transcribe the speech of the video locally into timed SRT subtitles."""
    video = input_path(request, "video")
    audio = workspace / "speech.wav"
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError(f"the audio of the video could not be extracted: {completed.stderr.strip()[:500]}")
    try:
        spoken = transcribe(audio, workspace / "subtitles.srt")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    segments = len(spoken["segments"])  # type: ignore[arg-type]
    # The words of the subtitles are the words of the script; the recognizer only says when each one was spoken.
    script = narration_text(json_object(input_path(request, "narrative")))
    timed, report = align(script, heard_words(spoken["segments"]))  # type: ignore[arg-type]
    if not timed:
        raise AtomSkillError("the narration could not be matched to the speech of the video")
    (workspace / "subtitles.srt").write_text(srt(cues(timed, duration_of(video))), encoding="utf-8")
    covered = report["matched"] / max(1, report["total"])
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "captions.alignment", "attributes": {
        "script_words": report["total"], "heard_as_written": report["matched"], "unmatched": "; ".join(f"{item['script']} <- {item['heard'] or 'nothing'}" for item in report["unmatched"][:8])}}]), encoding="utf-8")
    return {"outputs": {"subtitles": "subtitles.srt"}, "verdicts": {"captions-match-audio": verdict(segments > 0 and covered >= 0.85, f"{report['matched']} of {report['total']} words heard as written; the subtitles use the script ("
                                                                                                                                    + ("; ".join(f"{item['script']} heard as {item['heard'] or 'nothing'}" for item in report["unmatched"][:4]) or "no difference") + ")")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
