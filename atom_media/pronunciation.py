"""Make the voice say the words of the script, using the recognizer as the ear.

The voice model reads an acronym as it likes: NANDA became "NA and DA". After the narration is spoken it is heard again; a word in capitals that the recognizer did
not hear is written another way in the text that the voice reads (as a word, then letter by letter) and kept only if it is heard better. The subtitles keep
the script's own spelling."""
from __future__ import annotations

import re
from typing import Any, Callable, Sequence

from atom_media.captions import align, heard_words

CAPITALS = re.compile(r"^[A-Z][A-Z0-9]{2,}$")


def suspects(unmatched: Sequence[dict[str, Any]]) -> list[str]:
    """The words in capitals that were not heard as they are written."""
    found: list[str] = []
    for item in unmatched:
        for word in str(item["script"]).split():
            bare = word.strip(".,;:!?\"'()“”’")
            if CAPITALS.match(bare) and bare not in found:
                found.append(bare)
    return found


def respell(text: str, words: Sequence[str], mode: str) -> str:
    """`word`: NANDA is read as a word (Nanda). `letters`: it is read letter by letter (N A N D A)."""
    for word in words:
        replacement = word.capitalize() if mode == "word" else " ".join(word)
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(word)}(?![A-Za-z0-9])", replacement, text)
    return text


def heal(text: str, say: Callable[[str], None], listen: Callable[[], list[dict[str, Any]]]) -> tuple[str, dict[str, Any]]:
    """Speak `text` (through `say`) so that the recognizer (`listen`) hears the words of the script. Returns the text that the voice read and a report.

    On return the last thing said is the text that is returned, so the audio on disk is the one that the report describes."""
    say(text)
    _, report = align(text, heard_words(listen()))
    pending = suspects(report["unmatched"])
    outcome: dict[str, Any] = {"suspects": pending, "unmatched_before": len(report["unmatched"]), "respelled": None, "unmatched_after": len(report["unmatched"])}
    if not pending:
        return text, outcome
    best_text, best_report = text, report
    for mode in ("word", "letters"):
        candidate = respell(text, pending, mode)
        say(candidate)
        _, attempt = align(text, heard_words(listen()))  # the words are compared with the script, not with the respelling
        if len(attempt["unmatched"]) < len(best_report["unmatched"]):
            best_text, best_report = candidate, attempt
            outcome["respelled"] = mode
            if not suspects(attempt["unmatched"]):
                break
    if best_text != candidate:
        say(best_text)  # the audio that stays is the best one that was heard
    outcome["unmatched_after"] = len(best_report["unmatched"])
    outcome["still_unheard"] = suspects(best_report["unmatched"])
    return best_text, outcome
