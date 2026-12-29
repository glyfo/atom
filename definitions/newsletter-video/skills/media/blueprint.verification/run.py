"""Check the blueprint that the director wrote against the content brief and against the rules of the storyboard, before a person approves the treatment.

The storyboard check runs after the approval and stops the production there. This Skill runs the same check, and the rules of the arc (the process
of the newsletter is a scene, the figures are scenes, every scene is 10 to 15 words), on the draft of the blueprint, so that the director is made
to correct a mistake before a person looks at the treatment."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Mapping

from atom_media import image_cache, recipes
from atom_media.assets import prefetch_items
from atom_media.project import read_json
from atom_media.spoken_length import estimate
from atom_media.voice_timing import spoken_seconds
from atom_media.storyboard import StoryboardError
from atom_media.storyboard import validate_storyboard
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict

MIN_SCENES, MAX_SCENES = 4, 6  # the defaults; the quality policy of the profile says the ones that count
MIN_WORDS, MAX_WORDS = 10, 15
MAXIMUM_SPOKEN_SECONDS = 6.5  # the premium policy allows 7 s a scene; the estimate is a little conservative
MAXIMUM_HEARD_SECONDS = 6.7  # the same limit measured with the voice itself: its pauses count, and the scene begins 0.2 s before its sentence
# A bookend prompt that talks about another picture makes the image model draw both, one over the other.
# A subject whose nature is writing gets writing from the image model, picture after picture (a real production failed five attempts in a row on "a signed paper document").
WRITING_SUBJECT = re.compile(r"(?<!blank )(?<!closed )(?<!plain )(?<!clean )(?<!empty )(?<!unmarked )(?<!erased )\b(documents?|signed|signature|logbooks?|ledgers?|contracts?|invoices?|newspapers?|certificates?|checklists?|clipboards?|forms?|letters?|labels?|signs?|posters?|screens?|monitors?|whiteboards?)\b", re.I)
# Objects that the image model labels even when the prompt says closed, plain and unlabeled (a real production drew pseudo-text on the label holders of "plain archive boxes" three times).
LABELLED_OBJECT = re.compile(r"\b(archives?|archived|binders?|folders?|files?|filing|books?|bookshel(?:f|ves)|libraries|library|notebooks? (?:full|filled)|cardboard boxes|storage boxes|index cards?|spines?|machines?|machinery|equipment|devices?|pencils?|pens?|laptops?|computers?|servers?|keyboards?|packag\w+|bottles?|gauges?|dials?|control panels?|dashboards?)\b|\b(?:blank|empty|white|plain) (?:sheets?|pages?|paper)\b|\b(?:sheets?|stacks?|piles?|reams?) of (?:blank |white |plain )?paper\b", re.I)
def _limits(profile: Mapping[str, object]) -> dict[str, float]:
    """The numbers of the rules, from the quality policy of the profile that the production was given (`quality_policy`: edit the profile, not Atom); the constants above are the default."""
    declared = profile.get("quality_policy") if isinstance(profile.get("quality_policy"), dict) else {}
    return {"minimum_scenes": int(declared.get("blueprint_minimum_scenes", MIN_SCENES)), "maximum_scenes": int(declared.get("blueprint_maximum_scenes", MAX_SCENES)),  # type: ignore[union-attr]
            "minimum_words": int(declared.get("blueprint_minimum_words", MIN_WORDS)), "maximum_words": int(declared.get("blueprint_maximum_words", MAX_WORDS)),  # type: ignore[union-attr]
            "maximum_estimated_seconds": float(declared.get("blueprint_maximum_estimated_seconds", MAXIMUM_SPOKEN_SECONDS)), "maximum_heard_seconds": float(declared.get("blueprint_maximum_heard_seconds", MAXIMUM_HEARD_SECONDS))}  # type: ignore[union-attr]


def _subject_rules(profile: Mapping[str, object]) -> tuple[re.Pattern[str], ...]:
    """The patterns of subjects that are refused, from the `imagery` of the composition profile (`refuse_subject_patterns`); the two above are the default for a profile that has none."""
    imagery = profile.get("imagery") if isinstance(profile.get("imagery"), dict) else {}
    declared = imagery.get("refuse_subject_patterns") or []  # type: ignore[union-attr]
    rules = [re.compile(str(item), re.I) for item in declared if isinstance(item, str) and item]
    return tuple(rules or (WRITING_SUBJECT, LABELLED_OBJECT))


OTHER_PICTURE = re.compile(r"different from|different to|like the scene|same as|scene[- ]?\d|story (?:image|still)|other (?:picture|image)|another (?:picture|image)|previous (?:picture|image)|as the (?:hook|cta)", re.I)


def _style_id(profile: Mapping[str, object]) -> str:
    """The name of the storyboard rules that the quality and composition profiles select (the same choice as the Skill scene.planning)."""
    if (profile.get("quality") or {}).get("id") == "premium":  # type: ignore[union-attr]
        return "cinematic-premium-v2"
    return "data-newsroom" if (profile.get("composition") or {}).get("id") == "data-story" else "cinematic-editorial"  # type: ignore[union-attr]


def _norm(value: object) -> str:
    return re.sub(r"\s+", " ", str(value)).strip().replace(",", "")


def _processes(brief: Mapping[str, object]) -> list[dict[str, object]]:
    return [item for item in (brief.get("processes") or []) if isinstance(item, dict) and isinstance(item.get("steps"), list)]  # type: ignore[union-attr]


def blueprint_problems(blueprint: Mapping[str, object], brief: Mapping[str, object], profile: Mapping[str, object], treatment: Mapping[str, object] | None = None, heard: list[float] | None = None) -> list[str]:
    """Every way in which the blueprint breaks the rules, each one a sentence that says what to change."""
    limits = _limits(profile)
    problems: list[str] = []
    scenes = blueprint.get("scenes")
    if not isinstance(scenes, list) or not all(isinstance(scene, dict) for scene in scenes):
        return ["The blueprint has no `scenes` array of objects. Write `scenes`, 4 to 6 scene objects."]
    if not limits['minimum_scenes'] <= len(scenes) <= limits['maximum_scenes']:
        problems.append(f"The blueprint has {len(scenes)} scenes: write {limits['minimum_scenes']} to {limits['maximum_scenes']} scenes (split an idea that needs more words into two scenes).")
    for number, scene in enumerate(scenes, 1):
        name = str(scene.get("id") or f"scene-{number}")
        words = len(str(scene.get("narration", "")).split())
        if not limits['minimum_words'] <= words <= limits['maximum_words']:
            problems.append(f"{name}: the narration has {words} words: write {limits['minimum_words']} to {limits['maximum_words']} words, about five to six seconds of speech" + (" (split it into two scenes)." if words > limits['maximum_words'] else " (add the evidence that the quote supports)."))
        if heard is not None and len(heard) == len(scenes):  # the voice itself said it: that time is the one the scene will have
            if heard[number - 1] > limits['maximum_heard_seconds']:
                problems.append(f"{name}: the voice takes {heard[number - 1]:.1f} s to say its narration, and a scene lasts {limits['maximum_heard_seconds']:g} s at most (a figure takes the voice 1 to 2 s): shorten it, say the figure once, or split it into two scenes.")
        else:
            seconds = estimate(str(scene.get("narration", "")))
            if seconds > limits['maximum_estimated_seconds']:
                problems.append(f"{name}: the voice will take about {seconds:.1f} s to say its narration, and a scene lasts {limits['maximum_estimated_seconds']:g} s at most (each figure takes the voice 2 s or more): shorten it, say the figure once, or split it into two scenes.")
        quotes = scene.get("source_quotes")
        if not isinstance(quotes, list) or not quotes or not all(isinstance(item, str) and item.strip() and item in str(brief.get("source_text", "")) for item in quotes):
            problems.append(f"{name}: `source_quotes` must have one or more sentences copied word for word from `source_text`; at least one is missing or is not in the newsletter.")
    rules = profile.get("composition_rules") if isinstance(profile.get("composition_rules"), dict) else {}
    layout = rules.get("layout") if isinstance(rules.get("layout"), dict) else {}  # type: ignore[union-attr]
    thread = blueprint.get("thread")
    if thread is not None:
        ids = ["hook", *(str(scene.get("id") or f"scene-{number}") for number, scene in enumerate(scenes, 1)), "cta"]
        problems.extend(f"{item}." for item in recipes.thread_problems(thread, ids))
    elif layout.get("story_thread"):
        problems.append("Write `thread`, the one object that the viewer follows from its failure in the hook to its approval in the closing (see the story thread of the visual storytelling Skill).")
    drawn = [scene for scene in scenes if scene.get("drawn") is not None]
    if len(drawn) > recipes.MAXIMUM_DRAWN_SCENES:
        problems.append(f"{len(drawn)} scenes have `drawn`: keep it in {recipes.MAXIMUM_DRAWN_SCENES} scenes at most.")
    for scene in drawn:
        problems.extend(f"{scene.get('id')}: {item}." for item in recipes.problems(scene["drawn"]))
    processes = _processes(brief)
    if processes:
        flows = [scene for scene in scenes if scene.get("layout") == "process-flow" and scene.get("visual_mode") == "diagram"]
        known = [[str(step).strip() for step in item["steps"]] for item in processes]  # type: ignore[union-attr]
        shown = "; ".join(f"\"{item.get('name')}\": " + " | ".join(steps) for item, steps in zip(processes, known))
        if not flows:
            problems.append(f"The newsletter names a process and no scene draws it. Make one scene `visual_mode` \"diagram\" with `layout` \"process-flow\" and `diagram_steps` copied from the steps of a process of the content brief ({shown}).")
        else:
            for scene in flows:
                steps = [str(step).strip() for step in scene.get("diagram_steps") or []]
                if not 2 <= len(steps) <= 5 or not any(set(steps) <= set(options) for options in known):
                    problems.append(f"{scene.get('id')}: its `diagram_steps` must be 2 to 5 of the steps of one process of the content brief, word for word ({shown}).")
    metrics = [item for item in (brief.get("metrics") or []) if isinstance(item, dict)]  # type: ignore[union-attr]
    if metrics:
        values = {_norm(item.get("value")) for item in metrics}
        graphics = [scene for scene in scenes if scene.get("visual_mode") == "data_graphic"]
        if not any(isinstance(scene.get("metric"), dict) and _norm(scene["metric"].get("value")) in values for scene in graphics):  # type: ignore[union-attr]
            options = ", ".join(f"{item.get('value')} ({item.get('label')})" for item in metrics[:4])
            problems.append("The content brief has figures and no scene shows one. Make one scene `visual_mode` \"data_graphic\" with a `metric` {\"value\", \"label\", \"source_quote\"} whose `value` is a value of the content brief and appears word for word in `source_quote` (for example " + options + ").")
    for number, scene in enumerate(scenes, 1):
        subject = str(scene.get("image_prompt", "")).split(",", 1)[0]
        found_writing = next((hit for hit in (rule.search(subject) for rule in _subject_rules(profile)) if hit), None)
        if found_writing:
            problems.append(f"{scene.get('id') or f'scene-{number}'}: the subject of the `image_prompt` is \"{found_writing.group(0)}\", something that carries writing, and the image model draws letters on it every time. Choose an object or a place with nothing on its surfaces (an empty hall, a desk, a chair, a lamp, a window, stairs, raw steel or wood, a road).")
    imagery = profile.get("imagery") if isinstance(profile.get("imagery"), dict) else {}
    if imagery.get("require_scenario"):  # a picture is a moment in a real place: the scene says which one before the prompt is written (the profile asks for it)
        minimum_scenario, minimum_prompt = int(imagery.get("scenario_minimum_words") or 14), int(imagery.get("image_prompt_minimum_words") or 0)
        pictures = [(f"scene-{number}" if not scene.get("id") else str(scene["id"]), scene) for number, scene in enumerate(scenes, 1) if scene.get("visual_mode") == "generated_image" and scene.get("image_prompt")]
        pictures += [(f"bookend_assets.{key}", item) for key, item in ((key, (blueprint.get("bookend_assets") or {}).get(key)) for key in ("hook", "cta")) if isinstance(item, dict) and item.get("image_prompt")]  # type: ignore[union-attr]
        for name, item in pictures:
            if len(str(item.get("scenario") or "").split()) < minimum_scenario:
                problems.append(f"{name}: write its `scenario`, one or two sentences of at least {minimum_scenario} words about a concrete moment in a real place that tells the idea of its sentence (where we are, what is there, what has happened, the trace that tells it), and build the `image_prompt` from it.")
            elif len(str(item.get("image_prompt")).split()) < minimum_prompt:
                problems.append(f"{name}: the `image_prompt` has {len(str(item.get('image_prompt')).split())} words: write at least {minimum_prompt}, the scenario as the brief of a photograph (hero, place with supporting elements at three depths, camera, light, colours, negative space).")
    if imagery.get("require_visual_anchor"):  # the object or place that the sentence is about must be the subject of the picture (the profile asks for it)
        for number, scene in enumerate(scenes, 1):
            if scene.get("visual_mode") != "generated_image" or not scene.get("image_prompt"):
                continue
            name = scene.get("id") or f"scene-{number}"
            anchor = str(scene.get("visual_anchor") or "").strip()
            words = [word[:5] for word in re.findall(r"[a-z]{4,}", anchor.lower())]
            if not words:
                problems.append(f"{name}: write `visual_anchor`, the one concrete object or place that its sentence is about (two to five words, for example \"the unlit station on the line\"), and make it the subject of the `image_prompt`.")
            elif not all(word in str(scene.get("image_prompt")).lower() for word in words):
                problems.append(f"{name}: the `image_prompt` does not show its `visual_anchor` (\"{anchor}\"): the picture must be of that object or place, in the first words of the prompt.")
    bookends = blueprint.get("bookend_assets")
    scene_prompts = {str(scene.get("image_prompt", "")).strip() for scene in scenes if scene.get("image_prompt")}
    for key in ("hook", "cta"):
        item = bookends.get(key) if isinstance(bookends, dict) else None
        prompt = str(item.get("image_prompt", "")).strip() if isinstance(item, dict) else ""
        if len(prompt.split()) < 8:
            problems.append(f"bookend_assets.{key}: write an `image_prompt` of one photograph (subject, framing, light, negative space) for the {key} scene.")
        elif OTHER_PICTURE.search(prompt) or prompt in scene_prompts:
            problems.append(f"bookend_assets.{key}: the `image_prompt` must stand alone: never mention another picture or scene, and use a subject that no scene uses.")
    try:
        duration = int((profile.get("format") or {}).get("target_duration_seconds") or 0)  # type: ignore[union-attr]
        narrative = blueprint.get("narrative") if isinstance(blueprint.get("narrative"), dict) else {}
        treatment = treatment or {}
        raw = {
            "title": blueprint.get("title") or treatment.get("thesis"), "hook": narrative.get("opening") or treatment.get("opening_promise"),  # type: ignore[union-attr]
            "closing_cta": narrative.get("closing") or treatment.get("conclusion"), "scenes": scenes,
            "narration": " ".join(str(scene.get("narration", "")).strip() for scene in scenes),
        }
        if isinstance(bookends, dict):
            raw["bookend_assets"] = bookends
        validate_storyboard(raw, str(brief["source_text"]), duration, None, _style_id(profile), (profile.get("screen_text") or None))  # type: ignore[arg-type]
    except StoryboardError as error:
        problems.append(f"The storyboard check refuses the scenes: {error}.")
    return problems


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    brief, profile = read_json(input_path(request, "content-brief")), read_json(input_path(request, "resolved-media-profile"))
    blueprint, treatment = read_json(input_path(request, "video-blueprint-draft")), read_json(input_path(request, "directorial-treatment"))
    limits = _limits(profile)
    scenes = blueprint.get("scenes")
    heard = None
    if isinstance(scenes, list) and limits['minimum_scenes'] <= len(scenes) <= limits['maximum_scenes'] and all(isinstance(scene, dict) for scene in scenes):
        pace = int((profile.get("voice") or {}).get("pace_wpm", 145)) if isinstance(profile.get("voice"), dict) else 145  # type: ignore[union-attr]
        heard = spoken_seconds([str(scene.get("narration", "")) for scene in scenes], workspace, pace=pace)
    problems = blueprint_problems(blueprint, brief, profile, treatment, heard)
    if problems:
        raise AtomSkillError("The video blueprint does not hold. Write it again and fix each point:\n" + "\n".join(f"- {item}" for item in problems))
    (workspace / "video-blueprint.json").write_text(json.dumps(blueprint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # The pictures are drawn in the background from now on, while the treatment is approved and the storyboard is planned: the GPU node does not wait for them.
    ahead = prefetch_items(blueprint, profile)
    started = image_cache.start(ahead) if ahead else None
    drawn = [f"{scene.get('id')}:{scene['drawn'].get('recipe')}/{scene['drawn'].get('object')}/{(scene['drawn'].get('ending') or {}).get('type')}" for scene in blueprint["scenes"] if isinstance(scene.get("drawn"), dict)]  # type: ignore[union-attr]
    (workspace / "trace-events.json").write_text(json.dumps([{"name": "blueprint.drawn", "attributes": {"scenes": len(drawn), "recipes": ",".join(drawn)}}, {"name": "image.prefetch", "attributes": {"pictures": len(ahead), "started": started is not None, "cache": str(image_cache.directory()) if not image_cache.off() else "off"}}]), encoding="utf-8")
    flows = sum(1 for scene in blueprint["scenes"] if scene.get("layout") == "process-flow")  # type: ignore[union-attr]
    return {"outputs": {"video-blueprint": "video-blueprint.json"}, "verdicts": {
        "blueprint-holds": verdict(True, f"{len(blueprint['scenes'])} scenes, {flows} process scene(s), the storyboard check passes"),  # type: ignore[arg-type]
    }}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
