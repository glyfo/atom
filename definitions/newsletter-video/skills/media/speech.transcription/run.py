"""Transcribe speech into timed subtitles."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_capabilities.atom_server import AtomClientError, remote_speech_transcription


def narration_text(document: dict) -> str:  # type: ignore[type-arg]
    return " ".join(str(part) for part in (document.get("opening", ""), *document.get("beats", []), document.get("closing", "")) if str(part).strip())


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Ask the connected Atom Server to transcribe speech and align subtitles."""
    video = input_path(request, "video")
    script = narration_text(json_object(input_path(request, "narrative")))
    language = str(json_object(input_path(request, "narrative")).get("language", "en"))
    try:
        remote = remote_speech_transcription(video, script, language)
    except AtomClientError as error:
        raise AtomSkillError(str(error)) from error
    subtitles = str(remote["subtitles_srt"])
    (workspace / "subtitles.srt").write_text(subtitles, encoding="utf-8")
    metadata = remote.get("metadata", {})
    alignment = metadata.get("alignment", {}) if isinstance(metadata, dict) else {}
    segments = int(metadata.get("segments", 0)) if isinstance(metadata, dict) else 0
    report = alignment if isinstance(alignment, dict) else {}
    if not report.get("total"):
        raise AtomSkillError("the narration could not be matched to the speech of the video")
    covered = report["matched"] / max(1, report["total"])
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "captions.alignment", "attributes": {
        "script_words": report["total"], "heard_as_written": report["matched"], "unmatched": "; ".join(f"{item['script']} <- {item['heard'] or 'nothing'}" for item in report["unmatched"][:8])}}]), encoding="utf-8")
    return {"outputs": {"subtitles": "subtitles.srt"}, "execution": remote.get("execution", {}), "verdicts": {"captions-match-audio": verdict(segments > 0 and covered >= 0.85, f"{report['matched']} of {report['total']} words heard as written; the subtitles use the script ("
                                                                                                                                    + ("; ".join(f"{item['script']} heard as {item['heard'] or 'nothing'}" for item in report["unmatched"][:4]) or "no difference") + ")")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
