"""Finish a video in its composition: the captions, the motion, the graphics and the end card are drawn with the scenes by HyperFrames, in one render.

The captions were burned on top of a finished video, so no layout knew where they were. Here the same timed words go into the composition. The voice, the music and the
pictures are those of the video that was approved: only the picture is drawn again. This module is the engine and has no design of its own: how a video looks is the `design`
folder of the Skill video.finishing of the set of definitions, and what may be chosen comes from `layout.finishing` of the composition profile."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping, Sequence

from atom_media import caption_burn, recipes, story_thread
from atom_media.errors import MediaError
from atom_media.hyperframes import HYPERFRAMES_DIR, build_hyperframes_project, hyperframes_executable

MEASURE_SCRIPT = Path(__file__).resolve().parent / "measure_layout.js"
DEFAULT_MINIMUM_TEXT_PX = 28
RENDER_TIMEOUT_SECONDS = 1200


class FinishingError(MediaError):
    pass


def settings(layout: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The finishing of a composition profile (`layout.finishing`), or None when the profile has none."""
    found = (layout or {}).get("finishing")
    return dict(found) if isinstance(found, Mapping) and found.get("variants") else None


def _title(bundle: Path, fallback: str) -> str:
    source = bundle / "source.md"
    found = re.search(r"^#\s+(.+)$", source.read_text(encoding="utf-8"), re.M) if source.is_file() else None
    return found.group(1).strip() if found else fallback


def _split_sentence(words: Sequence[dict[str, Any]], characters: int, open_ended: set[str]) -> list[list[dict[str, Any]]]:
    """A sentence cut into pages as a whole, not filled from the left: pages of similar length, cut after a comma or before a word that opens a phrase,
    never a word alone when it can be helped and never after a word that the profile says a page does not end with."""
    bare = [str(word["word"]).strip(",;.?!:").lower() for word in words]
    best: list[tuple[float, int]] = [(0.0, 0)]
    for end in range(1, len(words) + 1):
        choices = []
        for start in range(end - 1, -1, -1):
            length = len(" ".join(str(item["word"]) for item in words[start:end]))
            if length > characters and end - start > 1:
                break
            cost = 40.0 + max(0, characters - length) ** 2 / 8  # fewer pages, of similar length
            if end - start == 1 and len(words) > 1:
                cost += 120
            if end < len(words):
                if str(words[end - 1]["word"]).rstrip().endswith((",", ";")):
                    cost -= 30
                elif bare[end - 1] in open_ended:
                    cost += 200
                elif bare[end] in open_ended:
                    cost -= 20
            choices.append((best[start][0] + cost, start))
        best.append(min(choices))
    pages, end = [], len(words)
    while end:
        start = best[end][1]
        pages.append(list(words[start:end]))
        end = start
    return pages[::-1]


def caption_pages(words: Sequence[dict[str, Any]], scenes: Sequence[dict[str, Any]], rules: Mapping[str, Any], characters: int) -> list[dict[str, Any]]:
    """Short pages that are read at a glance, without what a headline says word for word. A page does not run into the next sentence or across a pause,
    and a sentence longer than `characters` is cut by phrase."""
    spoken = caption_burn.without_headlines(words, caption_burn.headline_runs(scenes))
    open_ended = {str(item).lower() for item in rules.get("never_end_a_page_with") or []}
    pages: list[list[dict[str, Any]]] = []
    sentence: list[dict[str, Any]] = []
    for index, word in enumerate(spoken):
        sentence.append(word)
        following = spoken[index + 1] if index + 1 < len(spoken) else None
        if following is None or str(word["word"]).rstrip().endswith((".", "?", "!", ":")) or float(following["start"]) - float(word["end"]) > 0.5:
            pages.extend(_split_sentence(sentence, characters, open_ended))
            sentence = []
    made = []
    for index, items in enumerate(pages):
        end = float(items[-1]["end"]) + 0.4
        if index + 1 < len(pages):
            following_start = float(pages[index + 1][0]["start"])
            end = following_start - 0.02 if following_start - float(items[-1]["end"]) < 0.45 else min(end, following_start - 0.02)
        made.append({"words": items, "start": float(items[0]["start"]), "end": end})
    return made


def design_of(definitions: Path) -> Path:
    """The design folder of the Skill video.finishing of a set of definitions."""
    found = sorted(definitions.glob("skills/*/video.finishing/design"))
    if not found:
        raise FinishingError(f"The definitions at {definitions} have no video.finishing design")
    return found[0]


def _thread(bundle: Path, scenes: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The story thread that the blueprint declares, with the state of each scene in order. One that cannot be drawn is left out."""
    blueprint = bundle / "video-blueprint.json"
    declared = json.loads(blueprint.read_text(encoding="utf-8")).get("thread") if blueprint.is_file() else None
    ids = [str(item.get("id")) for item in scenes]
    if declared is None or story_thread.problems(declared, ids):
        return None
    return {**{key: declared[key] for key in story_thread.LIMITS}, "note": "Illustration", "states": [declared["states"][item] for item in ids]}


def build(timeline: Path, words: Sequence[dict[str, Any]], workspace: Path, variant: str, design: Path, rules: Mapping[str, Any] | None = None, config: Mapping[str, Any] | None = None) -> tuple[Path, dict[str, Any]]:
    """The composition of the approved timeline with its finishing layer, in a copy under `workspace`: (project directory, what went into it)."""
    source = timeline if (timeline / "scene.json").is_file() else timeline / "project"
    bundle = workspace / f"finish-{variant}"
    shutil.rmtree(bundle, ignore_errors=True)
    shutil.copytree(source, bundle, ignore=shutil.ignore_patterns("hyperframes-project"), copy_function=shutil.copyfile)
    scene = json.loads((bundle / "scene.json").read_text(encoding="utf-8"))
    style = scene.get("style_profile") or {}
    config = dict(config) if config else settings(style.get("layout"))
    if not config or variant not in config["variants"]:
        raise FinishingError(f"The composition profile has no finishing variant '{variant}'")
    if rules is None:
        resolved = json.loads((bundle / "resolved-media-profile.json").read_text(encoding="utf-8")) if (bundle / "resolved-media-profile.json").is_file() else {}
        rules = (resolved.get("composition_rules") or {}).get("captions") or {}
    project = build_hyperframes_project(bundle)
    caption_burn.use_band(rules.get("band") if isinstance(rules.get("band"), Mapping) else None)
    # a look that asks for one thing at a time shows no captions: the headline is the text of the scene, and the subtitles are delivered as a file
    pages = [] if config["variants"][variant].get("captions") == "none" else caption_pages(words, scene["scenes"], rules, int(config.get("caption_characters", 28)))
    theme = scene.get("theme") or {}
    data = {
        "durations": [float(item["duration_seconds"]) for item in scene["scenes"]], "words": list(words), "pages": pages,
        "metrics": [item.get("metric") if isinstance(item.get("metric"), dict) else None for item in scene["scenes"]],
        "drawn": [item["drawn"] if isinstance(item.get("drawn"), dict) and not recipes.problems(item["drawn"]) else None for item in scene["scenes"]],
        "variant": config["variants"][variant], "texts": config["texts"], "title": _title(bundle, str(scene.get("title") or "")),
        "cta": {"label": "", "detail": "", **(style.get("call_to_action") or {})}, "accent": str(theme.get("accent") or "#ff7757"),
    }
    data["thread"] = _thread(bundle, scene["scenes"])
    css = (design / "style.css").read_text(encoding="utf-8") + f":root{{--cap-top:{caption_burn.top_of_band() + 6}px}}"
    shutil.copyfile(design / "layer.js", project / "atom-finish.js")
    scripts = '<script src="atom-finish.js"></script>'
    if data["thread"]:
        shutil.copyfile(design / "layer-thread.js", project / "atom-thread.js")
        scripts += '<script src="atom-thread.js"></script>'
    recipes_of_design = sorted(path for path in design.glob("*.js") if path.name not in {"layer.js", "layer-thread.js"})
    if any(data["drawn"]):
        three = sorted((HYPERFRAMES_DIR / "node_modules" / "three" / "build").glob("three*.min.js"))
        if not three:
            raise FinishingError("A drawn scene needs the pinned three.js of the HyperFrames runtime")
        for item in [*three, *recipes_of_design]:
            shutil.copyfile(item, project / item.name)
        scripts += "".join(f'<script type="module" src="{item.name}"></script>' for item in recipes_of_design)
    page = (project / "index.html").read_text(encoding="utf-8")
    encoded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    page = page.replace("</style>", css + "</style>", 1).replace("</body>", f'<script>window.__finish={encoded}</script>{scripts}</body>')
    (project / "index.html").write_text(page, encoding="utf-8")
    return project, data


def render(project: Path, audio_from: Path, output: Path) -> None:
    """Draw the composition and put under it the untouched audio of the approved video."""
    executable = hyperframes_executable()
    if not executable:
        raise FinishingError("The pinned HyperFrames CLI is required to finish a video")
    silent = output.with_name(output.stem + "-silent.mp4")
    output.parent.mkdir(parents=True, exist_ok=True)
    for command in ([executable, "render", str(project), "-o", str(silent)],
                    ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(silent), "-i", str(audio_from), "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", str(output)]):
        done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=RENDER_TIMEOUT_SECONDS)
        if done.returncode != 0:
            raise FinishingError(f"{Path(command[0]).name} failed: {(done.stderr or done.stdout).strip()[-1500:]}")
    silent.unlink(missing_ok=True)


def measure(project: Path, data: Mapping[str, Any], content_bottom: int, minimum_text: int) -> dict[str, Any]:
    """What the browser finds in the composition, scene by scene, at the middle and near the end of each: the report that the acceptance of the Stage reads."""
    times, start = [], 0.0
    for scene, seconds in enumerate(data["durations"]):
        # The band of the captions is kept free where captions are shown. A scene without any (its words are the headline) may use it, down to what the platform covers.
        captioned = any(page["start"] < start + seconds and page["end"] > start + 0.5 for page in data.get("pages", []))
        bottom = content_bottom if captioned else caption_burn.LOWER_BOTTOM
        times += [{"scene": scene, "bottom": bottom, "time": round(start + seconds * 0.6, 3)}, {"scene": scene, "bottom": bottom, "time": round(start + max(0.0, seconds - 0.4), 3)}]
        start += seconds
    for page in data.get("pages", []):
        middle, start = (page["start"] + page["end"]) / 2, 0.0
        for scene, seconds in enumerate(data["durations"]):
            if start <= middle < start + seconds:
                times.append({"scene": scene, "bottom": content_bottom, "time": round(middle, 3)})
            start += seconds
    done = subprocess.run(["node", str(MEASURE_SCRIPT), str(HYPERFRAMES_DIR / "node_modules" / "puppeteer"), str(project / "index.html"), json.dumps({"times": times, "content_bottom": content_bottom})],
                          capture_output=True, text=True, check=False, timeout=600)
    if done.returncode != 0:
        raise FinishingError(f"The composition could not be measured: {done.stderr.strip()[-800:]}")
    seen = json.loads(done.stdout)
    scenes = []
    for scene in range(len(data["durations"])):
        moments = [item for item in seen["moments"] if item["scene"] == scene]
        small = sorted({f'"{text["text"]}" at {text["size"]} px' for item in moments for text in item["texts"] if text["size"] < minimum_text})
        scenes.append({"scene": scene + 1, "overlaps": sorted({found for item in moments for found in item["overlaps"]}), "outside": sorted({found for item in moments for found in item["outside"]}),
                       "small_text": small, "wrapped_captions": sorted({f'"{found}" takes two lines' for item in moments for found in item["wrapped"]}), "smallest_text_px": min((text["size"] for item in moments for text in item["texts"]), default=None)})
    return {"scenes": scenes, "errors": seen["errors"], "minimum_text_px": minimum_text, "content_bottom_px": content_bottom}


def captions_seen(video: Path, pages: Sequence[dict[str, Any]], sample: int = 8) -> tuple[int, int]:
    """(pages looked at, pages whose band shows lettering) in the finished video. Lettering is white, or dark on the accent (the word being said, which is all there
    is of a page of one word), so what is counted is bright pixels or hard edges."""
    chosen = [pages[round(index * (len(pages) - 1) / max(1, min(sample, len(pages)) - 1))] for index in range(min(sample, len(pages)))]
    seen = 0
    for page in chosen:
        frame = caption_burn._frame_gray(video, (page["start"] + page["end"]) / 2)
        band = frame[270 * (caption_burn.top_of_band() // 4):270 * (caption_burn.LOWER_BOTTOM // 4)]
        bright = sum(value > 225 for value in band) / len(band) if band else 0.0
        seen += bright > 0.004 or caption_burn._hard_edges(frame, caption_burn.top_of_band(), caption_burn.LOWER_BOTTOM) > 0.004
    return len(chosen), seen
