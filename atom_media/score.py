"""The music of a cards video, written for its own scenes: chords change where the picture changes, a pulse builds toward the answer,
the music holds its breath before the last idea and resolves on it. Synthesized here: no licence, and the same cards give the same score."""

from __future__ import annotations

import math
import struct
import wave
from array import array
from pathlib import Path
from typing import Any, Mapping

RATE = 24000
BEAT = 60 / 96
HOLD = 0.55  # the silence before the last scene
# A minor for what is wrong, C major for what solves it
PROBLEM = ((220.00, 261.63, 329.63), (174.61, 220.00, 261.63), (196.00, 246.94, 293.66), (164.81, 196.00, 246.94))
ANSWER = ((261.63, 329.63, 392.00), (196.00, 246.94, 293.66), (220.00, 261.63, 329.63), (174.61, 220.00, 261.63))
HOME = (261.63, 329.63, 392.00)


def plan(video: Mapping[str, Any], duration: float) -> list[dict[str, Any]]:
    """What plays under each scene: its span, its chord and how busy it is (0 only the pad, 1 a slow pulse, 2 a full pulse)."""
    starts = [float(scene["at"]) for scene in video["scenes"]]
    half = max(1, len(starts) // 2)
    sections = []
    for index, start in enumerate(starts):
        last = index == len(starts) - 1
        end = duration if last else starts[index + 1]
        chord = HOME if last else (PROBLEM if index < half else ANSWER)[(index if index < half else index - half) % 4]
        level = 0 if index == 0 or last else 1 if index < half else 2
        if index == len(starts) - 2:
            end = max(start + 0.5, end - HOLD)
        sections.append({"start": start, "end": end, "chord": chord, "level": level, "last": last})
    return sections


def compose(video: Mapping[str, Any], duration: float, output: Path) -> None:
    total = int(RATE * duration)
    left, right = array("d", bytes(8 * total)), array("d", bytes(8 * total))
    tau = 2 * math.pi

    def add(at: float, length: float, pan: float, value) -> None:
        start = max(0, int(at * RATE))
        for i in range(min(int(length * RATE), total - start)):
            sample = value(i / RATE)
            left[start + i] += sample * (1 - pan)
            right[start + i] += sample * pan

    def pad(at: float, length: float, chord, gain: float) -> None:
        for number, hz in enumerate((chord[0] / 2, *chord)):
            for detune, pan in ((0.997, 0.3), (1.003, 0.7)):
                f = hz * detune
                add(at, length + 0.6, pan, lambda t, f=f, g=gain * (0.9 if number == 0 else 0.55): g * min(1.0, t / 0.5) * min(1.0, max(0.0, length + 0.6 - t) / 0.6) * math.sin(tau * f * t))

    def pluck(at: float, hz: float, gain: float, pan: float) -> None:
        add(at, 0.55, pan, lambda t: gain * min(1.0, t * 300) * math.exp(-t * 9) * (math.sin(tau * hz * t) + 0.25 * math.sin(tau * hz * 4 * t) * math.exp(-t * 20)))

    def kick(at: float, gain: float) -> None:
        add(at, 0.22, 0.5, lambda t: gain * math.exp(-t * 18) * math.sin(tau * (48 * t + 60 * (1 - math.exp(-t * 30)) / 30)))

    def bell(at: float, hz: float, gain: float) -> None:
        add(at, 1.8, 0.5, lambda t: gain * min(1.0, t * 200) * math.exp(-t * 2.6) * (math.sin(tau * hz * t) + 0.35 * math.sin(tau * hz * 2.76 * t) * math.exp(-t * 5)))

    for section in plan(video, duration):
        start, end, chord, level = section["start"], section["end"], section["chord"], section["level"]
        pad(start, end - start - (0.6 if not section["last"] else 0.0), chord, 0.055 if not section["last"] else 0.075)
        if not start == 0:
            bell(start, chord[2] * 2, 0.07 if not section["last"] else 0.12)
        step = BEAT if level == 1 else BEAT / 2
        if level:
            count = 0
            while start + 0.15 + count * step < end - 0.2:
                pluck(start + 0.15 + count * step, chord[(0, 1, 2, 1)[count % 4]] * 2, 0.085 if level == 1 else 0.07, 0.35 if count % 2 else 0.65)
                count += 1
        if level == 2:
            beat = 0
            while start + 0.15 + beat * BEAT < end - 0.2:
                kick(start + 0.15 + beat * BEAT, 0.16)
                beat += 1
        if section["last"]:
            for number, hz in enumerate(chord):
                bell(start + 0.25 + number * 0.14, hz * 2, 0.07)
    tail = int(RATE * 1.2)
    for i in range(tail):
        k = total - tail + i
        if k >= 0:
            fade = 1 - i / tail
            left[k] *= fade
            right[k] *= fade
    peak = max(max(map(abs, left), default=0.0), max(map(abs, right), default=0.0), 1e-9)
    frames = bytearray()
    for a, b in zip(left, right):
        frames += struct.pack("<hh", int(a / peak * 22000), int(b / peak * 22000))
    with wave.open(str(output), "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(RATE)
        audio.writeframes(bytes(frames))


def speech(path: Path) -> list[list[float]]:
    """The stretches of a spoken line that have voice in them, in seconds, so that the captions follow the words and not the silences."""
    with wave.open(str(path)) as audio:
        rate, channels, width = audio.getframerate(), audio.getnchannels(), audio.getsampwidth()
        raw = audio.readframes(audio.getnframes())
    if width != 2:
        return []
    samples = array("h", raw)[::channels]
    size = max(1, int(rate * 0.02))
    levels = [max(map(abs, samples[i:i + size]), default=0) for i in range(0, len(samples), size)]
    floor = max(levels, default=0) * 0.06
    spans: list[list[float]] = []
    for index, level in enumerate(levels):
        if floor and level > floor:
            start, end = index * size / rate, (index + 1) * size / rate
            if spans and start - spans[-1][1] < 0.18:
                spans[-1][1] = end
            else:
                spans.append([start, end])
    return [[round(a, 3), round(b, 3)] for a, b in spans if b - a > 0.06]
