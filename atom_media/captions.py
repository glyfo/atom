"""Subtitles that say what the script says, timed by what the voice did.

The subtitles of the first productions were whatever the speech recognizer heard: it heard "NA and DA" for NANDA, and that went to the video. The words of the
narration are known, so they are the words of the subtitles; the recognizer only says when each one was spoken. A script word that the recognizer did not
hear, or heard as another word, takes the time of the words that were heard in its place."""
from __future__ import annotations

import difflib
import re
from typing import Any, Sequence

MAX_CUE_WORDS = 7
MAX_CUE_SECONDS = 3.4


def _normal(word: str) -> str:
    return re.sub(r"[^0-9a-z]", "", word.lower())


def heard_words(segments: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The words that the recognizer heard, with their times. A segment without word times gives its words the time of the segment, evenly."""
    found: list[dict[str, Any]] = []
    for segment in segments:
        words = segment.get("words")
        if words:
            found.extend({"word": str(item["word"]).strip(), "start": float(item["start"]), "end": float(item["end"])} for item in words if str(item["word"]).strip())
            continue
        parts = str(segment.get("text", "")).split()
        if not parts:
            continue
        start, end = float(segment["start"]), float(segment["end"])
        step = (end - start) / len(parts)
        found.extend({"word": part, "start": start + index * step, "end": start + (index + 1) * step} for index, part in enumerate(parts))
    return found


def align(script: str, heard: Sequence[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Give every word of the script a start and an end. Returns the timed words and what did not match (`unmatched`: script words with the words heard in their place)."""
    words = script.split()
    if not words or not heard:
        return [], {"matched": 0, "total": len(words), "unmatched": []}
    matcher = difflib.SequenceMatcher(None, [_normal(word) for word in words], [_normal(item["word"]) for item in heard], autojunk=False)
    timed: list[dict[str, Any] | None] = [None] * len(words)
    unmatched: list[dict[str, Any]] = []
    matched = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                timed[i1 + offset] = {"word": words[i1 + offset], "start": heard[j1 + offset]["start"], "end": heard[j1 + offset]["end"]}
            matched += i2 - i1
        elif tag == "replace":
            start, end = heard[j1]["start"], heard[j2 - 1]["end"]
            weights = [max(1, len(_normal(word))) for word in words[i1:i2]]
            cursor = start
            for offset, weight in enumerate(weights):
                span = (end - start) * weight / sum(weights)
                timed[i1 + offset] = {"word": words[i1 + offset], "start": cursor, "end": cursor + span}
                cursor += span
            unmatched.append({"script": " ".join(words[i1:i2]), "heard": " ".join(item["word"] for item in heard[j1:j2]), "at": round(start, 2)})
    # A script word that nothing was heard for takes the time between its neighbours.
    for index, item in enumerate(timed):
        if item is not None:
            continue
        before = next((timed[k] for k in range(index - 1, -1, -1) if timed[k] is not None), None)
        gap_end = next((timed[k]["start"] for k in range(index + 1, len(words)) if timed[k] is not None), None)  # type: ignore[index]
        start = before["end"] if before else heard[0]["start"]
        end = gap_end if gap_end is not None else max(start, heard[-1]["end"])
        run = [k for k in range(index, len(words)) if timed[k] is None]
        slot = (end - start) / len(run) if run else 0
        position = run.index(index)
        timed[index] = {"word": words[index], "start": start + position * slot, "end": start + (position + 1) * slot}
        unmatched.append({"script": words[index], "heard": "", "at": round(start, 2)})
    return [item for item in timed if item is not None], {"matched": matched, "total": len(words), "unmatched": unmatched}


def cues(timed: Sequence[dict[str, Any]], total_seconds: float | None = None) -> list[dict[str, Any]]:
    """Group the words into cues that read well: a sentence ends a cue, and so does a long one (seven words or three and a half seconds)."""
    found: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []

    def close() -> None:
        if current:
            found.append({"start": current[0]["start"], "end": current[-1]["end"], "text": " ".join(item["word"] for item in current)})
            current.clear()

    for item in timed:
        current.append(item)
        sentence_end = item["word"].rstrip("\"')”’").endswith((".", "?", "!"))
        comma = item["word"].endswith((",", ";", ":")) and len(current) >= 4
        if sentence_end or comma or len(current) >= MAX_CUE_WORDS or current[-1]["end"] - current[0]["start"] >= MAX_CUE_SECONDS:
            close()
    close()
    # A cue of one or two words that follows another one reads better with it (the "improves." that was left alone for 0.4 s).
    merged: list[dict[str, Any]] = []
    for cue in found:
        if merged and len(cue["text"].split()) <= 2 and not merged[-1]["text"].rstrip().endswith((".", "?", "!")) \
                and len(merged[-1]["text"].split()) + len(cue["text"].split()) <= MAX_CUE_WORDS + 3 and cue["end"] - merged[-1]["start"] <= MAX_CUE_SECONDS + 1.0:
            merged[-1] = {"start": merged[-1]["start"], "end": cue["end"], "text": merged[-1]["text"] + " " + cue["text"]}
        else:
            merged.append(cue)
    found = merged
    previous_end = 0.0
    for cue in found:  # in order and never overlapping, inside the video
        cue["start"] = max(cue["start"], previous_end)
        cue["end"] = max(cue["end"], cue["start"] + 0.2)
        if total_seconds is not None:
            cue["end"] = min(cue["end"], total_seconds)
        previous_end = cue["end"]
    return found


def srt(items: Sequence[dict[str, Any]]) -> str:
    def stamp(seconds: float) -> str:
        total_ms = round(seconds * 1000)
        hours, rest = divmod(total_ms, 3_600_000)
        minutes, rest = divmod(rest, 60_000)
        secs, millis = divmod(rest, 1000)
        return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"

    return "\n\n".join(f"{index}\n{stamp(float(item['start']))} --> {stamp(float(item['end']))}\n{item['text']}" for index, item in enumerate(items, 1)) + "\n"
