#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Generate and review optional per-scene still images for a newsletter project."""
from __future__ import annotations

import concurrent.futures
import hashlib
import html
import inspect
import json
import os
import re
import shutil
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence


from atom_media import image_cache
from atom_media import image_checks, image_review


class SceneAssetError(ValueError):
    pass


WRITTEN_BEFORE_FALLBACK = 4  # pictures with words before the subject is one that cannot carry them (the number is a default; the composition profile says the one that counts)
OFF_MESSAGE_ATTEMPTS = 2  # pictures that the judge calls off-message before the next one is kept with the doubt on record
_EVENTS_LOCK = threading.Lock()  # the events of the pictures are written by the thread that made them
MAXIMUM_IMAGE_ATTEMPTS = 5  # pictures made for one scene before the Line stops: a scene that is hard for the model gets more tries, not a dead production
SIMPLER_FROM_ATTEMPT = 3  # from here the prompt asks for less: what the model fails at is usually a crowded frame


PREMIUM_STYLE_ID = "cinematic-premium-v2"
PREMIUM_MINIMUM_WIDTH = 1024
PREMIUM_MINIMUM_HEIGHT = 1536
# Premium pictures are drawn with 28 steps (the node accepts up to 30): the same seed at 16 and at 28 gave a blobby gear and a part with crisp chamfers and its small holes, in 93 s and 156 s.
# The node draws premium pictures larger and with more sampling than the minimum: at 1280 x 1920 and 16 steps the engraving of a tool and the grain of steel read, and at
# 1024 x 1536 and 8 steps they do not (compared on one seed; the picture takes about 90 s instead of 30). The video is 1080 x 1920, so the picture is scaled down, never up.
PREMIUM_WIDTH = 1088  # the defaults; the quality profile (`policy.image_width`, `image_height`, `image_steps`) says the ones that count. 1088 is the multiple of 64 that the server asks for and the nearest to the 1080 of the video: nothing is cut or scaled up
PREMIUM_HEIGHT = 1920
PREMIUM_STEPS = 28


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _png_dimensions(path: Path) -> tuple[int, int]:
    try:
        with path.open("rb") as source:
            header = source.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ValueError
        return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")
    except (OSError, ValueError) as error:
        raise SceneAssetError(f"Generated still is not a valid PNG: {path}") from error


def _write_review(project: Path, storyboard: dict[str, Any], assets: list[dict[str, Any]]) -> Path:
    cards = []
    scenes_by_id = {str(row.get("id")): row for row in storyboard.get("scenes", []) if isinstance(row, dict)}
    bookends = storyboard.get("bookend_assets", {})
    if isinstance(bookends, dict):
        scenes_by_id.update({str(key): value for key, value in bookends.items() if isinstance(value, dict)})
    for item in assets:
        scene = scenes_by_id.get(str(item["scene_id"]), {})
        label = scene.get("on_screen_text") or (storyboard.get("hook") if item["scene_id"] == "hook" else storyboard.get("closing_cta") if item["scene_id"] == "cta" else item["scene_id"])
        cards.append(
            "<article><img src=\"" + html.escape(item["path"], quote=True) + "\"><h2>" + html.escape(item["scene_id"]) + " · " + html.escape(str(label)) + "</h2>"
            "<p>" + html.escape(scene["visual_direction"]) + "</p><details><summary>Image prompt</summary><pre>" + html.escape(item["prompt"]) + "</pre></details>"
            "<p class=\"meta\">" + html.escape(item.get("model") or "model reported by Atom") + " · " + str(item["width"]) + " × " + str(item["height"]) + " · sha256 " + item["sha256"] + "</p>"
            "<p class=\"meta\">Rights: " + html.escape(str(item.get("rights", {}).get("status", "unknown"))) + ". Check the model terms before publishing.</p></article>"
        )
    message = "No generated scene images are registered. Add visual_mode=generated_image with image_prompt to selected scenes." if not cards else "Review every image for source relevance, crop, visual continuity, and any invented text before recomposing."
    document = "<!doctype html><html><head><meta charset=\"utf-8\"><title>Atom scene asset review</title><style>body{font:16px system-ui;max-width:1100px;margin:32px auto;padding:0 20px;color:#17212b}h1{font-size:28px}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px}article{border:1px solid #d5dbe2;padding:14px;border-radius:14px}img{width:100%;aspect-ratio:16/10;object-fit:cover;background:#e8edf2;border-radius:8px}h2{font-size:19px;margin:12px 0 6px}pre{white-space:pre-wrap;overflow-wrap:anywhere}.meta{font:12px ui-monospace,monospace;color:#53606b}</style></head><body><h1>Scene image review</h1><p>" + html.escape(message) + "</p><section>" + "".join(cards) + "</section></body></html>"
    target = project / "asset-review.html"
    target.write_text(document, encoding="utf-8")
    return target


def _message_scene(storyboard: dict[str, Any], scene: dict[str, Any]) -> dict[str, Any]:
    """What the judge reads of a scene. The hook and the call to action keep their sentence in the storyboard, not in the scene."""
    text = {"on_screen_text": scene.get("on_screen_text"), "narration": scene.get("narration"), "scenario": scene.get("scenario"), "image_prompt": scene.get("image_prompt")}
    fallback = {"hook": storyboard.get("hook"), "cta": storyboard.get("closing_cta")}.get(str(scene.get("id")))
    if not text["on_screen_text"] and fallback:
        text["on_screen_text"] = fallback
    return {key: value for key, value in text.items() if value}


def _note_call(events: list[dict[str, Any]], purpose: str, scene_id: str, attempt: int, answer: dict[str, Any]) -> None:
    """One call of the `claude` CLI that a Skill made, as an event with what it spent. It is written as it happens, so a Skill that is stopped still leaves what it spent."""
    if "cost_usd" not in answer and "token_detail" not in answer:
        return
    event = {"name": "claude.call", "attributes": {"purpose": purpose, "scene": scene_id, "attempt": attempt, "model": answer.get("model", "default"), "cost_usd": answer.get("cost_usd", 0.0),
                                                   "seconds": answer.get("seconds", 0.0), **{f"tokens_{name}": value for name, value in (answer.get("token_detail") or {}).items()},
                                                   "answered": "unavailable" not in answer}}
    with _EVENTS_LOCK:
        events.append(event)


def _words_of(imagery: Mapping[str, Any], key: str) -> str:
    """A text that the image model is given, from the `imagery` of the composition profile. Atom holds no prompt of its own: a profile without it is refused, with the name of what is missing."""
    value = imagery.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SceneAssetError(f"The composition profile has no imagery.{key}: the words that the image model is given are written in the profile, not in Atom")
    return value


def full_prompt_of(prompt: str, imagery: Mapping[str, Any]) -> str:
    """The prompt that is sent to the image model: the brief of the scene, the art direction of the style and the rules against words and collages, all of them from the composition profile."""
    full = prompt
    rules = imagery.get("prompt_rules")
    if rules:
        full += "\n" + _words_of(imagery, "art_direction_prefix") + "; ".join(str(rule) for rule in rules)
    return full + "\n" + _words_of(imagery, "prompt_suffix")


def premium_size(quality: Mapping[str, Any] | None) -> tuple[int, int, int]:
    """Width, height and steps of a premium picture: the quality policy of the profile, and the defaults of this module when it says nothing."""
    quality = quality or {}
    return int(quality.get("image_width") or PREMIUM_WIDTH), int(quality.get("image_height") or PREMIUM_HEIGHT), int(quality.get("image_steps") or PREMIUM_STEPS)


def prefetch_items(blueprint: dict[str, Any], profile: dict[str, Any]) -> list[dict[str, Any]]:
    """The pictures that the Stage will ask for first, known from the blueprint of the director: (full prompt, size, steps, seed) of every scene that needs a picture and of the hook and the closing.
    Only for the premium profile, whose size and steps are fixed; the others draw when the Stage asks."""
    if (profile.get("quality") or {}).get("id") != "premium":
        return []
    imagery = profile.get("imagery") or {}
    width, height, steps = premium_size(profile.get("quality_policy"))
    prompts = [str(scene.get("image_prompt", "")).strip() for scene in blueprint.get("scenes", []) if isinstance(scene, dict) and scene.get("visual_mode") == "generated_image" and scene.get("asset_required") is True]
    for key in ("hook", "cta"):
        bookend = (blueprint.get("bookend_assets") or {}).get(key)
        if isinstance(bookend, dict):
            prompts.append(str(bookend.get("image_prompt", "")).strip())
    items = []
    for prompt in prompts:
        if prompt:
            full = full_prompt_of(prompt, imagery)
            items.append({"prompt": full, "width": width, "height": height, "steps": steps, "seed": image_cache.first_seed(full)})
    return items


def _gpu_of(generated: dict[str, Any]) -> dict[str, Any]:
    """How the GPU was while the node drew the picture, as the node says it (0.6.5): temperature, clock, power and the reasons that it slowed down. Empty for a server that does not say."""
    gpu = ((generated.get("execution") or {}).get("gpu") or {}) if isinstance(generated.get("execution"), dict) else {}
    keys = {"peak_temperature_c": "gpu_peak_temperature_c", "mean_sm_clock_mhz": "gpu_mean_clock_mhz", "max_sm_clock_mhz": "gpu_max_clock_mhz", "max_power_w": "gpu_max_power_w", "peak_utilization_gpu_percent": "gpu_peak_utilization"}
    found = {name: gpu[key] for key, name in keys.items() if gpu.get(key) is not None}
    if gpu.get("throttle_reasons_seen"):
        found["gpu_slowed_by"] = ", ".join(gpu["throttle_reasons_seen"])
    return found


def _prompt_for_subject(prompt: str, subject: str, full_prompt: str, imagery: Mapping[str, Any]) -> str:
    """The prompt again with another subject: the framing, light and negative space of the original brief stay (what follows its first comma), and so do the rules appended to it."""
    subject = subject.strip().rstrip(".")
    rest = full_prompt[len(prompt):] if full_prompt.startswith(prompt) else ""
    framing = prompt.split(",", 1)[1].strip() if "," in prompt else ""
    return _words_of(imagery, "subject_template").format(subject=subject) + (f", {framing}" if framing else ".") + rest


def _premium_asset_required(scene: dict[str, Any]) -> bool:
    return scene.get("visual_mode") == "generated_image" and scene.get("asset_required") is True


def _uses_premium_quality_profile(project: Path) -> bool:
    """Resolve premium by quality input; retain the legacy style alias."""
    try:
        scene = json.loads((project / "scene.json").read_text(encoding="utf-8"))
        quality = scene.get("style_profile", {}).get("quality_profile", {})
        if isinstance(quality, dict) and quality.get("id") == "premium":
            return True
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    try:
        manifest = json.loads((project / "manifest.json").read_text(encoding="utf-8"))
        style = manifest.get("style", {})
        style_path = style.get("profile_path") if isinstance(style, dict) else None
        if isinstance(style_path, str):
            from atom_media.style import load_style_profile
            profile = load_style_profile((project / style_path).resolve())
            quality = profile.get("quality_profile", {})
            if isinstance(quality, dict) and quality.get("id") == "premium":
                return True
        return isinstance(style, dict) and style.get("id") == PREMIUM_STYLE_ID
    except (OSError, json.JSONDecodeError, AttributeError, ValueError):
        return False


def _read_storyboard(project: Path) -> dict[str, Any]:
    story_path = project / "storyboard.json"
    try:
        storyboard = json.loads(story_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SceneAssetError("Storyboard JSON is invalid") from error
    if not isinstance(storyboard, dict) or not isinstance(storyboard.get("scenes"), list):
        raise SceneAssetError("Storyboard must contain a scenes array")
    return storyboard


def _asset_scenes(storyboard: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = [row for row in storyboard["scenes"] if isinstance(row, dict)]
    bookends = storyboard.get("bookend_assets", {})
    if isinstance(bookends, dict):
        scenes.extend({"id": key, **value} for key, value in bookends.items() if key in {"hook", "cta"} and isinstance(value, dict))
    return scenes


def _keep_pictures(project: Path, previous: Path, eligible: Sequence[dict[str, Any]], redo: set[str], plan: dict[str, Any], storyboard: dict[str, Any]) -> list[dict[str, Any]]:
    """Copy from an earlier set the picture of every scene that was not refused and whose description is the same as then."""
    found = next(iter(sorted(previous.rglob("asset-plan.json"))), None)
    if found is None or not (found.parent / "storyboard.json").is_file():
        raise SceneAssetError(f"There is no earlier set of pictures at {previous} to keep pictures from")
    records = {str(item.get("scene_id")): item for item in json.loads(found.read_text(encoding="utf-8")).get("assets", []) if isinstance(item, dict)}
    described = {str(scene.get("id")): scene.get("image_prompt") for scene in _asset_scenes(json.loads((found.parent / "storyboard.json").read_text(encoding="utf-8")))}
    kept = []
    for scene in eligible:
        scene_id = str(scene.get("id"))
        record = records.get(scene_id)
        if scene_id in redo or not record or described.get(scene_id) != scene.get("image_prompt") or not (found.parent / str(record.get("path"))).is_file():
            continue
        target = project / str(record["path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(found.parent / str(record["path"]), target)
        record = {**record, "reused": True, "cost_usd": 0.0, "attempts": [], "elapsed_ms": 0, "total_elapsed_ms": 0}  # what it cost was counted when it was made
        plan["assets"] = [item for item in plan["assets"] if item.get("scene_id") != scene_id] + [record]
        if scene_id in {"hook", "cta"} and isinstance(storyboard.get("bookend_assets"), dict):
            storyboard["bookend_assets"][scene_id]["image_path"] = record["path"]
        else:
            scene["image_path"] = record["path"]
        kept.append(record)
    return kept


def _require_premium_dimensions(width: int, height: int) -> None:
    if width < PREMIUM_MINIMUM_WIDTH or height < PREMIUM_MINIMUM_HEIGHT or width >= height:
        raise SceneAssetError(
            f"Premium assets must be portrait and at least {PREMIUM_MINIMUM_WIDTH} × {PREMIUM_MINIMUM_HEIGHT} pixels"
        )


def build_scene_assets(project_dir: Path, *, generate_missing: bool, scene_ids: list[str] | None, force: bool, generate: Callable[[str, Path, int, int, int], dict[str, Any]] | None, style_prompt_rules: list[str] | None = None, style_id: str | None = None, width: int = 1024, height: int = 576, steps: int = 12, policy: dict[str, Any] | None = None, quality: dict[str, Any] | None = None, previous: Path | None = None, redo: Mapping[str, str] | None = None) -> dict[str, Any]:
    """`previous` is the set of pictures that an earlier Run of the Stage delivered, and `redo` the scenes that a person asked to be made again (scene -> the
    description to draw instead, or nothing for another take of the same one). Every other picture whose description did not change is kept, byte for byte."""
    project = project_dir.expanduser().resolve()
    story_path = project / "storyboard.json"
    if not story_path.is_file():
        raise SceneAssetError(f"Cannot find storyboard: {story_path}")
    storyboard = _read_storyboard(project)
    scene_plan_path = project / "scene-plan.json"
    scene_plan = None
    if scene_plan_path.is_file():
        try:
            scene_plan = json.loads(scene_plan_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise SceneAssetError("Scene plan is invalid; assets cannot be inferred independently") from error
        planned = scene_plan.get("scenes") if isinstance(scene_plan, dict) else None
        if not isinstance(planned, list):
            raise SceneAssetError("Scene plan has no scene list")
        planned_by_id = {str(item.get("scene_id")): item for item in planned if isinstance(item, dict)}
        storyboard_ids = {str(item.get("id")) for item in _asset_scenes(storyboard)}
        if not storyboard_ids.issubset(set(planned_by_id)):
            raise SceneAssetError("Scene plan does not cover every storyboard scene")
        for story in _asset_scenes(storyboard):
            plan_scene = planned_by_id.get(str(story.get("id")))
            if not isinstance(plan_scene, dict):
                continue
            brief = plan_scene.get("asset_brief", {})
            if isinstance(brief, dict):
                for source_key, target_key in (("image_prompt", "image_prompt"), ("visual_direction", "visual_direction"), ("required", "asset_required"), ("image_path", "image_path")):
                    value = brief.get(source_key)
                    if value not in (None, ""):
                        story[target_key] = value
    premium = style_id == PREMIUM_STYLE_ID or _uses_premium_quality_profile(project)
    if premium:
        size = premium_size(quality)
        width, height, steps = size[0], size[1], max(steps, size[2])
    selected = set(scene_ids or [])
    asset_scenes = _asset_scenes(storyboard)
    scenes_by_id = {str(scene.get("id")): scene for scene in asset_scenes}
    known = set(scenes_by_id)
    unknown = selected - known
    if unknown:
        raise SceneAssetError("Unknown scene ID(s): " + ", ".join(sorted(unknown)))
    if force and selected and len(selected) != 1:
        raise SceneAssetError("--force accepts one --scene ID, or --generate-missing to regenerate all required scenes")
    if not generate_missing and not selected:
        raise SceneAssetError("Choose --generate-missing or --scene ID")
    if generate_missing and generate is None:
        raise SceneAssetError("Generating stills requires a connected Atom server")
    if premium and generate_missing:
        eligible = [scene for scene in asset_scenes if _premium_asset_required(scene) and (not selected or scene.get("id") in selected)]
    else:
        eligible = [scene for scene in asset_scenes if scene.get("visual_mode") == "generated_image" and (not selected or scene.get("id") in selected)]
    if selected and any(scenes_by_id[key].get("visual_mode") != "generated_image" for key in selected):
        raise SceneAssetError("Only generated_image scenes can request a generated still")
    if len(eligible) > 7:
        raise SceneAssetError("Generate at most seven still images per command")
    if force:
        prior = plan_path = project / "asset-plan.json"
        try:
            old_plan = json.loads(prior.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_plan = {}
        old_assets = old_plan.get("assets", []) if isinstance(old_plan, dict) else []
        eligible_ids = {str(item.get("id")) for item in eligible}
        generated_ids = {str(item.get("scene_id")) for item in old_assets if isinstance(item, dict) and str(item.get("path", "")).startswith("assets/generated/")}
        if not eligible_ids.issubset(generated_ids):
            raise SceneAssetError("--force will not replace supplied images; every selected scene must have a prior Atom-generated asset")
    results: list[dict[str, Any]] = []
    plan_path = project / "asset-plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.is_file() else {"schema": "atom.scene-assets/v1", "blueprint": "video-blueprint.json", "assets": []}
    except (OSError, json.JSONDecodeError):
        plan = {"schema": "atom.scene-assets/v1", "assets": []}
    if not isinstance(plan.get("assets"), list):
        plan["assets"] = []
    plan.setdefault("blueprint", "video-blueprint.json")
    if scene_plan is not None:
        plan["scene_plan_sha256"] = hashlib.sha256(scene_plan_path.read_bytes()).hexdigest()
    trace_path = project / "trace-events.json"
    trace_events: list[dict[str, Any]] = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else []
    guard = threading.RLock()
    rules = policy or {}  # the `imagery` of the composition profile that the production was given; the constants of this module are the default
    safe_subjects = tuple(rules.get("safe_subjects") or ())
    imagery = {**rules, **({"prompt_rules": style_prompt_rules} if style_prompt_rules is not None else {})}
    written_before_fallback = int(rules.get("words_before_safe_subject") or WRITTEN_BEFORE_FALLBACK)
    off_message_limit = int(rules.get("off_message_before_keeping") or OFF_MESSAGE_ATTEMPTS)
    edge_limit = int(rules.get("off_message_before_keeping_edges") or off_message_limit)
    edge_ids = {str(asset_scenes[0].get("id")), str(asset_scenes[-1].get("id"))} if asset_scenes else set()  # the opening and the closing scene are the two a viewer remembers

    def make_scene(scene: dict[str, Any]) -> None:
        scene_id = str(scene["id"])
        if scene.get("image_path") and not force:
            return
        fresh = scene_id in (redo or {})  # a person refused the picture: neither the cache nor its seed gives another one
        prompt = str((redo or {}).get(scene_id) or scene.get("image_prompt", "")).strip()
        if not prompt:
            raise SceneAssetError(f"Scene {scene_id} needs an image_prompt before image generation")
        prompt_rewrite = None
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "-", scene_id).strip("-") or "scene"
        safe_id += "-" + hashlib.sha256(scene_id.encode()).hexdigest()[:6]
        if force:
            previous = [item for item in plan["assets"] if isinstance(item, dict) and item.get("scene_id") == scene_id]
            attempt_suffix = 2
            while any((project / "assets" / "generated" / f"{safe_id}-r{attempt_suffix}.png").exists() for _ in (0,)):
                attempt_suffix += 1
            target = project / "assets" / "generated" / f"{safe_id}-r{attempt_suffix}.png"
        else:
            target = project / "assets" / "generated" / f"{safe_id}.png"
        if target.exists() and not force:
            raise SceneAssetError(f"Refusing to overwrite {target}; use --force --scene {scene_id} to regenerate")
        full_prompt = full_prompt_of(prompt, imagery)
        target.parent.mkdir(parents=True, exist_ok=True)
        with guard:
            others = {str(item.get("scene_id")): hashed for item in plan["assets"]
                      if item.get("scene_id") != scene_id and item.get("path") and (project / item["path"]).is_file()
                      and (hashed := image_checks.fingerprint(project / item["path"])) is not None}
        message_scene = _message_scene(storyboard, scene)
        wanted = max(1, int(rules.get("candidates") or 1))  # pictures without a defect to choose the best one from; the first is not good enough for a premium video
        takes: list[dict[str, Any]] = []
        keep_best = bool(rules.get("keep_best"))  # when no take passes, the best one goes on with what is wrong with it on record; the person who approves sees it
        refused: list[dict[str, Any]] = []
        tries: list[dict[str, Any]] = []
        can_seed = "seed" in inspect.signature(generate).parameters  # type: ignore[arg-type]
        # The seed is chosen here and sent, so that it is always known: the server answered -1 when it chose one, and that picture could not be made again.
        # The first attempt has the seed that its prompt gives, so that the picture may have been made ahead of time (image_cache); the attempts after a defect have random seeds.
        seed: int | None = (secrets.randbelow(2**31) if fresh else image_cache.first_seed(full_prompt)) if can_seed else None
        while True:
            started = time.monotonic()
            attempt_prompt = full_prompt + ("\n" + _words_of(imagery, "simpler_suffix") if len(tries) + 1 >= SIMPLER_FROM_ATTEMPT else "")
            ahead = None
            name = None
            waited_ahead = 0.0
            if seed is not None and not tries and not force and not fresh:
                name = image_cache.key(attempt_prompt, width, height, steps, seed)
                waiting = time.monotonic()
                ahead = image_cache.wait_for(name)
                waited_ahead = round(time.monotonic() - waiting, 1)
                if ahead is not None:
                    shutil.copyfile(ahead, target)
            if ahead is not None:
                generated = {"profile": "made ahead of time", "provider": "image cache", "seed": seed, "node_seconds_ahead": image_cache.seconds_of(name), "execution": image_cache.meta_of(name).get("execution")}
            else:
                generated = generate(attempt_prompt, target, width, height, steps, seed=seed) if seed is not None else generate(attempt_prompt, target, width, height, steps)  # type: ignore[misc]
                if seed is not None and not tries and not force and target.is_file():
                    image_cache.put(image_cache.key(attempt_prompt, width, height, steps, seed), target)
            elapsed = round((time.monotonic() - started) * 1000)
            actual_width, actual_height = _png_dimensions(target)
            if premium:
                try:
                    _require_premium_dimensions(actual_width, actual_height)
                except SceneAssetError:
                    target.unlink(missing_ok=True)
                    raise
            found, measured = image_checks.defects(target, others)
            if rules.get("repair_words") and any(item["defect"] == "text-in-image" and "source" not in item for item in found):
                # A readable word is blurred where it is (deterministic, no model, no new picture) and the picture is read again: what is still readable is still a defect.
                blurred = image_checks.suppress_words(target, int(rules.get("repair_margin_px") or 12))
                if blurred:
                    found, measured = image_checks.defects(target, others)
                    measured["words_blurred"] = blurred
            repeat_cost, repeat_tokens = 0.0, {"input": 0, "output": 0}
            if image_review.available():
                # The cheap measures only propose a repeat. A dark hall and a dark conveyor are close for them and different for a person, so the model decides.
                for candidate in [item for item in found if item["defect"] == "near-duplicate"]:
                    other = next((project / item["path"] for item in plan["assets"] if item.get("scene_id") == candidate["of"] and item.get("path")), None)
                    verdict = image_review.repeated(target, other) if other is not None else {"unavailable": "the other picture is not there"}
                    repeat_cost += float(verdict.get("cost_usd") or 0.0)
                    _note_call(trace_events, "image.repeat-review", scene_id, len(tries) + 1, verdict)
                    repeat_tokens = {name: repeat_tokens[name] + int((verdict.get("tokens") or {}).get(name, 0)) for name in repeat_tokens}
                    measured.setdefault("repeat_review", []).append({"of": candidate["of"], **{key: verdict[key] for key in ("repeated", "why", "unavailable") if key in verdict}})  # type: ignore[union-attr]
                    if verdict.get("repeated") is False:
                        found = [item for item in found if item is not candidate]
            if image_review.available():
                # The cut of the cheap measure also fires on a hall, a shelf or a table that has one long straight edge (real runs: three good pictures in a row refused). The model that looks at the picture says if it is stacked.
                candidates = [item for item in found if item["defect"] == "stacked-frames" and "source" not in item]
                if candidates:
                    measured["stacked_candidate"] = candidates[0].get("distance")
                    found = [item for item in found if item not in candidates]
            judgment: dict[str, Any] | None = None
            if not found:  # the review costs money: it looks only at a picture that the cheap checks passed
                judgment = image_review.review(target, message_scene)
                measured["vision"] = "unavailable" if "unavailable" in judgment else "made"
                _note_call(trace_events, "image.review", scene_id, len(tries) + 1, judgment)
                found = image_review.defects_of(judgment)
                if (redo or {}).get(scene_id):  # a person said what to draw: the judge may say that it doubts it, and does not put its own subject in its place
                    doubts = [item for item in found if item["defect"] == "off-message"]
                    if doubts:
                        measured["advisory"] = [{"defect": "off-message", "notes": item.get("notes", []), "better_subject": item.get("better_subject", "")} for item in doubts]
                        found = [item for item in found if item["defect"] != "off-message"]
            tries.append({"attempt": len(tries) + 1, "seed": seed if seed is not None else generated.get("resolved_seed", generated.get("seed")), "elapsed_ms": elapsed, "sha256": _digest(target),
                          "defects": found, "measured": measured, "vision_cost_usd": round((judgment or {}).get("cost_usd", 0.0) + repeat_cost, 6),
                          "vision_tokens": {name: int(((judgment or {}).get("tokens") or {}).get(name, 0)) + repeat_tokens[name] for name in repeat_tokens},
                          "vision_notes": (judgment or {}).get("notes", []), "vision_unavailable": (judgment or {}).get("unavailable")})
            if name is not None and found:
                image_cache.discard(name)
            event = {"name": "image.attempt", "attributes": {"scene": scene_id, "attempt": len(tries), "seed": tries[-1]["seed"], "elapsed_ms": elapsed,
                                                                         "sha256": tries[-1]["sha256"], "defects": ", ".join(str(item["defect"]) for item in found) or "none",
                                                                         "job": generated.get("job") or "", "waited_for_ahead_s": waited_ahead, "queue_seconds": generated.get("queue_seconds") or 0.0, **_gpu_of(generated), "words_blurred": ", ".join(measured.get("words_blurred", [])) or "none", "made_ahead": generated.get("profile") == "made ahead of time", "node_seconds_ahead": generated.get("node_seconds_ahead") or 0.0, "node_seconds": generated.get("node_seconds") or 0.0,
                                                                         "ocr": measured["ocr"], "vision": measured.get("vision", "not-made"), "vision_cost_usd": tries[-1]["vision_cost_usd"]}}
            with _EVENTS_LOCK:
                trace_events.append(event)
            if found and all(item["defect"] == "off-message" for item in found) and sum(1 for item in tries if any(d["defect"] == "off-message" for d in item["defects"])) >= (edge_limit if scene_id in edge_ids else off_message_limit):
                # The judge has asked for another subject twice. A third picture would only be a third opinion, and a good picture of the domain is better than a failed Line: it is kept, with the doubt in the record.
                measured["advisory"] = [{"defect": "off-message", "notes": item.get("notes", []), "better_subject": item.get("better_subject", "")} for item in found]
                tries[-1]["defects"] = []
                tries[-1]["advisory"] = measured["advisory"]
                event["attributes"]["defects"] = "off-message (kept: the judge asked twice)"
                found = []
            with _EVENTS_LOCK:
                _write_json(trace_path, trace_events)  # at every attempt: a Skill that is stopped by its time limit still leaves what it measured
            if not found:
                spare = target.with_name(f"{target.stem}-take{len(tries)}.png")
                shutil.copyfile(target, spare)
                takes.append({"quality": int((judgment or {}).get("quality") or 3), "file": spare, "index": len(tries) - 1, "measured": measured, "generated": generated, "found": found})
            elif keep_best:
                spare = target.with_name(f"{target.stem}-take{len(tries)}.png")
                shutil.copyfile(target, spare)
                refused.append({"quality": int((judgment or {}).get("quality") or 2), "file": spare, "index": len(tries) - 1, "measured": measured, "generated": generated, "found": found})
            if len(takes) >= wanted or len(tries) >= MAXIMUM_IMAGE_ATTEMPTS + wanted - 1 or not can_seed:
                break
            written = sum(1 for item in tries if any(d["defect"] == "text-in-image" for d in item["defects"]))
            if safe_subjects and written >= written_before_fallback and any(item["defect"] == "text-in-image" for item in found):
                fallback = safe_subjects[int(hashlib.sha256(scene_id.encode()).hexdigest(), 16) % len(safe_subjects)]  # the judge's own subjects also got letters: one that cannot have them
                found = [{**item, "better_subject": fallback} if item["defect"] == "text-in-image" else item for item in found]
            off_message = next((item for item in found if item.get("better_subject") and (item["defect"] == "off-message" or (item["defect"] == "text-in-image" and written >= 2))), None)
            if off_message:  # a new seed would draw the same wrong subject again (or a document that always gets writing): the subject the judge proposes replaces the old one
                full_prompt = _prompt_for_subject(prompt, str(off_message["better_subject"]), full_prompt, imagery)
                prompt_rewrite = {"reason": off_message["defect"], "from_subject": prompt.split(",", 1)[0], "better_subject": off_message["better_subject"], "attempt": len(tries)}
            target.unlink(missing_ok=True)  # another picture of the same prompt: a new seed, since the same request returns the same picture
            seed = secrets.randbelow(2**31)
        chosen = len(tries) - 1
        if takes:  # the best of the clean ones, the earlier one when two are equally good
            best = max(takes, key=lambda item: (item["quality"], -item["index"]))
            chosen, measured, generated, found = best["index"], {**best["measured"], "chosen_of": len(takes), "quality": best["quality"]}, best["generated"], best["found"]
            shutil.copyfile(best["file"], target)
        elif refused:  # none passed: the one with the least wrong in it, then the best looking
            best = min(refused, key=lambda item: (len(item["found"]), -item["quality"], item["index"]))
            chosen, generated, found = best["index"], best["generated"], []
            measured = {**best["measured"], "quality": best["quality"], "kept_although": [{key: value for key, value in item.items() if key in ("defect", "notes")} for item in best["found"]]}
            tries[chosen] = {**tries[chosen], "defects": [], "advisory": measured["kept_although"]}
            shutil.copyfile(best["file"], target)
        for item in [*takes, *refused]:
            item["file"].unlink(missing_ok=True)
        record = {
            "scene_id": scene_id, "path": str(target.relative_to(project)), "prompt": full_prompt,
            "model": generated.get("profile"), "width": actual_width, "height": actual_height,
            "bytes": target.stat().st_size, "sha256": _digest(target), "elapsed_ms": elapsed,
            "runtime": "connected-image-endpoint", "attempts": tries, "defects": found, "quality_checks": measured,
            "total_elapsed_ms": sum(item["elapsed_ms"] for item in tries),
            "provenance": {"kind": "model-generated", "provider": generated.get("provider") or "Atom Server"},
            "cost_usd": round(generated.get("cost_usd", 0.0) + sum(item["vision_cost_usd"] for item in tries), 6),
            "rights": {"status": "model-terms-not-verified", "review_required": True},
            "rights_review_status": "not_reviewed",
        }
        if prompt_rewrite:
            record["prompt_rewrite"] = prompt_rewrite
        if tries[chosen]["seed"] is not None:
            record["seed"] = tries[chosen]["seed"]  # the seed that made the kept picture; the same prompt and seed give the same picture
        execution = generated.get("execution")
        if isinstance(execution, dict):
            record["generation_execution"] = {
                key: execution[key] for key in ("elapsed_ms", "backend", "gpu", "resource_policy") if key in execution
            }
        with guard:
            plan["assets"] = [item for item in plan["assets"] if item.get("scene_id") != scene_id]
            plan["assets"].append(record)
            plan["review_status"] = "needs_review"
            if scene_id in {"hook", "cta"} and isinstance(storyboard.get("bookend_assets"), dict):
                storyboard["bookend_assets"][scene_id]["image_path"] = record["path"]
            else:
                scene["image_path"] = record["path"]
            results.append(record)
            _write_json(story_path, storyboard)
            _write_json(plan_path, plan)

    if previous is not None:
        kept = _keep_pictures(project, previous, eligible, set(redo or {}), plan, storyboard)
        results.extend(kept)
        eligible = [scene for scene in eligible if str(scene.get("id")) not in {str(record["scene_id"]) for record in kept}]
        _write_json(story_path, storyboard)
        _write_json(plan_path, plan)
    workers = max(1, min(len(eligible), int(os.environ.get("ATOM_IMAGE_WORKERS", "1") or 1)))
    if workers == 1:
        for scene in eligible:
            make_scene(scene)
    else:  # the node draws one picture at a time and keeps a queue: while one picture is looked at, the next ones are already waiting for the GPU
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            errors = [future.exception() for future in [pool.submit(make_scene, scene) for scene in eligible]]
        failed = next((error for error in errors if error is not None), None)
        if failed is not None:
            raise failed
        ids = [str(item.get("id")) for item in eligible]
        results.sort(key=lambda record: ids.index(str(record["scene_id"])) if str(record["scene_id"]) in ids else len(ids))
    all_assets = [item for item in plan["assets"] if item.get("path") and (project / item["path"]).is_file()]
    _write_json(trace_path, trace_events)
    latest = {str(item.get("scene_id")): item for item in all_assets}
    by_digest: dict[str, list[str]] = {}
    for scene_id, item in latest.items():
        by_digest.setdefault(str(item.get("sha256")), []).append(scene_id)
    repeated = sorted(ids for ids in by_digest.values() if len(ids) > 1)
    if repeated:
        raise SceneAssetError("Scenes received the same image: " + "; ".join(", ".join(ids) for ids in repeated) + ". Each scene needs its own picture")
    review = _write_review(project, storyboard, all_assets)
    return {"status": "succeeded", "skill": "scene-assets", "project_dir": str(project), "generated": len(results), "assets": results, "scene_plan_sha256": plan.get("scene_plan_sha256"), "plan": str(plan_path), "review": str(review), "recompose": f"atom skill scene-compose --storyboard {story_path} --output-dir {project}"}


def mark_scene_assets_reviewed(project_dir: Path) -> dict[str, Any]:
    project = project_dir.expanduser().resolve()
    plan_path = project / "asset-plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SceneAssetError("No asset-plan.json to approve") from error
    if not isinstance(plan, dict) or not plan.get("assets"):
        raise SceneAssetError("No generated scene assets to approve")
    missing = [item.get("path") for item in plan["assets"] if not isinstance(item, dict) or not item.get("path") or not (project / item["path"]).is_file()]
    if missing:
        raise SceneAssetError("Cannot approve missing image asset(s): " + ", ".join(str(item) for item in missing))
    for item in plan["assets"]:
        if not isinstance(item, dict):
            raise SceneAssetError("Asset plan contains an invalid rights record")
        rights = item.get("rights")
        if not isinstance(rights, dict):
            item["rights"] = {"status": "unknown", "review_required": True}
    if _uses_premium_quality_profile(project):
        storyboard = _read_storyboard(project)
        assets_by_scene = {item.get("scene_id"): item for item in plan["assets"] if isinstance(item, dict)}
        required = [scene for scene in _asset_scenes(storyboard) if _premium_asset_required(scene)]
        missing_required = [str(scene.get("id")) for scene in required if scene.get("id") not in assets_by_scene]
        if missing_required:
            raise SceneAssetError("Premium approval requires generated assets for: " + ", ".join(missing_required))
        for scene in required:
            asset = assets_by_scene[scene.get("id")]
            actual_width, actual_height = _png_dimensions(project / str(asset["path"]))
            _require_premium_dimensions(actual_width, actual_height)
    plan["review_status"] = "approved_by_operator"
    plan["review_scope"] = "visual-and-technical; rights remain separately unverified"
    plan["asset_set"] = "asset-plan.json"
    plan["approved_assets"] = [{"scene_id": item["scene_id"], "sha256": item["sha256"]} for item in plan["assets"]]
    plan["reviewed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _write_json(plan_path, plan)
    return {"status": "succeeded", "skill": "scene-assets", "review_status": plan["review_status"], "plan": str(plan_path)}
