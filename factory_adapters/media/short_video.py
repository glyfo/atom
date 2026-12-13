"""The executable Skills of the short-video Factory: voice, transcription, assembly of a track, overlays and rendering.

Each Skill is a handler for `serve`. It reads its inputs from the request, writes into its workspace and reports one
verdict per acceptance criterion of its Stage. Voice and transcription run the local models of Atom; picture and sound are
made with ffmpeg; overlays are drawn with Pillow because the installed ffmpeg has no text filter.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from typing import Mapping, Sequence


from factory_adapters.media.atom_skill import AtomSkillError, input_path, invoke

GAP_SECONDS = 0.25
COVER_TOLERANCE = 0.12
POSITIONS = {"top": 0.14, "center": 0.5, "bottom": 0.74}
FONT = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")


def _verdict(passed: bool, reason: str) -> dict[str, object]:
    return {"passed": bool(passed), "reason": reason}


def _json(path: Path) -> dict[str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AtomSkillError(f"{path.name} is not a readable JSON document: {error}") from error
    if not isinstance(value, dict):
        raise AtomSkillError(f"{path.name} must be a JSON object")
    return value


def _ffmpeg(*arguments: str) -> None:
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *arguments], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError(f"ffmpeg failed: {completed.stderr.strip()[:800]}")


def duration_of(path: Path) -> float:
    completed = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=False)
    try:
        return float(completed.stdout.strip())
    except ValueError as error:
        raise AtomSkillError(f"the duration of {path.name} cannot be read: {completed.stderr.strip()[:300]}") from error


def has_audio(path: Path) -> bool:
    completed = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=False)
    return "audio" in completed.stdout


class Format:
    """The canvas, the frame rate and the text limit that the profile gives."""

    def __init__(self, profile: Mapping[str, object]) -> None:
        values = profile.get("format")
        brand = profile.get("brand")
        if not isinstance(values, dict) or not isinstance(brand, dict):
            raise AtomSkillError("the profile needs a 'format' and a 'brand' object")
        try:
            self.width, self.height, self.fps = int(values["width"]), int(values["height"]), int(values["fps"])
            self.max_overlay_characters = int(values["max_overlay_characters"])
            self.background, self.text, self.accent = (_color(brand[name]) for name in ("background", "text", "accent"))
        except (KeyError, TypeError, ValueError) as error:
            raise AtomSkillError(f"the profile lacks a value of its format or its brand: {error}") from error
        if min(self.width, self.height, self.fps, self.max_overlay_characters) <= 0:
            raise AtomSkillError("the width, the height, the frame rate and the text limit of the format must be positive")


def _color(value: object) -> tuple[int, int, int]:
    text = str(value).lstrip("#")
    if len(text) != 6:
        raise ValueError(f"'{value}' is not a color like #112233")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _format(request: Mapping[str, object]) -> Format:
    return Format(_json(input_path(request, "resolved-media-profile")))


def _hex(color: tuple[int, int, int]) -> str:
    return "0x%02x%02x%02x" % color


def _manifest(workspace: Path, name: str, source: str, duration: float, lines: Sequence[Mapping[str, object]]) -> None:
    (workspace / name).write_text(json.dumps({"source": source, "duration_seconds": round(duration, 3), "lines": list(lines)}, ensure_ascii=False, indent=2), encoding="utf-8")


def _lines_timed(lines: Sequence[Mapping[str, object]], duration: float) -> bool:
    previous = 0.0
    for line in lines:
        start, end = float(line["start"]), float(line["end"])  # type: ignore[arg-type]
        if start < previous - 0.001 or end <= start or end > duration + 0.05:
            return False
        previous = end
    return bool(lines)


# --- voice.synthesis: narration.synthesize -------------------------------------------------------------------------

def voice_synthesis(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Speak every line of the script locally, join the lines with a short pause and give the track a plain picture."""
    script = _json(input_path(request, "video-script"))
    canvas = _format(request)
    texts = [str(script["hook"]).strip(), *(str(line).strip() for line in script["lines"])]  # type: ignore[union-attr]
    texts = [text for text in texts if text]
    if not texts:
        raise AtomSkillError("the script has no text to speak")
    language = str(script.get("language", "en"))
    track = workspace / "track"
    track.mkdir()
    parts = workspace / "parts"
    parts.mkdir()
    _ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", str(GAP_SECONDS), "-c:a", "pcm_s16le", str(parts / "gap.wav"))
    lines: list[dict[str, object]] = []
    concat: list[str] = []
    elapsed = 0.0
    for index, text in enumerate(texts):
        narrative = parts / f"line-{index}.json"
        narrative.write_text(json.dumps({"opening": text}), encoding="utf-8")
        spoken = parts / f"line-{index}.wav"
        invoke("voice-generate", "--narrative", str(narrative), "--output", str(spoken), "--language", language, cwd=workspace)
        length = duration_of(spoken)
        lines.append({"text": text, "start": round(elapsed, 3), "end": round(elapsed + length, 3)})
        concat += [f"file '{spoken}'", f"file '{parts / 'gap.wav'}'"]
        elapsed += length + GAP_SECONDS
    total = elapsed - GAP_SECONDS
    listing = parts / "list.txt"
    listing.write_text("\n".join(concat[:-1]) + "\n", encoding="utf-8")
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(listing), "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(track / "audio.wav"))
    _ffmpeg("-f", "lavfi", "-i", f"color=c={_hex(canvas.background)}:s={canvas.width}x{canvas.height}:r={canvas.fps}:d={total:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(track / "picture.mp4"))
    _manifest(track, "manifest.json", "synthesized", total, lines)
    shutil.rmtree(parts)
    spoken_seconds = duration_of(track / "audio.wav")
    return {"outputs": {"base-track": "track"}, "verdicts": {
        "track-has-voice": _verdict(spoken_seconds >= sum(float(line["end"]) - float(line["start"]) for line in lines) - 0.1, f"{spoken_seconds:.1f} s of speech in {len(lines)} lines"),
        "track-timed": _verdict(_lines_timed(lines, spoken_seconds), f"{len(lines)} lines in {spoken_seconds:.1f} s"),
    }}


# --- speech.transcription: recording.transcribe --------------------------------------------------------------------

def speech_transcription(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    recording = input_path(request, "source-recording")
    seconds = duration_of(recording)
    audio = workspace / "speech.wav"
    _ffmpeg("-i", str(recording), "-vn", "-ac", "1", "-ar", "16000", str(audio))
    invoke("audio-transcribe", "--input", str(audio), "--output", str(workspace / "speech.srt"), cwd=workspace)
    evidence = _json(workspace / "speech.json")
    segments = [{"start": round(float(item["start"]), 3), "end": round(float(item["end"]), 3), "text": str(item["text"]).strip()} for item in evidence["segments"]]  # type: ignore[union-attr]
    (workspace / "transcript.json").write_text(json.dumps({"language": evidence.get("language"), "duration_seconds": round(seconds, 3), "segments": segments}, ensure_ascii=False, indent=2), encoding="utf-8")
    inside = bool(segments) and all(0 <= item["start"] < item["end"] <= seconds + 0.5 for item in segments)
    return {"outputs": {"transcript": "transcript.json"}, "verdicts": {"transcript-timed": _verdict(inside, f"{len(segments)} segments in {seconds:.1f} s")}}


# --- track.assembly: recording.assemble ----------------------------------------------------------------------------

def _spans(plan: Mapping[str, object], seconds: float) -> list[tuple[float, float]]:
    keep = plan.get("keep")
    if not isinstance(keep, list) or not keep:
        raise AtomSkillError("the cut plan keeps nothing")
    spans: list[tuple[float, float]] = []
    previous = 0.0
    for item in keep:
        try:
            start, end = float(item["start"]), float(item["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise AtomSkillError(f"a span of the cut plan needs a start and an end in seconds: {error}") from error
        if not (previous - 0.001 <= start < end <= seconds + 0.05):
            raise AtomSkillError(f"the span {start}-{end} is not ordered, or lies outside the recording of {seconds:.2f} s")
        spans.append((start, min(end, seconds)))
        previous = end
    return spans


def track_assembly(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    recording = input_path(request, "source-recording")
    canvas = _format(request)
    spans = _spans(_json(input_path(request, "cut-plan")), duration_of(recording))
    transcript = _json(input_path(request, "transcript"))
    track = workspace / "track"
    track.mkdir()
    video, sound = [], []
    for index, (start, end) in enumerate(spans):
        video.append(f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS,scale={canvas.width}:{canvas.height}:force_original_aspect_ratio=increase,crop={canvas.width}:{canvas.height},fps={canvas.fps}[v{index}]")
        sound.append(f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{index}]")
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(spans)))
    graph = ";".join([*video, *sound, f"{joined}concat=n={len(spans)}:v=1:a=1[v][a]"])
    _ffmpeg("-i", str(recording), "-filter_complex", graph, "-map", "[v]", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(track / "picture.mp4"),
            "-map", "[a]", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(track / "audio.wav"))
    lines: list[dict[str, object]] = []
    offset = 0.0
    for start, end in spans:
        for segment in transcript["segments"]:  # type: ignore[union-attr]
            middle = (float(segment["start"]) + float(segment["end"])) / 2
            if start <= middle < end:
                lines.append({"text": segment["text"], "start": round(offset + max(float(segment["start"]), start) - start, 3), "end": round(offset + min(float(segment["end"]), end) - start, 3)})
        offset += end - start
    sound_seconds = duration_of(track / "audio.wav")
    _manifest(track, "manifest.json", "cut", sound_seconds, lines)
    return {"outputs": {"base-track": "track"}, "verdicts": {
        "track-has-audio": _verdict(abs(sound_seconds - offset) <= 0.3, f"{sound_seconds:.2f} s of audio for {offset:.2f} s of kept spans"),
        "track-timed": _verdict(_lines_timed(lines, sound_seconds), f"{len(lines)} lines kept"),
    }}


# --- overlays: storyboard.preview and video.render ------------------------------------------------------------------

def read_storyboard(path: Path, canvas: Format, duration: float) -> list[dict[str, object]]:
    """The scenes of a storyboard, checked: they cover the track in order and every overlay can be read."""
    scenes = _json(path).get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise AtomSkillError("the storyboard has no scenes")
    previous = 0.0
    for index, scene in enumerate(scenes):
        try:
            start, end = float(scene["start"]), float(scene["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise AtomSkillError(f"scene {index + 1} needs a start and an end in seconds: {error}") from error
        if abs(start - previous) > COVER_TOLERANCE or end <= start:
            raise AtomSkillError(f"scene {index + 1} starts at {start} but the track is covered up to {previous}: scenes must follow each other without gaps or overlaps")
        previous = end
        for overlay in scene.get("overlays", []):
            text = str(overlay.get("text", "")).strip()
            if not text or len(text) > canvas.max_overlay_characters:
                raise AtomSkillError(f"scene {index + 1} has an overlay of {len(text)} characters; the limit is {canvas.max_overlay_characters}")
            if overlay.get("position", "bottom") not in POSITIONS:
                raise AtomSkillError(f"scene {index + 1} has an overlay at '{overlay.get('position')}'; the positions are {', '.join(POSITIONS)}")
    if abs(previous - duration) > COVER_TOLERANCE:
        raise AtomSkillError(f"the scenes end at {previous} s and the track lasts {duration:.2f} s")
    return scenes


def draw_overlay(canvas: Format, text: str, position: str):  # type: ignore[no-untyped-def]
    """A transparent canvas with one overlay: a band in the accent color and the text in the text color. Needs Pillow."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), max(24, canvas.height // 26))
    box = canvas.width - 2 * (canvas.width // 10)
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= box or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    heights = font.size + 12
    block = heights * len(lines)
    top = int(canvas.height * POSITIONS[position] - block / 2)
    margin = 28
    draw.rounded_rectangle((canvas.width // 10 - margin, top - margin, canvas.width - canvas.width // 10 + margin, top + block + margin), radius=24, fill=(*canvas.accent, 230))
    for index, line in enumerate(lines):
        width = draw.textlength(line, font=font)
        draw.text(((canvas.width - width) / 2, top + index * heights), line, font=font, fill=(*canvas.text, 255))
    return image


def overlay_rendering(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    canvas = _format(request)
    track = input_path(request, "approved-base-track")
    scenes = read_storyboard(input_path(request, "storyboard"), canvas, duration_of(track / "audio.wav"))
    preview = workspace / "preview"
    preview.mkdir()
    shutil.copyfile(input_path(request, "storyboard"), preview / "storyboard.json")
    for index, scene in enumerate(scenes, 1):
        middle = (float(scene["start"]) + float(scene["end"])) / 2
        frame = preview / f"scene-{index:02d}.png"
        _ffmpeg("-ss", f"{middle:.3f}", "-i", str(track / "picture.mp4"), "-frames:v", "1", str(frame))
        from PIL import Image

        picture = Image.open(frame).convert("RGBA")
        for overlay in scene.get("overlays", []):
            picture = Image.alpha_composite(picture, draw_overlay(canvas, str(overlay["text"]).strip(), str(overlay.get("position", "bottom"))))
        picture.convert("RGB").save(frame)
    stills = sorted(preview.glob("scene-*.png"))
    return {"outputs": {"storyboard-preview": "preview"}, "verdicts": {"every-scene-has-a-still": _verdict(len(stills) == len(scenes) and all(path.stat().st_size > 0 for path in stills), f"{len(stills)} stills for {len(scenes)} scenes")}}


def video_rendering(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    canvas = _format(request)
    track = input_path(request, "approved-base-track")
    seconds = duration_of(track / "audio.wav")
    scenes = read_storyboard(input_path(request, "approved-storyboard") / "storyboard.json", canvas, seconds)
    arguments = ["-i", str(track / "picture.mp4"), "-i", str(track / "audio.wav")]
    steps: list[str] = []
    last, count = "0:v", 0
    for scene in scenes:
        for overlay in scene.get("overlays", []):
            count += 1
            png = workspace / f"overlay-{count}.png"
            draw_overlay(canvas, str(overlay["text"]).strip(), str(overlay.get("position", "bottom"))).save(png)
            arguments += ["-loop", "1", "-t", f"{seconds:.3f}", "-i", str(png)]
            steps.append(f"[{last}][{count + 1}:v]overlay=enable='between(t,{float(scene['start']):.3f},{float(scene['end']):.3f})'[v{count}]")
            last = f"v{count}"
    graph = ";".join(steps)
    command = [*arguments, *(["-filter_complex", graph] if steps else []), "-map", f"[{last}]" if steps else "0:v", "-map", "1:a",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(canvas.fps), "-c:a", "aac", "-t", f"{seconds:.3f}", str(workspace / "short-video.mp4")]
    _ffmpeg(*command)
    video = workspace / "short-video.mp4"
    length = duration_of(video)
    return {"outputs": {"short-video": "short-video.mp4"}, "verdicts": {
        "video-has-audio": _verdict(has_audio(video), "audio stream present" if has_audio(video) else "no audio stream"),
        "video-matches-storyboard": _verdict(abs(length - float(scenes[-1]["end"])) <= 0.3, f"{length:.2f} s of video, storyboard ends at {scenes[-1]['end']}"),
    }}
