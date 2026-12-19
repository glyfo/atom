"""Loudness, silence and format of audio, and the limits that a production keeps them within."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
from typing import Mapping

from atom_media.errors import MediaError
from atom_media.tools import ffmpeg
from atom_media.audio_files import _loudness


LIMITS = {"max_true_peak_dbtp": -1.0, "target_lufs": -16.0, "lufs_tolerance": 1.5, "min_integrated_lufs": -30.0, "music_target_lufs": -24.0, "max_silence_seconds": 2.0, "max_tail_silence_seconds": 5.0, "plan_tolerance_seconds": 0.6}


def measure_levels(path: Path) -> dict[str, object]:
    return dict(_loudness(path))


def within_limits(levels: Mapping[str, object], bound: Mapping[str, float]) -> tuple[bool, str]:
    peak, lufs = levels.get("true_peak_dbtp"), levels.get("integrated_lufs")
    if peak is None or lufs is None:
        return False, "loudness could not be measured"
    target, tolerance = bound.get("target_lufs"), bound.get("lufs_tolerance", 1.5)
    loud_enough = abs(float(lufs) - target) <= tolerance if target is not None else float(lufs) >= bound["min_integrated_lufs"]  # type: ignore[arg-type]
    ok = float(peak) <= bound["max_true_peak_dbtp"] and loud_enough  # type: ignore[arg-type]
    wanted = f", target {target:g} ±{tolerance:g} LUFS" if target is not None else ""
    return ok, f"{float(lufs):.1f} LUFS, true peak {float(peak):.1f} dBTP{wanted}"  # type: ignore[arg-type]


def to_wav(source: Path, target: Path, *filters: str) -> None:
    arguments = ["-i", str(source), "-vn"]
    if filters:
        arguments += ["-af", ",".join(filters)]
    ffmpeg(*arguments, "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(target))


def find_silences(path: Path, total: float, longest: float, longest_tail: float) -> list[dict[str, float]]:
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
