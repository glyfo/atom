"""An original ambient music bed, generated from arithmetic alone, so no rights are involved.

A slow pad over a consonant progression (Am - F - C - G). Each chord is a few detuned voices per note with a soft sine-squared swell, and
neighbouring chords overlap in a crossfade. Under them a quiet sub follows the roots. The notes are synthesised in pure Python at a low
rate (everything is below 1.3 kHz), then ffmpeg lifts them to 48 kHz stereo, darkens them with a low-pass, adds a diffuse echo tail,
fades the ends and sets the level. The same seed gives the same samples. Only the standard library and ffmpeg are needed."""

from __future__ import annotations

import math
import random
import struct
import subprocess
import tempfile
from pathlib import Path

from atom_media.audio_files import _loudness
from atom_media.errors import MediaError
from atom_media.tools import ffmpeg

SYNTH_RATE = 8000
SAMPLE_RATE = 48000
TARGET_LUFS = -26.0
FADE_IN, FADE_OUT = 1.5, 2.5
CHORD_SECONDS, CROSSFADE = 8.0, 3.0
# Open voicings, warm and low: Am, F, C, G (frequencies in Hz, lowest first).
PROGRESSION = (
    (110.00, 164.81, 261.63, 329.63),
    (87.31, 130.81, 220.00, 261.63),
    (130.81, 196.00, 329.63, 392.00),
    (98.00, 146.83, 246.94, 293.66),
)
PARTIALS = ((1, 1.0), (2, 0.22))  # a sine with a soft octave: warm, never buzzy


def _chord(frequencies: tuple[float, ...], rng: random.Random, count: int) -> tuple[list[float], list[float]]:
    """The two channels of one chord window, before the swell."""
    left, right = [0.0] * count, [0.0] * count
    step = 2 * math.pi / SYNTH_RATE
    for frequency in frequencies:
        cents = (-8.0, 0.0, 7.0) if frequency > 120 else (-4.0, 4.0)
        weight = 1.0 if frequency > 120 else 0.7
        for number, offset in enumerate(cents):
            hz = frequency * 2 ** (offset / 1200)
            phase, pan = rng.uniform(0, 2 * math.pi), 0.5 + 0.3 * math.sin(number * 2.1 + frequency)
            gl, gr = weight * math.sqrt(1 - pan) / len(cents), weight * math.sqrt(pan) / len(cents)
            slow, depth = rng.uniform(0.05, 0.15) * 2 * math.pi / SYNTH_RATE, rng.uniform(0, 6.28)
            for index in range(count):
                drift = 0.0015 * math.sin(slow * index + depth)
                value = 0.0
                for multiple, amplitude in PARTIALS:
                    value += amplitude * math.sin(multiple * (step * hz * index + phase + drift))
                left[index] += value * gl
                right[index] += value * gr
    return left, right


def _sub(frequency: float, count: int) -> list[float]:
    step = 2 * math.pi * frequency / SYNTH_RATE
    return [0.22 * math.sin(step * index) for index in range(count)]


def synthesize(seconds: float, seed: int) -> list[float]:
    """Interleaved stereo float samples at SYNTH_RATE, loudness unset."""
    rng = random.Random(seed)
    total = int(round(seconds * SYNTH_RATE))
    left, right = [0.0] * total, [0.0] * total
    window, hop = int(CHORD_SECONDS * SYNTH_RATE), int((CHORD_SECONDS - CROSSFADE) * SYNTH_RATE)
    begin, chord = -int(CROSSFADE / 2 * SYNTH_RATE), 0
    while begin < total:
        first, last = max(0, begin), min(total, begin + window)
        if last > first:
            roots = PROGRESSION[chord % len(PROGRESSION)]
            body_l, body_r = _chord(roots, rng, window)
            sub = _sub(roots[0] / 2, window)
            for index in range(first, last):
                local = index - begin
                swell = math.sin(math.pi * local / window) ** 2
                left[index] += (body_l[local] + sub[local]) * swell
                right[index] += (body_r[local] + sub[local]) * swell
        begin += hop
        chord += 1
    peak = max(max(map(abs, left)), max(map(abs, right)), 1e-9)
    mixed: list[float] = []
    for l, r in zip(left, right):
        mixed.append(l / peak * 0.5)
        mixed.append(r / peak * 0.5)
    return mixed


def render(path: Path, seconds: float, seed: int = 7, channels: int = 2, lufs: float = TARGET_LUFS) -> Path:
    """Write the bed as a 48 kHz 16-bit WAV of exactly `seconds`, near `lufs`, with its true peak well under -3 dBTP."""
    if seconds < FADE_IN + FADE_OUT + 1:
        raise MediaError("a music bed needs at least five seconds")
    samples = synthesize(seconds, seed)
    with tempfile.TemporaryDirectory() as directory:
        raw, shaped = Path(directory) / "pad.raw", Path(directory) / "shaped.wav"
        raw.write_bytes(struct.pack(f"<{len(samples)}f", *samples))
        fade_out = seconds - FADE_OUT
        chain = (
            f"aresample={SAMPLE_RATE},lowpass=f=1500:p=2,lowpass=f=1800,highpass=f=35,"
            "aecho=0.7:0.55:67|131|229|353|521:0.32|0.26|0.2|0.15|0.1,"
            f"afade=t=in:st=0:d={FADE_IN}:curve=qsin,afade=t=out:st={fade_out:.3f}:d={FADE_OUT}:curve=qsin,"
            f"atrim=duration={seconds:.3f},apad=whole_dur={seconds:.3f}"
        )
        ffmpeg("-f", "f32le", "-ar", str(SYNTH_RATE), "-ac", "2", "-i", str(raw), "-af", chain, "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(shaped))
        measured = _loudness(shaped).get("integrated_lufs")
        if measured is None:
            raise MediaError("the loudness of the generated bed could not be measured")
        gain = lufs - float(measured)  # type: ignore[arg-type]
        final = ("pan=mono|c0=0.5*c0+0.5*c1," if channels == 1 else "") + f"volume={gain:.3f}dB,alimiter=limit=0.5:level=disabled"
        ffmpeg("-i", str(shaped), "-af", final, "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(path))
    return path
