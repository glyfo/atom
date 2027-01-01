"""Captions burned into the picture: large, bold, with the word that is being said in the accent colour.

On LinkedIn most people watch without sound, and a separate .srt is not seen by anybody who watches in the feed. This module draws the words of the script
(timed by the recognizer, see `captions`) onto the frames of the finished video.

The installed ffmpeg of a Mac has no libass and no drawtext, so the text is drawn with PIL, one transparent full-frame PNG per state of the caption
(a page of words with one of them active), and ffmpeg lays that sequence over the video once, re-encoding the picture and copying the audio untouched.

Where the caption goes: 64 px bold, centred, in the band at 1360-1560 px, above the 340 px at the bottom that the platform covers with its own interface.
The layouts keep that band free: the headline, the cards and the steps of every scene end at 1320 px. A first version let the caption jump to an upper band
when the lower one was crowded, and in a real video it landed on the headlines and on the steps of the process; the band is now the same in every scene."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from atom_media.later import Later

from atom_media.errors import MediaError

Image = Later("PIL.Image")
ImageDraw = Later("PIL.ImageDraw")
ImageFilter = Later("PIL.ImageFilter")
ImageFont = Later("PIL.ImageFont")

WIDTH, HEIGHT = 1080, 1920
PLATFORM_BOTTOM = 340  # the platform's own interface covers this much of the bottom of the frame
SIDE_MARGIN = 80
MAX_TEXT_WIDTH = WIDTH - 2 * SIDE_MARGIN
LOWER_BOTTOM = HEIGHT - PLATFORM_BOTTOM - 20  # 1560
UPPER_BOTTOM = LOWER_BOTTOM - 200  # 1360
SIZES = (64, 60, 58)
_DEFAULT_BOTTOM, _DEFAULT_SIZES = LOWER_BOTTOM, SIZES
LINE_HEIGHT = 1.2
STROKE = 6
MAX_LINES = 2
DEFAULT_ACCENT = "#ff7757"
TEXT_COLOR = "#ffffff"
OUTLINE_COLOR = "#0b0d14"

_FONT_FILES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Verdana Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/liberation/LiberationSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf",
)
_REPO_FONT = Path(__file__).resolve().parents[1] / "style_profiles" / "fonts" / "source-sans-3.ttf"  # a variable font that ships with Atom


class CaptionBurnError(MediaError):
    pass


def load_font(size: int) -> ImageFont.FreeTypeFont:
    """A bold sans font: the first that exists on this machine; the font that ships with Atom (in its Bold weight) is the last resort."""
    for file in _FONT_FILES:
        if Path(file).is_file():
            return ImageFont.truetype(file, size)
    if _REPO_FONT.is_file():
        font = ImageFont.truetype(str(_REPO_FONT), size)
        font.set_variation_by_name("Bold")
        return font
    raise CaptionBurnError("no bold sans font was found to draw the captions")


def _width(font: ImageFont.FreeTypeFont, text: str) -> float:
    return font.getlength(text) + 2 * STROKE


def wrap(words: Sequence[str], font: ImageFont.FreeTypeFont, max_width: float = MAX_TEXT_WIDTH) -> list[list[int]]:
    """Greedy lines of word indices that fit `max_width`. A word wider than the line is alone on it (the check of the width then fails it)."""
    lines: list[list[int]] = []
    for index, word in enumerate(words):
        if lines and _width(font, " ".join(words[i] for i in lines[-1] + [index])) <= max_width:
            lines[-1].append(index)
        else:
            lines.append([index])
    return lines


def use_band(band: Mapping[str, Any] | None) -> None:
    """Where the captions go, from the composition profile (`captions.band`): the bottom edge of their text and the sizes to try, the largest first. Without it, the defaults."""
    band = band or {}
    global LOWER_BOTTOM, SIZES
    LOWER_BOTTOM = min(HEIGHT - PLATFORM_BOTTOM, max(1200, int(band.get("bottom_px", _DEFAULT_BOTTOM))))
    SIZES = tuple(int(size) for size in band.get("sizes_px") or _DEFAULT_SIZES)


def top_of_band() -> int:
    """The highest pixel that a caption of the largest size can reach: what the layouts keep free."""
    return LOWER_BOTTOM - int(SIZES[0] * LINE_HEIGHT) * MAX_LINES - 2 * STROKE


def _fit(words: Sequence[str]) -> tuple[int, list[list[int]]] | None:
    for size in SIZES:
        lines = wrap(words, load_font(size))
        if len(lines) <= MAX_LINES:
            return size, lines
    return None


def _greedy(chunk: Sequence[dict[str, Any]], never_end: set[str], minimum_words: int) -> list[dict[str, Any]]:
    """The pages of one cue, each as long as two lines allow, cut where a phrase can end: never after "what", "its", "of" and the like, and without leaving the last page with fewer words than the minimum."""
    words = list(chunk)
    pages: list[dict[str, Any]] = []
    start = 0
    while start < len(words):
        end = start + 1
        while end <= len(words) and _fit([str(item["word"]) for item in words[start:end]]) is not None:
            end += 1
        cut = end - 1 if end - 1 > start else start + 1
        if cut < len(words):
            if len(words) - cut < minimum_words and cut - start > minimum_words:
                cut = len(words) - minimum_words  # the last page would be a fragment: it takes words from this one
            sentence_end = next((index for index in range(cut, start, -1) if str(words[index - 1]["word"]).rstrip().endswith((".", "?", "!"))), None)
            if sentence_end is not None and sentence_end > start + minimum_words - 1:
                cut = sentence_end  # a page ends where a sentence ends when one does inside it
            while cut > start + 1 and str(words[cut - 1]["word"]).strip(",.;:?!").lower() in never_end:
                cut -= 1
        page = _fitted(words[start:cut], pages)
        if page is None:  # a word that does not fit by itself: the same fall back as the plain pagination
            size = SIZES[-1]
            page = {"words": [dict(item) for item in words[start:cut]], "size": size, "lines": wrap([str(item["word"]) for item in words[start:cut]], load_font(size))}
        pages.append(page)
        start = cut
    return pages


def _fitted(words: list[dict[str, Any]], pages: list[dict[str, Any]]) -> dict[str, Any] | None:
    fit = _fit([str(item["word"]) for item in words])
    return None if fit is None else {"words": [dict(item) for item in words], "size": fit[0], "lines": fit[1]}


def paginate(timed: Sequence[dict[str, Any]], never_end_with: Sequence[str] = (), minimum_words: int = 1) -> list[dict[str, Any]]:
    """Pages of at most two lines. `timed` are the words with start and end; a page that does not fit in two lines at 58 px is split in two."""
    pages: list[dict[str, Any]] = []

    def add(chunk: Sequence[dict[str, Any]]) -> None:
        words = [str(item["word"]) for item in chunk]
        fit = _fit(words)
        if fit is None and len(chunk) > 1:
            middle = len(chunk) // 2
            stops = [i for i in range(1, len(chunk)) if str(chunk[i - 1]["word"]).rstrip().endswith((",", ".", ";", ":", "?", "!"))]
            cut = min(stops, key=lambda i: abs(i - middle)) if stops else middle  # after a comma or a full stop when there is one
            add(chunk[:cut])
            add(chunk[cut:])
            return
        size, lines = fit if fit else (SIZES[-1], wrap(words, load_font(SIZES[-1])))
        pages.append({"words": [dict(item) for item in chunk], "size": size, "lines": lines})

    never_end = {str(word).lower() for word in never_end_with}
    if never_end or minimum_words > 1:
        pages.extend(_greedy([item for chunk in _chunks(timed) for item in chunk], never_end, minimum_words))  # the cues of the subtitles are cut by length, not by phrase: the pages are cut by phrase
    else:
        for chunk in _chunks(timed):
            add(chunk)
    # A page is shown from its first word to the first word of the next page of the same cue (or the end of its cue).
    for index, page in enumerate(pages):
        page["start"] = float(page["words"][0]["start"])
        following = pages[index + 1] if index + 1 < len(pages) else None
        end = float(page["words"][-1]["end"])
        if following is not None and float(following["words"][0]["start"]) - end < 0.45:  # no gap worth showing a blank screen for
            end = max(end, float(following["words"][0]["start"]))
        page["end"] = end
    return pages


def _chunks(timed: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The words grouped by cue, the same cues as the subtitles."""
    from atom_media.captions import cues

    result: list[list[dict[str, Any]]] = []
    cursor = 0
    for cue in cues(timed):
        count = len(cue["text"].split())
        result.append(list(timed[cursor:cursor + count]))
        cursor += count
    return [chunk for chunk in result if chunk]


def render_page(page: dict[str, Any], active: int | None, bottom: int, accent: str = DEFAULT_ACCENT) -> tuple[Image.Image, tuple[int, int, int, int] | None]:
    """A full-frame transparent image of the page with the word `active` in the accent colour, and the box the text covers."""
    font = load_font(int(page["size"]))
    words = [str(item["word"]) for item in page["words"]]
    line_px = int(page["size"] * LINE_HEIGHT)
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw, shade = ImageDraw.Draw(layer), ImageDraw.Draw(shadow)
    space = font.getlength(" ")
    top = bottom - line_px * len(page["lines"])
    for row, line in enumerate(page["lines"]):
        text_width = sum(font.getlength(words[i]) for i in line) + space * (len(line) - 1)
        x = (WIDTH - text_width) / 2
        y = top + row * line_px
        for i in line:
            fill = accent if i == active else TEXT_COLOR
            shade.text((x + 3, y + 5), words[i], font=font, fill=(0, 0, 0, 170), stroke_width=STROKE, stroke_fill=(0, 0, 0, 170))
            draw.text((x, y), words[i], font=font, fill=fill, stroke_width=STROKE, stroke_fill=OUTLINE_COLOR)
            x += font.getlength(words[i]) + space
    shadow = shadow.filter(ImageFilter.GaussianBlur(7))
    result = Image.alpha_composite(shadow, layer)
    return result, result.getchannel("A").point(lambda value: 255 if value > 8 else 0).getbbox()


def _frame_gray(video: Path, second: float, width: int = 270, height: int = 480) -> bytes:
    process = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, second):.3f}", "-i", str(video), "-frames:v", "1", "-vf", f"scale={width}:{height}", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                             capture_output=True, check=False, timeout=120)
    return process.stdout if len(process.stdout) == width * height else b""


def _hard_edges(frame: bytes, top: int, bottom: int, width: int = 270, height: int = 480, threshold: int = 40) -> float:
    """The share of pixels of the band (in frame rows `top` to `bottom` of 1920) that sit on a hard edge: text and the borders of cards do, a photograph does not."""
    if not frame:
        return 0.0
    scale = 1920 / height
    rows = range(max(1, int(top / scale)), min(height - 1, int(bottom / scale)))
    hard = total = 0
    for row in rows:
        base = row * width
        for column in range(int(SIDE_MARGIN / 4), width - int(SIDE_MARGIN / 4)):
            value = frame[base + column]
            if abs(value - frame[base + column + 1]) > threshold or abs(value - frame[base + width + column]) > threshold:
                hard += 1
            total += 1
    return hard / total if total else 0.0


def headline_spans(scenes: Sequence[dict[str, Any]]) -> list[tuple[float, float, set[str]]]:
    """When each headline is on the screen and its words: (start, end, words). The scenes whose headline is not drawn (the figure of a card, the steps of a process) are not in it."""
    spans: list[tuple[float, float, set[str]]] = []
    cursor = 0.0
    for scene in scenes:
        seconds = float(scene.get("duration_seconds") or 0.0)
        if str(scene.get("layout")) not in {"metric-highlight", "process-flow"} and scene.get("headline"):
            spans.append((cursor, cursor + seconds, _normal_words(str(scene["headline"]))))
        cursor += seconds
    return spans


def headline_runs(scenes: Sequence[dict[str, Any]]) -> list[tuple[float, float, list[str]]]:
    """(start, end, words in order) of every headline that is drawn on the screen."""
    runs: list[tuple[float, float, list[str]]] = []
    cursor = 0.0
    for scene in scenes:
        seconds = float(scene.get("duration_seconds") or 0.0)
        if str(scene.get("layout")) not in {"metric-highlight", "process-flow"} and scene.get("headline"):
            words = [_squeezed(word) for word in str(scene["headline"]).split()]
            runs.append((cursor, cursor + seconds, [word for word in words if word]))
        cursor += seconds
    return runs


def _squeezed(word: str) -> str:
    import re
    return re.sub(r"[^a-z0-9%]+", "", word.lower())


def without_headlines(timed: Sequence[dict[str, Any]], runs: Sequence[tuple[float, float, list[str]]]) -> list[dict[str, Any]]:
    """The words of the narration without the run that says what the headline on the screen says, word for word: the viewer reads it there, and the caption keeps what the voice adds
    ("The AI never learns. The factory does." is the headline and "The demo impresses." is what remains). A headline that the voice does not say as it is writes is left alone."""
    removed: set[int] = set()
    for begin, end, headline in runs:
        if len(headline) < 3:
            continue
        window = [index for index, item in enumerate(timed) if begin - 0.6 <= float(item["start"]) < end + 0.6]
        squeezed = [_squeezed(str(timed[index]["word"])) for index in window]
        for offset in range(0, len(window) - len(headline) + 1):
            if squeezed[offset:offset + len(headline)] == headline:
                removed.update(window[offset:offset + len(headline)])
                break
    kept = [dict(item) for index, item in enumerate(timed) if index not in removed]
    return kept or [dict(item) for item in timed]  # a video whose every word is a headline keeps its captions


def _normal_words(text: str) -> set[str]:
    import re
    return {word for word in re.findall(r"[a-z0-9%]+", text.lower())}


def without_repeats(pages: list[dict[str, Any]], spans: Sequence[tuple[float, float, set[str]]]) -> list[dict[str, Any]]:
    """The pages that say something that the headline on the screen does not already say: a caption that repeats the headline above it, word for word, only makes the frame heavier."""
    kept = []
    for page in pages:
        middle = (float(page["start"]) + float(page["end"])) / 2
        words = _normal_words(" ".join(str(item["word"]) for item in page["words"]))
        shown = next((headline for begin, end, headline in spans if begin <= middle < end), None)
        if shown is not None and words and words <= shown:
            continue
        kept.append(page)
    return kept or pages  # a video whose every caption repeats a headline keeps its captions: they are the only text that follows the voice


def choose_bottoms(video: Path, pages: Sequence[dict[str, Any]]) -> list[int]:
    """For each page, the bottom edge of its text: always the lower band, the one that the layouts keep free. What is measured there goes in `hard_edges` of the page: a frame whose lower band is crowded is a layout that broke the rule."""
    chosen: list[int] = []
    for page in pages:
        height = int(page["size"] * LINE_HEIGHT) * len(page["lines"]) + 2 * STROKE
        middle = (float(page["start"]) + float(page["end"])) / 2
        frame = _frame_gray(video, middle)
        lower = _hard_edges(frame, LOWER_BOTTOM - height, LOWER_BOTTOM)
        upper = _hard_edges(frame, UPPER_BOTTOM - height, UPPER_BOTTOM)
        page["hard_edges"] = {"lower": round(lower, 4), "upper": round(upper, 4)}
        chosen.append(LOWER_BOTTOM)  # the layouts keep this band free (their text and cards end at 1320 px); the edges are measured to report a layout that does not
    return chosen


def burn(video: Path, pages: Sequence[dict[str, Any]], output: Path, *, accent: str = DEFAULT_ACCENT, bottoms: Sequence[int] | None = None, crf: int = 16) -> dict[str, Any]:
    """Draw the pages over the video. The picture is re-encoded (x264, crf 16, yuv420p, faststart); the audio is copied as it is."""
    if not pages:
        raise CaptionBurnError("there are no captions to burn")
    info = probe_stream(video, "v")
    fps = info.get("r_frame_rate", "30/1")
    duration = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(video)], capture_output=True, text=True, check=False).stdout.strip() or 0)
    bottoms = list(bottoms) if bottoms is not None else [LOWER_BOTTOM] * len(pages)
    boxes: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        blank = root / "blank.png"
        Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0)).save(blank)
        segments: list[tuple[float, str]] = []  # (seconds, file)
        cursor = 0.0
        for index, page in enumerate(pages):
            words = page["words"]
            stops = [float(page["start"])] + [float(item["start"]) for item in words[1:]] + [float(page["end"])]
            stops = [max(cursor, min(duration, value)) for value in stops]
            if stops[0] > cursor:
                segments.append((stops[0] - cursor, str(blank)))
            for word_index in range(len(words)):
                span = stops[word_index + 1] - stops[word_index]
                if span <= 0:
                    continue
                image, box = render_page(page, word_index, bottoms[index], accent)
                file = root / f"p{index:03}w{word_index:02}.png"
                image.save(file)
                segments.append((span, str(file)))
                if word_index == 0:
                    boxes.append({"page": index, "box": box, "start": stops[0], "end": stops[-1], "text": " ".join(str(item["word"]) for item in words), "bottom": bottoms[index]})
            cursor = stops[-1]
        if cursor < duration:
            segments.append((duration - cursor, str(blank)))
        listing = root / "captions.txt"
        lines: list[str] = []
        for seconds, file in segments:
            lines.append(f"file '{file}'\nduration {seconds:.4f}")
        lines.append(f"file '{segments[-1][1]}'")
        listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
        graph = f"[1:v]fps={fps},format=rgba[caps];[0:v][caps]overlay=0:0:format=auto:eof_action=pass,format=yuv420p[out]"
        command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-f", "concat", "-safe", "0", "-i", str(listing), "-filter_complex", graph,
                   "-map", "[out]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                   "-t", f"{duration:.4f}", str(output)]
        completed = subprocess.run(command, capture_output=True, text=True, check=False)
        if completed.returncode != 0:
            raise CaptionBurnError(f"ffmpeg could not burn the captions: {completed.stderr.strip()[-800:]}")
    return {"pages": len(pages), "boxes": boxes}


def probe_stream(path: Path, kind: str) -> dict[str, Any]:
    completed = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "stream=codec_name,sample_rate,channels,width,height,r_frame_rate,duration", "-of", "json", str(path)],
                               capture_output=True, text=True, check=False)
    try:
        streams = json.loads(completed.stdout).get("streams") or []
    except json.JSONDecodeError:
        streams = []
    return streams[0] if streams else {}


def duration_of(path: Path) -> float:
    completed = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, check=False)
    try:
        return float(completed.stdout.strip())
    except ValueError as error:
        raise CaptionBurnError(f"the duration of {path.name} cannot be read") from error


def audio_digest(path: Path) -> str:
    """A hash of the encoded audio packets: equal when the audio was copied and not re-encoded."""
    completed = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"], capture_output=True, text=True, check=False)
    return completed.stdout.strip() or hashlib.md5(b"").hexdigest()


def _gray(video: Path, second: float, width: int = 540, height: int = 960) -> bytes:
    return _frame_gray(video, second, width, height)


def verify(source: Path, result: Path, report: dict[str, Any]) -> dict[str, Any]:
    """The checks of the burned video, from the files: duration, the audio stream, caption pixels in the cue intervals and the box of every caption inside the frame."""
    before, after = duration_of(source), duration_of(result)
    audio_in, audio_out = probe_stream(source, "a"), probe_stream(result, "a")
    video_in, video_out = probe_stream(source, "v"), probe_stream(result, "v")
    boxes = [item for item in report["boxes"]]
    outside = []
    for item in boxes:
        box = item["box"]
        if box is None or box[0] < SIDE_MARGIN / 2 or box[2] > WIDTH - SIDE_MARGIN / 2 or box[3] > HEIGHT - PLATFORM_BOTTOM:
            outside.append({"text": item["text"], "box": box})
    # pixels: the box of a caption must differ between the source and the result in the middle of its interval
    sampled = [boxes[round(index * (len(boxes) - 1) / max(1, min(8, len(boxes)) - 1))] for index in range(min(8, len(boxes)))] if boxes else []
    unchanged = []
    for item in sampled:
        box = item["box"]
        if box is None:
            unchanged.append({"text": item["text"], "changed": 0.0})
            continue
        middle = (item["start"] + item["end"]) / 2
        a, b = _gray(source, middle), _gray(result, middle)
        left, top, right, bottom = (box[0] // 2, box[1] // 2, box[2] // 2, box[3] // 2)
        changed = total = 0
        if a and b:
            for row in range(top, bottom):
                for column in range(left, right):
                    total += 1
                    if abs(a[row * 540 + column] - b[row * 540 + column]) > 24:
                        changed += 1
        share = changed / total if total else 0.0
        if share < 0.08:
            unchanged.append({"text": item["text"], "changed": round(share, 3)})
    return {
        "duration": {"before": before, "after": after, "same": abs(before - after) <= 0.05},
        "size": {"before": [video_in.get("width"), video_in.get("height")], "after": [video_out.get("width"), video_out.get("height")]},
        "audio": {"before": [audio_in.get("codec_name"), audio_in.get("sample_rate")], "after": [audio_out.get("codec_name"), audio_out.get("sample_rate")],
                  "same_stream": bool(audio_in) and audio_in.get("codec_name") == audio_out.get("codec_name") and audio_in.get("sample_rate") == audio_out.get("sample_rate") and audio_digest(source) == audio_digest(result)},
        "pixels": {"sampled": len(sampled), "unchanged": unchanged},
        "frame": {"outside": outside, "captions": len(boxes)},
    }
