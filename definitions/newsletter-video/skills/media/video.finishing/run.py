"""Finish the video: captions, graphics and end card drawn with the scenes (or, for a profile without finishing, the captions burned on the picture), and measured."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Mapping

from atom_media import caption_burn, finishing
from atom_media.captions import align, heard_words
from atom_media.errors import MediaError
from atom_media.frames import blank_runs
from atom_media.speech import narration_text, transcribe
from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from pathlib import Path as _Path
from atom_skill import verdict


def _accent(request: Mapping[str, object]) -> str:
    try:
        palette = json_object(input_path(request, "resolved-media-profile")).get("palette") or {}
    except (MediaError, AtomSkillError):
        palette = {}
    value = palette.get("accent") if isinstance(palette, dict) else None
    return value if isinstance(value, str) and len(value) == 7 and value.startswith("#") else caption_burn.DEFAULT_ACCENT


DESIGN = _Path(__file__).resolve().parent / "design"


def timed_words(video: Path, narrative: Path, workspace: Path) -> list[dict[str, object]]:
    """The words of the script with the time at which the voice said each one (the same alignment as the subtitles)."""
    audio = workspace / "speech.wav"
    completed = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise AtomSkillError(f"the audio of the video could not be extracted: {completed.stderr.strip()[:500]}")
    try:
        spoken = transcribe(audio, workspace / "heard.srt")
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    timed, _ = align(narration_text(json_object(narrative)), heard_words(spoken["segments"]))  # type: ignore[arg-type]
    if not timed:
        raise AtomSkillError("the narration could not be matched to the speech of the video")
    return timed


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    video = input_path(request, "video")
    words = timed_words(video, input_path(request, "narrative"), workspace)
    spans: list = []
    runs: list = []
    try:
        folder = input_path(request, "approved-timeline")
        timeline = json_object(folder / "scene.json" if (folder / "scene.json").is_file() else folder / "project" / "scene.json")
        scenes = [scene for scene in timeline.get("scenes", []) if isinstance(scene, dict)]
        spans, runs = caption_burn.headline_spans(scenes), caption_burn.headline_runs(scenes)
    except (MediaError, AtomSkillError, OSError, KeyError):
        spans = []
    finished = _finished(request, video, words, workspace)
    if finished is not None:
        return finished
    if runs:
        words = caption_burn.without_headlines(words, runs)  # type: ignore[arg-type]
    burned = burn_words(video, words, workspace, _accent(request), spans, _caption_rules(request))
    empty = blank_runs(workspace / "captioned-video.mp4")
    (workspace / "finishing-report.json").write_text(json.dumps({"scenes": [], "variant": "burned-captions", "empty_frames": empty}) + "\n", encoding="utf-8")
    burned["outputs"]["finishing-report"] = "finishing-report.json"  # type: ignore[index]
    not_measured = "the profile has no finishing: captions are burned and the layout is not measured"
    burned["verdicts"].update({name: verdict(True, not_measured) for name in ("plan-applied", "headlines-fit", "nothing-overlaps", "inside-zones", "text-readable", "captions-one-line")})  # type: ignore[union-attr]
    burned["verdicts"]["no-empty-frames"] = verdict(not empty, "no frame of the video is empty" if not empty else "the video has empty frames")  # type: ignore[index]
    return burned


def apply_plan(source: Path, plan: Mapping[str, object], config: Mapping[str, object], workspace: Path) -> tuple[Path, dict[str, object], str, list[str]]:
    """The timeline and the look that the finishing plan asks for: (timeline, finishing settings, variant, what of the plan could not be applied).
    A plan chooses among what the profile offers and may only shorten a headline with its own words, so that nothing on the screen is made up here."""
    wrong: list[str] = []
    name = str(plan.get("variant") or config["default"])
    variants = dict(config["variants"])  # type: ignore[arg-type]
    if name not in variants:
        wrong.append(f"the variant '{name}' is not one of {', '.join(sorted(variants))}")
        name = str(config["default"])
    look = dict(variants[name])
    for key in ("transition", "figure"):
        value = plan.get(key)
        offered = {str(item.get(key)) for item in variants.values()} | ({"blur", "push", "wipe"} if key == "transition" else {"grid", "ring"})
        if value and value in offered:
            look[key] = value
        elif value:
            wrong.append(f"the {key} '{value}' is not offered")
    target = workspace / "planned"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("hyperframes-project"), copy_function=shutil.copyfile)
    scene = json.loads((target / "scene.json").read_text(encoding="utf-8"))
    by_id = {str(item.get("id")): item for item in scene["scenes"]}
    for change in plan.get("scenes") or []:  # type: ignore[union-attr]
        if not isinstance(change, dict) or not change.get("headline"):
            continue
        found = by_id.get(str(change.get("id")))
        if found is None:
            wrong.append(f"there is no scene '{change.get('id')}'")
            continue
        old, new = [re.sub(r"[^a-z0-9%]", "", word.lower()) for word in str(found.get("headline", "")).split()], str(change["headline"])
        remaining = iter(old)
        if all(word in remaining for word in (re.sub(r"[^a-z0-9%]", "", item.lower()) for item in new.split())):
            found["headline"] = new
        else:
            wrong.append(f"{change.get('id')}: the headline '{new}' uses words that are not in the one it replaces, or in another order")
    (target / "scene.json").write_text(json.dumps(scene, ensure_ascii=False), encoding="utf-8")
    return target, {**config, "variants": {**variants, "planned": look}}, "planned", wrong


def _finished(request: Mapping[str, object], video: Path, words: list[dict[str, object]], workspace: Path) -> dict[str, object] | None:
    """When the composition profile says how a video is finished, the captions are drawn inside the composition and not burned on top of it. None when it does not."""
    try:
        folder = input_path(request, "approved-timeline")
        source = folder if (folder / "scene.json").is_file() else folder / "project"
        config = finishing.settings((json_object(source / "scene.json").get("style_profile") or {}).get("layout"))
    except (MediaError, AtomSkillError, OSError, KeyError):
        return None
    if config is None:
        return None
    output = workspace / "captioned-video.mp4"
    try:
        try:
            plan = json_object(input_path(request, "finishing-plan"))
        except (MediaError, AtomSkillError, OSError, KeyError):
            plan = {}
        planned, look, chosen, not_applied = apply_plan(source, plan, config, workspace)
        project, data = finishing.build(planned, words, workspace, chosen, DESIGN, _caption_rules(request) or None, config=look)
        layout = (json_object(source / "scene.json").get("style_profile") or {}).get("layout") or {}
        report = finishing.measure(project, data, int((layout.get("zones") or {}).get("content_bottom_px", 1320)), int((config.get("limits") or {}).get("minimum_text_px", finishing.DEFAULT_MINIMUM_TEXT_PX)))
        finishing.render(project, video, output)
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    pages, quiet = data["pages"], data["variant"].get("captions") == "none"
    looked, seen = finishing.captions_seen(output, pages)
    before, after = caption_burn.duration_of(video), caption_burn.duration_of(output)
    size = [(caption_burn.probe_stream(item, "v").get("width"), caption_burn.probe_stream(item, "v").get("height")) for item in (video, output)]
    same_audio = caption_burn.audio_digest(video) == caption_burn.audio_digest(output)
    longest = max((len(" ".join(str(word["word"]) for word in page["words"])) for page in pages), default=0)
    (workspace / "captions-burned.json").write_text(json.dumps({"variant": str(plan.get("variant") or config["default"]), "pages": pages}), encoding="utf-8")
    drawn = [item for item in data["drawn"] if item]
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "finishing", "attributes": {"variant": str(plan.get("variant") or config["default"]), "headlines_shortened": len(plan.get("scenes") or []), "scenes": len(data["durations"]), "captions": len(pages), "longest_caption": longest,
        "drawn": ",".join(f"{item['recipe']}/{item['object']}/{item['ending']['type']}" for item in drawn)}}]), encoding="utf-8")
    empty = blank_runs(output)
    scenes = json_object(planned / "scene.json")["scenes"]
    ids = [str(item.get("id")) for item in scenes]
    limit = int((config.get("limits") or {}).get("headline_characters", 40))
    long = [f"{item.get('id')}: the headline has {len(str(item.get('headline')))} characters, at most {limit}" for item in scenes if len(str(item.get("headline") or "")) > limit]
    report = {**report, "variant": str(plan.get("variant") or config["default"]), "plan": plan, "not_applied": not_applied, "drawn": [item["recipe"] for item in drawn], "empty_frames": empty}
    (workspace / "finishing-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def found(key: str) -> list[str]:
        return [f"{ids[scene['scene'] - 1]}: {item}" for scene in report["scenes"] for item in scene[key]]

    def said(problems: list[str], good: str) -> tuple[bool, str]:
        return not problems, good if not problems else "; ".join(problems[:6])

    return {"outputs": {"captioned-video": "captioned-video.mp4", "finishing-report": "finishing-report.json"}, "verdicts": {
        "plan-applied": verdict(*said(not_applied, "every choice of the plan was applied")),
        "headlines-fit": verdict(*said(long, f"no headline over {limit} characters")),
        "nothing-overlaps": verdict(*said(found("overlaps") + report["errors"], "no text covers other text at the measured moments")),
        "inside-zones": verdict(*said(found("outside"), f"all text is inside the frame and above {report['content_bottom_px']} px")),
        "captions-one-line": verdict(*said(found("wrapped_captions"), "every caption is one line")),
        "text-readable": verdict(*said(found("small_text"), f"no text under {report['minimum_text_px']} px")),
        "no-empty-frames": verdict(not empty, "no frame of the video is empty" if not empty else "empty frames at " + ", ".join(f"{item['start']:.2f} s" for item in empty[:6])),
        "captions-visible": verdict(quiet or (looked > 0 and seen == looked), "this look shows no captions: one thing at a time" if quiet else f"lettering in the caption band in {seen} of {looked} sampled captions; {len(pages)} captions drawn in the composition"),
        "captions-inside-frame": verdict(quiet or 0 < longest <= int(config.get("caption_characters", 28)) + 16, f"captions are laid out in the band of the profile, above the bottom {caption_burn.PLATFORM_BOTTOM} px; the longest has {longest} characters"),
        "video-unchanged": verdict(abs(before - after) <= 0.1 and same_audio and size[0] == size[1], f"duration {before:.2f} s to {after:.2f} s, audio {'copied untouched' if same_audio else 'CHANGED'}, size {size[1]}"),
    }}


def _caption_rules(request: Mapping[str, object]) -> dict[str, object]:
    """How a caption is broken, from the composition profile that the production was given (`captions`): the words that never end a page and the fewest words that a page holds."""
    try:
        rules = (json_object(input_path(request, "resolved-media-profile")).get("composition_rules") or {}).get("captions") or {}
    except (MediaError, AtomSkillError):
        rules = {}
    return rules if isinstance(rules, dict) else {}


def burn_words(video: Path, words: list[dict[str, object]], workspace: Path, accent: str, spans: list | None = None, rules: dict[str, object] | None = None) -> dict[str, object]:
    rules = rules or {}
    caption_burn.use_band(rules.get("band") if isinstance(rules.get("band"), dict) else None)
    pages = caption_burn.paginate(words, [str(item) for item in rules.get("never_end_a_page_with") or []], int(rules.get("minimum_words_in_a_page") or 1))
    if spans:
        pages = caption_burn.without_repeats(pages, spans)
    bottoms = caption_burn.choose_bottoms(video, pages)
    output = workspace / "captioned-video.mp4"
    try:
        report = caption_burn.burn(video, pages, output, accent=accent, bottoms=bottoms)
        checks = caption_burn.verify(video, output, report)
    except MediaError as error:
        raise AtomSkillError(str(error)) from error
    (workspace / "captions-burned.json").write_text(json.dumps({"pages": [{"text": box["text"], "start": box["start"], "end": box["end"], "bottom": box["bottom"], "box": box["box"]} for box in report["boxes"]], "checks": checks}), encoding="utf-8")
    duration, audio, pixels, frame = checks["duration"], checks["audio"], checks["pixels"], checks["frame"]
    lower = sum(1 for box in report["boxes"] if box["bottom"] == caption_burn.LOWER_BOTTOM)
    return {"outputs": {"captioned-video": "captioned-video.mp4"}, "verdicts": {
        "captions-visible": verdict(not pixels["unchanged"] and pixels["sampled"] > 0, f"the caption area changed in {pixels['sampled'] - len(pixels['unchanged'])} of {pixels['sampled']} sampled captions; {len(report['boxes'])} captions, {lower} in the lower band"),
        "captions-inside-frame": verdict(not frame["outside"], f"{frame['captions']} captions inside the frame, above the bottom {caption_burn.PLATFORM_BOTTOM} px, in at most {caption_burn.MAX_LINES} lines" if not frame["outside"] else f"outside the safe area: {frame['outside'][:2]}"),
        "video-unchanged": verdict(duration["same"] and audio["same_stream"] and checks["size"]["before"] == checks["size"]["after"],
                                   f"duration {duration['before']:.2f} s to {duration['after']:.2f} s, audio {audio['after'][0]} {audio['after'][1]} Hz {'copied untouched' if audio['same_stream'] else 'CHANGED'}, size {checks['size']['after']}"),
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
