"""Videos drawn from scene cards: one set of units on one stage, and a verb per scene that says where they go.

A card is the source of the video. It says the verb, its quantities, the words on the screen and what is spoken. The colours are not in the card:
each one has one meaning in every video. The frames are drawn by HyperFrames on the Atom Server.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import shutil
import struct
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Callable, Mapping

from atom_media import score
from atom_media.errors import MediaError
from atom_media.hyperframes import HYPERFRAMES_DIR, REPOSITORY

COLOURS = {"base": "#636366", "good": "#2997ff", "bad": "#f5f5f7", "accent": "#2997ff"}  # white and grey, and one blue for what is solved or looked at
GROUNDS = {"black": ("#000000", "#000000"), "navy": ("#000000", "#000000")}  # cards of before keep working; both are drawn black
SHAPES = ("box", "sphere")
TONES = ("base", "good", "bad", "accent")
MOST_UNITS = 160
# what a verb needs besides the words
VERBS: dict[str, tuple[str, ...]] = {"statement": (), "count": ("n",), "gap": ("n", "have"), "flood": ("n",), "fill": ("n", "have"), "share": ("n", "lit"), "queue": ("n", "stations"), "line": (), "one": (),
                                     "logo": ("word",), "stack": ("layers",), "bars": ("items",), "card": ("title", "body"),
                                     "code": ("lines",), "chart": ("items",), "blocks": ("layers",), "ring": ("layers",),
                                     "steps": ("items",), "versus": ("items",), "lanes": ("items",), "status": ("items",), "bento": ("items",)}
CAMERAS = ("push",)
WORD_VERBS = {"logo": 10}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:%|percent\b)", re.I)
MOST_WORDS = 75  # about 35 s of speech with its pauses


def _set_problems(scene: Mapping[str, Any]) -> list[str]:
    """What keeps a set piece from being drawn."""
    verb, found = scene["verb"], []
    if verb in WORD_VERBS:
        word = scene.get("word")
        if not isinstance(word, str) or not word.strip() or len(word) > WORD_VERBS[verb]:
            found.append(f"`word` is a text of at most {WORD_VERBS[verb]} characters.")
    if verb in ("stack", "blocks", "ring"):
        layers = scene.get("layers")
        if not isinstance(layers, list) or not {"stack": 3, "blocks": 2, "ring": 2}[verb] <= len(layers) <= {"stack": 4, "blocks": 6, "ring": 6}[verb] or not all(isinstance(item, str) and 0 < len(item) <= 22 for item in layers):
            found.append("`layers` is 3 or 4 texts for stack and 2 to 6 for blocks and ring, of at most 22 characters.")
    if verb in ("bars", "chart"):
        items = scene.get("items")
        if (not isinstance(items, list) or not 2 <= len(items) <= 5
                or not all(isinstance(item, dict) and 0 < len(str(item.get("label", ""))) <= 24 and isinstance(item.get("value"), (int, float)) and item["value"] >= 0 for item in items)):
            found.append("`items` is 2 to 5 objects with a `label` (24 characters) and a `value` of 0 or more.")
    if verb == "code":
        lines = scene.get("lines")
        if not isinstance(lines, list) or not 1 <= len(lines) <= 6 or not all(isinstance(item, str) and len(item) <= 34 for item in lines):
            found.append("`lines` is 1 to 6 texts of at most 34 characters.")
    if verb == "versus":
        items = scene.get("items")
        if not isinstance(items, list) or len(items) != 2 or not all(isinstance(item, dict) and 0 < len(str(item.get("label", ""))) <= 24 and 0 < len(str(item.get("value", ""))) <= 16 for item in items):
            found.append("`items` of `versus` is 2 objects with a `label` (24 characters) and a `value` (16 characters).")
    if verb == "lanes":
        items = scene.get("items")
        if (not isinstance(items, list) or len(items) != 2 or not all(isinstance(item, dict) and 0 < len(str(item.get("label", ""))) <= 16 and isinstance(item.get("steps"), list)
                and 2 <= len(item["steps"]) <= 4 and all(isinstance(step, str) and 0 < len(step) <= 18 for step in item["steps"]) for item in items)):
            found.append("`items` of `lanes` is 2 objects (before, after) with a `label` (16 characters) and `steps` (2 to 4 names of 18 characters).")
    if verb == "status":
        items = scene.get("items")
        if not isinstance(items, list) or len(items) != 2 or not all(isinstance(item, dict) and 0 < len(str(item.get("label", ""))) <= 26 and 0 < len(str(item.get("value", ""))) <= 16 for item in items):
            found.append("`items` of `status` is 2 objects (the claim, the record) with a `label` (26 characters) and a `value` (16 characters).")
    if verb == "bento":
        items = scene.get("items")
        if not isinstance(items, list) or len(items) not in (3, 4) or not all(isinstance(item, dict) and 0 < len(str(item.get("value", ""))) <= 10 and 0 < len(str(item.get("label", ""))) <= 30 for item in items):
            found.append("`items` of `bento` is 3 or 4 objects with a `value` (10 characters) and a `label` (30 characters).")
    accent = str(scene.get("accent", ""))
    if accent and (len(accent) > 24 or accent.lower() not in " ".join(str(scene.get("big", "")).split()).lower()):
        found.append("`accent` is words of `big`, as they are written there (24 characters at most).")
    stop = scene.get("stop")
    if stop is not None and (verb != "line" or not isinstance(stop, int) or not 0 <= stop < len(scene.get("gates") or [])):
        found.append("`stop` is only for `line`: the position in `gates` of the closed one, from 0.")
    if len(str(scene.get("hub", ""))) > 16:
        found.append("`hub` has at most 16 characters.")
    if verb == "steps":
        items = scene.get("items")
        if not isinstance(items, list) or not 2 <= len(items) <= 6 or not all(isinstance(item, dict) and 0 < len(str(item.get("label", ""))) <= 26 and len(str(item.get("by", ""))) <= 8 for item in items):
            found.append("`items` of `steps` is 2 to 6 objects with a `label` (26 characters) and `by` (8 characters).")
    for key, most, limit in (("tags", 3, 16), ("chips", 3, 16), ("checks", 3, 28), ("gates", 5, 16)):
        value = scene.get(key)
        if value is not None and (not isinstance(value, list) or not 1 <= len(value) <= most or not all(isinstance(item, str) and 0 < len(item) <= limit for item in value)):
            found.append(f"`{key}` is 1 to {most} texts of at most {limit} characters.")
    for key, limit in (("fix", 30), ("mark", 8)):
        if len(str(scene.get(key, ""))) > limit:
            found.append(f"`{key}` has at most {limit} characters.")
    if len(str(scene.get("label", ""))) > 26:
        found.append("`label` has at most 26 characters.")
    if verb == "card":
        for key, limit in (("title", 28), ("body", 110)):
            if not 0 < len(str(scene.get(key, ""))) <= limit:
                found.append(f"`{key}` is a text of at most {limit} characters.")
    return found


def problems(cards: object, source: str) -> list[str]:
    """Every way in which the cards cannot be drawn or say what the source does not, one sentence each."""
    if not isinstance(cards, dict) or not isinstance(cards.get("scenes"), list):
        return ["The cards must be an object with a `scenes` array."]
    found: list[str] = []
    theme = cards.get("theme") if isinstance(cards.get("theme"), dict) else {}
    if theme.get("ground") not in GROUNDS or theme.get("shape") not in SHAPES:  # type: ignore[union-attr]
        found.append(f"`theme.ground` is one of {', '.join(GROUNDS)} and `theme.shape` one of {', '.join(SHAPES)}.")
    if len(str(cards.get("note", ""))) > 80:
        found.append("`note` is one short line: at most 80 characters.")
    units = cards.get("units")
    if not isinstance(units, int) or not 1 <= units <= MOST_UNITS:
        return [*found, f"`units` is a whole number from 1 to {MOST_UNITS}."]
    scenes = cards["scenes"]
    if not 4 <= len(scenes) <= 8:
        found.append(f"Write 4 to 8 scenes; there are {len(scenes)}.")
    illustration = str(cards.get("note", "")).startswith("Illustration")
    stated = {item.replace(",", ".") for item in NUMBER.findall(source)}
    for number, scene in enumerate(scenes, 1):
        name = f"scene {number}"
        if not isinstance(scene, dict) or scene.get("verb") not in VERBS:
            found.append(f"{name}: `verb` is one of {', '.join(VERBS)}.")
            continue
        found.extend(f"{name}: {item}" for item in _set_problems(scene))
        for key in VERBS[scene["verb"]]:
            if key in ("word", "layers", "items", "title", "body", "lines"):
                continue
            value = scene.get(key)
            if not isinstance(value, int) or value < 0 or (key == "n" and not 1 <= value <= units):
                found.append(f"{name}: `{key}` is a whole number, and `n` is at most `units`.")
        if scene["verb"] in ("gap", "fill") and isinstance(scene.get("have"), int) and isinstance(scene.get("n"), int) and scene["have"] >= scene["n"]:
            found.append(f"{name}: `have` is less than `n`.")
        if scene["verb"] == "queue" and isinstance(scene.get("n"), int) and isinstance(scene.get("stations"), int) and scene["n"] < 3 * scene["stations"]:
            found.append(f"{name}: a `queue` needs at least 3 units a station to be seen; for one thing on its way use `steps`.")
        if scene["verb"] == "queue" and scene.get("stations") not in (2, 3, 4, 5):
            found.append(f"{name}: `stations` is 2 to 5.")
        words = str(scene.get("say", "")).split()
        if not 3 <= len(words) <= 18:
            found.append(f"{name}: `say` has 3 to 18 words.")
        for key, limit in (("kicker", 40), ("big", 40), ("sub", 60), ("cta", 60)):
            if len(str(scene.get(key, ""))) > limit:
                found.append(f"{name}: `{key}` has at most {limit} characters.")
        if scene.get("count") is None and not str(scene.get("big", "")).strip() and scene["verb"] not in (*WORD_VERBS, "card", "code"):
            found.append(f"{name}: write `big`, or a `count` for a figure.")
        if scene.get("camera") not in (None, *CAMERAS):
            found.append(f"{name}: `camera` is one of {', '.join(CAMERAS)}.")
        if scene.get("tone") not in (None, *TONES):
            found.append(f"{name}: `tone` is one of {', '.join(TONES)}.")
        # Every figure that is shown or said is one the source states. An illustration may invent quantities, never a percentage.
        shown = " ".join(str(scene.get(key, "")) for key in ("say", "kicker", "big", "sub"))
        if scene.get("count") is not None:
            shown += f" {scene['count']}{scene.get('suffix', '')}"
        shown += " " + " ".join(str(scene.get(key, "")) for key in ("word", "title", "body", "label", "hub", "fix", "mark"))
        shown += " " + " ".join(str(item) for key in ("tags", "chips", "checks", "gates") for item in scene.get(key) or [])
        shown += " " + " ".join(str(item) for key in ("layers", "lines") for item in scene.get(key) or [] if isinstance(item, str))
        for item in scene.get("items") or []:
            if isinstance(item, dict):
                shown += f" {item.get('label', '')} {item.get('text', item.get('value', ''))} {' '.join(map(str, item.get('steps') or []))}"
        figures = PERCENT.findall(shown) if illustration else NUMBER.findall(shown)
        unknown = sorted({item.replace(",", ".") for item in figures} - stated)
        if unknown:
                found.append(f"{name}: the figure {', '.join(unknown)} is not in the newsletter. Remove it, or make the whole video an illustration (`note` starts with \"Illustration\").")
    verbs = [scene.get("verb") for scene in scenes if isinstance(scene, dict)]
    found.extend(f"scenes {i} and {i + 1} both use `{verb}`: the picture would not change. Merge them or choose another verb." for i, (verb, following) in enumerate(zip(verbs, verbs[1:]), 1) if verb == following and verb in ("line", "one", "flood", "count"))
    total = sum(len(str(scene.get("say", "")).split()) for scene in scenes if isinstance(scene, dict))
    if total > MOST_WORDS:
        found.append(f"The video is too long: {total} spoken words in all, {MOST_WORDS} at most.")
    return found


OPENINGS = ("statement", "versus", "count")
UNIT_VERBS = ("count", "gap", "flood", "fill", "share", "queue", "line", "one")
COUNTED = re.compile(r"(\d+)\s+(?:stages|steps|layers)", re.I)


def _words(value: object) -> set[str]:
    return set(re.findall(r"[a-z0-9%]+", str(value).lower()))


def story_problems(cards_: Mapping[str, Any], story: Mapping[str, Any]) -> list[str]:
    """What keeps the cards from telling the story: the rules of the narrative, not of the drawing."""
    scenes = [scene for scene in cards_.get("scenes") or [] if isinstance(scene, dict)]
    beats = [str(beat.get("id")) for beat in story.get("beats") or [] if isinstance(beat, dict)]
    found: list[str] = []
    if [str(scene.get("beat")) for scene in scenes] != beats:
        found.append(f"One scene for each beat, in order, with `beat`: {', '.join(beats)}.")
    wanted = cards_.get("wanted")
    if wanted is not None and (not isinstance(wanted, list) or len(wanted) > 3 or not all(isinstance(item, str) and len(item) <= 100 for item in wanted)):
        found.append("`wanted` is at most 3 texts of at most 100 characters.")
    theme = cards_.get("theme") or {}
    from atom_media import library
    style = library.styles().get(str(theme.get("style")))
    if not style:
        found.append(f"`theme.style` is one of {', '.join(library.styles())}.")
    elif any(theme.get(key) != value for key, value in style["theme"].items()):
        found.append(f"the style `{style['name']}` has " + " and ".join(f"`theme.{key}` {value}" for key, value in style["theme"].items()) + ".")
    elif not str(theme.get("why", "")).strip():
        found.append("`theme.why` says in one line why this style fits this newsletter.")
    if sum(bool(scene.get("chips")) for scene in scenes) > 1:
        found.append("`chips` in one scene at most: a frame says one thing.")
    for number, scene in enumerate(scenes, 1):
        point, say = str(scene.get("kicker", "")).strip(), str(scene.get("say", "")).strip()
        if not 0 < len(point.split()) <= 3 or len(point) > 24:
            found.append(f"scene {number}: `kicker` names the point of the scene in 1 to 3 words (\"The problem\", \"The fix\").")
        if not say.endswith((".", "?", "!")) or len(say.split()) > 15:
            found.append(f"scene {number}: `say` is one whole sentence of at most 15 words, ending with a full stop or a question mark.")
        if len(str(scene.get("big", "")).split()) > 6:
            found.append(f"scene {number}: `big` has at most 6 words.")
    if scenes and scenes[0].get("verb") not in OPENINGS:
        found.append(f"The first scene opens with one of {', '.join(OPENINGS)}.")
    if scenes and (scenes[-1].get("verb") not in ("one", "logo") or not scenes[-1].get("cta")):
        found.append("The last scene is `one` or `logo`, with `cta`.")
    if sum(scene.get("verb") in UNIT_VERBS for scene in scenes) < 2:
        found.append(f"At least two scenes move the units ({', '.join(UNIT_VERBS)}), so that one thing is followed.")
    for number, scene in enumerate(scenes, 1):
        said = _words(scene.get("say"))
        for key in ("big", "title", "body", "sub"):
            shown = _words(scene.get(key, ""))
            if len(shown) >= 5 and said and len(shown & said) / len(shown) > 0.85:
                found.append(f"scene {number}: `{key}` repeats what is spoken. Say it shorter or say something else.")
        text = " ".join(str(scene.get(key, "")) for key in ("say", "kicker", "big", "title"))
        listed = scene.get("layers") or scene.get("lines") or (scene.get("items") if scene.get("verb") == "steps" else None)
        counted = COUNTED.search(text)
        if counted and isinstance(listed, list) and len(listed) != int(counted.group(1)):
            found.append(f"scene {number}: it says {counted.group(1)} and lists {len(listed)}.")
    for number, scene in enumerate(scenes, 1):
        verb = scene.get("verb")
        if verb == "one" and not (scene.get("label") and scene.get("checks")):
            found.append(f"scene {number}: `one` shows what was resolved: give `label` (the thing followed) and `checks` (1 to 3 places where it is checked).")
        if verb == "line" and not scene.get("gates"):
            found.append(f"scene {number}: `line` names its checkpoints: give `gates`, 1 to 3 names.")
        values = [item.get("value") for item in scene.get("items") or [] if isinstance(item, dict)]
        if verb in ("bars", "chart") and len(values) > 1 and len(set(map(str, values))) == 1:
            found.append(f"scene {number}: `{verb}` compares amounts and these are all the same: use `versus`, `status` or `steps`.")
        if verb == "ring" and not scene.get("hub"):
            found.append(f"scene {number}: `ring` says what the names go round: give `hub`.")
        if verb == "flood" and not (scene.get("tags") and scene.get("hub")):
            found.append(f"scene {number}: `flood` says what piles up: give `tags`, 2 or 3 names, and `hub`, the name of what they pile into.")
        if verb not in ("logo",) and scene.get("count") is None and not str(scene.get("big", "")).strip():
            found.append(f"scene {number}: write `big`; a frame with only a small label over its objects says little.")
    return found


def annotate(sheet: Path, notes: list[str]) -> None:
    """The findings of the review written under the frames, so that the person who approves sees them."""
    from PIL import Image, ImageDraw, ImageFont

    notes = [note.replace("\u2260", "!=").replace("\u2713", "v") for note in notes]
    image = Image.open(sheet).convert("RGB")
    font = ImageFont.load_default(size=28)
    width = max(30, image.width // 15)
    lines: list[str] = []
    for note in notes or ["The reviewer found no defects."]:
        words, line = note.split(), ""
        for word in words:
            if len(line) + len(word) + 1 > width:
                lines.append(line)
                line = "    " + word
            else:
                line = f"{line} {word}" if line else word
        lines.append(line)
    board = Image.new("RGB", (image.width, image.height + 24 + 38 * len(lines)), "white")
    board.paste(image, (0, 0))
    draw = ImageDraw.Draw(board)
    for index, line in enumerate(lines):
        draw.text((20, image.height + 12 + 38 * index), line, fill="black", font=font)
    board.save(sheet)


def preview(cards_: Mapping[str, Any], out: Path, workspace: Path) -> int:
    """One frame of every scene, tiled in `sheet.png` beside `cards.json`, drawn on this machine. Returns how many frames."""
    seconds = [max(1.6, len(str(scene.get("say", "")).split()) / 2.4) for scene in cards_["scenes"]]
    video, duration = timed(cards_, seconds)
    project = build_project(video, duration, workspace / "preview-project")
    ends = [video["scenes"][i + 1]["at"] if i + 1 < len(video["scenes"]) else duration for i in range(len(video["scenes"]))]
    times = [round(scene["at"] + (end - scene["at"]) * 0.82, 2) for scene, end in zip(video["scenes"], ends)]
    shots = workspace / "shots"
    executable = HYPERFRAMES_DIR / "node_modules" / ".bin" / "hyperframes"
    done = subprocess.run([str(executable), "snapshot", str(project), "--at", ",".join(str(t) for t in times), "--no-end", "-o", str(shots)], capture_output=True, text=True, check=False, timeout=600)
    frames = sorted(shots.glob("frame-*.png"))
    if done.returncode != 0 or len(frames) != len(times):
        raise MediaError(f"The preview could not be drawn: {(done.stderr or done.stdout).strip()[-600:]}")
    out.mkdir(parents=True, exist_ok=True)
    columns = min(4, len(frames))
    layout = "|".join(f"{(i % columns) * 390}_{(i // columns) * 693}" for i in range(len(frames)))
    inputs = [value for frame in frames for value in ("-i", str(frame))]
    graph = ";".join(f"[{i}:v]scale=384:683,pad=390:693:3:5:white[v{i}]" for i in range(len(frames))) + ";" + "".join(f"[v{i}]" for i in range(len(frames))) + f"xstack=inputs={len(frames)}:layout={layout}:fill=white"
    tiled = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, "-frames:v", "1", str(out / "sheet.png")], capture_output=True, text=True, check=False, timeout=300)
    if tiled.returncode != 0:
        raise MediaError(f"The frames could not be put together: {tiled.stderr.strip()[-600:]}")
    (out / "cards.json").write_text(json.dumps(cards_, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(frames)


def timed(cards: Mapping[str, Any], seconds: list[float]) -> tuple[dict[str, Any], float]:
    """The cards with the time of each scene, from the length of its spoken line, and the colours of the ground; with the length of the video."""
    result = json.loads(json.dumps(cards))
    ground, rim = GROUNDS[result["theme"]["ground"]]
    result["theme"] = {"bg": ground, "rim": rim, "shape": result["theme"]["shape"], "colors": COLOURS}
    clock = 0.3
    for index, (scene, length) in enumerate(zip(result["scenes"], seconds)):
        scene["at"] = 0 if index == 0 else round(clock - 0.15, 2)
        scene["voice"] = [round(clock, 2), round(length, 2)]
        scene.setdefault("cols", min(10, max(4, math.ceil(math.sqrt(scene.get("n") or 100)))))  # few units are drawn large
        # a breath between ideas, and a longer one before the last: the line that closes is heard on its own
        clock += length + float(scene.get("pause", 0.8 if index == len(result["scenes"]) - 2 else 0.4))
    return result, round(clock + 1.0, 2)


def sound(video: Mapping[str, Any], duration: float, output: Path) -> None:
    """The effects of a video, one kind for each verb, synthesized: no licence, and the same cards give the same sound."""
    rate = 48000
    buffer = [0.0] * int(rate * duration)
    noise = random.Random(3)

    def add(at: float, length: float, value: Callable[[float], float]) -> None:
        start = int(at * rate)
        for i in range(int(length * rate)):
            if 0 <= start + i < len(buffer):
                buffer[start + i] += value(i / rate)

    def hit(at: float) -> None:
        add(at, 0.9, lambda x: 0.3 * math.sin(2 * math.pi * (50 * x + 40 * (1 - math.exp(-x * 18)) / 18)) * math.exp(-x * 6))

    def tick(at: float, pitch: float, gain: float = 0.09) -> None:
        add(at, 0.06, lambda x: gain * math.sin(2 * math.pi * pitch * x) * math.exp(-x * 95))

    for scene in video["scenes"]:
        at, verb = scene["at"] + 0.05, scene["verb"]
        if scene is video["scenes"][0] or scene is video["scenes"][-1]:
            hit(at)
        if verb in ("count", "share"):
            for i in range(30):
                tick(at + i * 0.03, 1400 + i * 25)
        if verb in ("flood", "queue"):
            for i in range(40):
                tick(at + (i / 40) ** 0.8 * 2.0, 900 + noise.random() * 900)
        if verb == "fill":
            for i in range(min(40, scene["n"] - scene["have"])):
                tick(at + 0.25 + i * 0.06, 620 + i * 22, 0.12)
        if verb in ("stack", "bars", "chart", "blocks", "code", "steps", "versus"):
            for i in range(len(scene.get("layers") or scene.get("items") or scene.get("lines") or [])):
                tick(at + 0.8 + i * 0.3, 700 + i * 120, 0.14)
        if verb in ("one", "line", "logo", "card", "ring"):
            add(at, 2.4, lambda x: sum(0.06 * math.sin(2 * math.pi * f * x) for f in (261.6, 329.6, 392.0, 523.3)) * min(1.0, x * 20) * math.exp(-x * 1.3))
    with wave.open(str(output), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32000)) for v in buffer))


ADDONS = ("geometries/TextGeometry.js", "geometries/RoundedBoxGeometry.js", "loaders/FontLoader.js", "postprocessing/EffectComposer.js", "postprocessing/RenderPass.js", "postprocessing/OutputPass.js")
IMPORT = re.compile(r"""(from\s+)(['"])([^'"]+)\2""")


def _copy_addons(source: Path, assets: Path) -> None:
    """The post-processing of three.js and every file it imports, with the bare `three` import pointed at the copy of the project."""
    pending, seen = list(ADDONS), set()
    while pending:
        relative = pending.pop()
        if relative in seen:
            continue
        seen.add(relative)
        origin = source / relative
        if not origin.is_file():
            raise MediaError(f"The cards engine needs {origin}")
        text = origin.read_text(encoding="utf-8")
        for match in IMPORT.finditer(text):
            if match.group(3).startswith("."):
                pending.append(os.path.normpath(os.path.join(os.path.dirname(relative), match.group(3))).replace(os.sep, "/"))
        up = "../" * (relative.count("/") + 1)
        target = assets / "jsm" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(IMPORT.sub(lambda match: f"{match.group(1)}'{up}three.module.min.js'" if match.group(3) == "three" else match.group(0), text), encoding="utf-8")


def build_project(video: Mapping[str, Any], duration: float, project: Path) -> Path:
    """A self-contained HyperFrames project that draws the cards on its one timeline."""
    assets = project / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    three = HYPERFRAMES_DIR / "node_modules" / "three"
    copies = {"gsap.min.js": HYPERFRAMES_DIR / "node_modules/gsap/dist/gsap.min.js", "three.module.min.js": three / "build/three.module.min.js",
              "three.core.min.js": three / "build/three.core.min.js", "THREE-LICENSE.txt": three / "LICENSE", "cards-engine.js": REPOSITORY / "media-blocks/cards-engine.js",
              "cards-sets.js": REPOSITORY / "media-blocks/cards-sets.js"}
    for name, source in copies.items():
        if not source.is_file():
            raise MediaError(f"The cards engine needs {source}")
        shutil.copyfile(source, assets / name)
    for name, folder in (("RoundedBoxGeometry.js", "geometries"), ("RoomEnvironment.js", "environments")):
        text = (three / "examples" / "jsm" / folder / name).read_text(encoding="utf-8")
        (assets / name).write_text(text.replace("from 'three';", "from './three.module.min.js';"), encoding="utf-8")
    _copy_addons(three / "examples" / "jsm", assets)
    font = three / "examples" / "fonts" / "helvetiker_bold.typeface.json"
    if not font.is_file():
        raise MediaError(f"The cards engine needs {font}")
    (assets / "font.js").write_text("export default " + font.read_text(encoding="utf-8") + ";\n", encoding="utf-8")
    css = (REPOSITORY / "media-blocks/cards-engine.css").read_text(encoding="utf-8")
    encoded = json.dumps(video, ensure_ascii=False).replace("<", "\\u003c")
    (project / "index.html").write_text(
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080,height=1920"><style>{css}</style><script src="assets/gsap.min.js"></script></head><body>'
        f'<div id="root" data-hf-root data-composition-id="atom-cards" data-start="0" data-duration="{duration:.4f}" data-fps="30" data-width="1080" data-height="1920"></div>'
        f"<script>window.__cards={encoded};window.__timelines=window.__timelines||{{}};"
        f"const tl=gsap.timeline({{paused:true}});tl.to({{}},{{duration:{duration:.4f}}});tl.eventCallback('onUpdate',()=>window.seek&&window.seek(tl.time()));"
        "window.__timelines['atom-cards']=tl;</script><script type=\"module\" src=\"assets/cards-engine.js\"></script></body></html>", encoding="utf-8")
    return project


def overlaps(project: Path, video: Mapping[str, Any], duration: float) -> list[str]:
    """Units that sit on each other when a scene has settled, measured in a browser."""
    times = [(scene["at"], video["scenes"][i + 1]["at"] - 0.05 if i + 1 < len(video["scenes"]) else duration - 0.05) for i, scene in enumerate(video["scenes"])]
    done = subprocess.run(["node", str(REPOSITORY / "media-blocks/cards-check.cjs"), str(HYPERFRAMES_DIR / "node_modules" / "puppeteer"), str(project / "index.html"), json.dumps([end for _, end in times])],
                          capture_output=True, text=True, check=False, timeout=300)
    if done.returncode != 0:
        raise MediaError(f"The cards could not be measured: {done.stderr.strip()[-600:]}")
    return [f"scene {i + 1}: {count} things overlap" for i, count in enumerate(json.loads(done.stdout)) if count]


# a node that drops for a moment is tried again; any other failure is not
TRANSIENT = ("Cannot connect", "timed out", "Connection reset", "Connection refused", "Host is down")
RETRY_PAUSES = (10.0, 30.0, 90.0)
MUSIC_GAIN = 0.42
# the narrator stays the same; this only finishes the recording: less mud, softer esses, a little warmth and air, two gentle
# compressors so that no word drops, and a very small room so that the voice does not sound pasted on
VOICE_CHAIN = ("highpass=f=70,equalizer=f=240:t=q:w=1.1:g=-2.5,equalizer=f=120:t=q:w=0.9:g=1.5,deesser=i=0.35:m=0.5:f=0.5,aexciter=amount=1.1:drive=4:freq=6500,"
               "equalizer=f=3000:t=q:w=1.2:g=1.8,acompressor=threshold=0.125:ratio=2:attack=20:release=250:makeup=1.4,acompressor=threshold=0.25:ratio=3:attack=4:release=90,"
               "aecho=1:0.94:19|31:0.06|0.035")


def patient(work: Callable[[], Any], sleep: Callable[[float], None] = time.sleep) -> Any:
    """What `work` returns, trying again after a pause when the connection to the node failed."""
    for pause in (*RETRY_PAUSES, None):
        try:
            return work()
        except Exception as error:  # the client and the media errors carry the cause in their text
            if pause is None or not any(text in str(error) for text in TRANSIENT):
                raise
            sleep(pause)


def unhurried(path: Path, tempo: float = 0.95) -> None:
    """The same voice, a little slower, without changing its pitch."""
    slower = path.with_suffix(".slow.wav")
    done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(path), "-af", f"atempo={tempo}", "-c:a", "pcm_s16le", str(slower)], capture_output=True, text=True, check=False, timeout=120)
    if done.returncode != 0 or not slower.is_file():
        raise MediaError(f"ffmpeg could not pace the voice: {done.stderr.strip()[-600:]}")
    slower.replace(path)


def render(cards: Mapping[str, Any], workspace: Path, speak: Callable[[str, Path], None], draw: Callable[[Path, Path], Mapping[str, Any]],
           music: Callable[[float, Path], None] | None = None) -> tuple[Path, dict[str, Any]]:
    """The video of the cards: each line spoken (`speak`), the frames drawn (`draw`), the sound mixed under them. Returns it with its report."""
    workspace.mkdir(parents=True, exist_ok=True)
    voices: list[Path] = []
    seconds: list[float] = []
    for number, scene in enumerate(cards["scenes"], 1):
        path = workspace / f"voice-{number}.wav"
        patient(lambda: speak(str(scene["say"]), path))
        if number in (1, len(cards["scenes"])):
            unhurried(path)  # the opening and the closing are said a little slower than the rest
        with wave.open(str(path)) as audio:
            seconds.append(audio.getnframes() / audio.getframerate())
        voices.append(path)
    video, duration = timed(cards, seconds)
    for scene, voice in zip(video["scenes"], voices):
        scene["speech"] = [[round(scene["voice"][0] + a, 3), round(scene["voice"][0] + b, 3)] for a, b in score.speech(voice)]
    project = build_project(video, duration, workspace / "cards-project")
    found = overlaps(project, video, duration)
    if found:
        raise MediaError("; ".join(found))
    silent, effects, output = workspace / "silent.mp4", workspace / "effects.wav", workspace / "cards-video.mp4"
    drawn = patient(lambda: draw(project, silent))
    sound(video, duration, effects)
    inputs = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(silent), "-i", str(effects)]
    for voice in voices:
        inputs += ["-i", str(voice)]
    bed = workspace / "music.wav"
    if music is not None:
        patient(lambda: music(duration + 0.5, bed))
    else:
        score.compose(video, duration, bed)
    inputs += ["-i", str(bed)]
    chain = ";".join(f"[{i + 2}:a]adelay={int(scene['voice'][0] * 1000)}[v{i}]" for i, scene in enumerate(video["scenes"]))
    # the voice is cleaned and evened out; the music makes room for it while it speaks and comes back in the pauses
    spoken = "".join(f"[v{i}]" for i in range(len(voices))) + f"amix=inputs={len(voices)}:normalize=0,{VOICE_CHAIN},apad,atrim=duration={duration},asplit=2[say][key]"
    mix = (f"{chain};{spoken};[{len(voices) + 2}:a]aresample=48000,volume={MUSIC_GAIN}[bed];[bed][key]sidechaincompress=threshold=0.03:ratio=5:attack=40:release=450[m];"
           "[1:a]volume=0.3[fx];[fx][say][m]amix=inputs=3:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5[a]")
    done = subprocess.run([*inputs, "-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-ar", "48000", "-c:a", "aac", "-movflags", "+faststart", str(output)], capture_output=True, text=True, check=False, timeout=600)
    if done.returncode != 0:
        raise MediaError(f"ffmpeg could not mix the sound: {done.stderr.strip()[-600:]}")
    silent.unlink(missing_ok=True)
    report = {"schema": "atom.cards-report/v1", "seconds": duration, "scenes": len(video["scenes"]), "overlaps": 0, "render": {key: drawn.get(key) for key in ("provider", "render_elapsed_ms")}}
    return output, report
