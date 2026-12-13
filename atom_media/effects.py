#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Composable, deterministic motion components for Atom media scenes."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import mimetypes
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any


SCHEMA = "atom.media-effects/v1"
RECIPES = ("newsletter-editorial", "data-story", "premium-newsletter", "premium-v2")
COMPONENTS = (
    "kinetic-type", "image-parallax", "image-motion", "stat-callout", "brand-motion-kit", "editorial-pacing",
    "lower-third", "quote-card", "kinetic-captions", "number-counter", "bar-chart",
    "line-chart", "flow-diagram", "section-label", "image-treatment", "scene-transition",
)
THEME_DEFAULTS = {
    "background": "#111722",
    "foreground": "#f5f3ee",
    "accent": "#54d6bd",
    "muted": "#b8c5d0",
}
_COLORS = frozenset(THEME_DEFAULTS)
_EFFECTS = frozenset(COMPONENTS)
_SCENE_ONLY = frozenset(("image-parallax", "image-motion", "stat-callout", "lower-third", "quote-card", "kinetic-captions", "number-counter", "bar-chart", "line-chart", "flow-diagram", "image-treatment"))


class MediaEffectsError(ValueError):
    pass


def _text(value: Any, field: str, limit: int = 160) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise MediaEffectsError(f"{field} must be a nonempty string of at most {limit} characters")
    return value.strip()


def _number(value: Any, field: str, *, minimum: float | None = None, maximum: float | None = None) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise MediaEffectsError(f"{field} must be a finite number")
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        bounds = f"from {minimum} through {maximum}" if minimum is not None and maximum is not None else f"at least {minimum}" if minimum is not None else f"at most {maximum}"
        raise MediaEffectsError(f"{field} must be {bounds}")
    return float(value)


def _chart_items(value: Any, field: str, minimum_count: int, maximum_count: int, label_key: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not minimum_count <= len(value) <= maximum_count:
        raise MediaEffectsError(f"{field} must contain {minimum_count} to {maximum_count} items")
    result = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise MediaEffectsError(f"{field}[{index}] must be an object")
        result.append({"label": _text(item.get(label_key), f"{field}[{index}].{label_key}", 24), "value": _number(item.get("value"), f"{field}[{index}].value")})
    return result


def _image_data(project_dir: Path, relative: Any, field: str) -> str:
    if not isinstance(relative, str) or not relative:
        raise MediaEffectsError(f"{field} must name a project image")
    candidate = Path(relative)
    if candidate.is_absolute():
        raise MediaEffectsError(f"{field} must be relative to the project directory")
    path = (project_dir / candidate).resolve()
    try:
        path.relative_to(project_dir.resolve())
    except ValueError as error:
        raise MediaEffectsError(f"{field} escapes the project directory") from error
    if not path.is_file() or path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise MediaEffectsError(f"{field} must reference an existing PNG, JPEG, or WebP image")
    if path.stat().st_size > 16 * 1024 * 1024:
        raise MediaEffectsError(f"{field} must be 16 MB or smaller")
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def normalize_effects(value: Any, project_dir: Path | None = None) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise MediaEffectsError("effects must be an array")
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        field = f"effects[{index}]"
        if not isinstance(item, dict):
            raise MediaEffectsError(f"{field} must be an object")
        kind = item.get("type")
        if not isinstance(kind, str) or kind not in _EFFECTS:
            raise MediaEffectsError(f"{field}.type must be one of: {', '.join(sorted(_EFFECTS))}")
        if kind in seen:
            raise MediaEffectsError(f"{field}.type duplicates {kind}")
        seen.add(kind)
        if kind == "brand-motion-kit":
            theme = item.get("theme", {})
            _theme(theme)
            normalized.append({"type": kind, "theme": dict(theme)})
        elif kind == "kinetic-type":
            entrance, emphasis = item.get("entrance", "rise"), item.get("emphasis", "underline")
            if entrance not in ("rise", "fade", "pop") or emphasis not in ("none", "underline", "highlight"):
                raise MediaEffectsError(f"{field} has an unsupported entrance or emphasis")
            normalized.append({"type": kind, "entrance": entrance, "emphasis": emphasis})
        elif kind == "editorial-pacing":
            tempo = item.get("tempo", "balanced")
            if tempo not in ("calm", "balanced", "energetic"):
                raise MediaEffectsError(f"{field}.tempo must be calm, balanced, or energetic")
            normalized.append({"type": kind, "tempo": tempo})
        elif kind == "stat-callout":
            result = {"type": kind, "value": _text(item.get("value"), f"{field}.value", 48), "label": _text(item.get("label"), f"{field}.label", 120)}
            if item.get("source") is not None:
                result["source"] = _text(item["source"], f"{field}.source", 180)
            normalized.append(result)
        elif kind == "image-parallax":
            direction, intensity = item.get("direction", "right"), item.get("intensity", 0.035)
            if direction not in ("left", "right"):
                raise MediaEffectsError(f"{field}.direction must be left or right")
            if not isinstance(intensity, (int, float)) or isinstance(intensity, bool) or not 0 < intensity <= 0.12:
                raise MediaEffectsError(f"{field}.intensity must be greater than 0 and at most 0.12")
            if project_dir is None:
                raise MediaEffectsError(f"{field} needs a project directory to resolve its image layers")
            normalized.append({
                "type": kind,
                "direction": direction,
                "intensity": float(intensity),
                "background": _image_data(project_dir, item.get("background_path"), f"{field}.background_path"),
                "foreground": _image_data(project_dir, item.get("foreground_path"), f"{field}.foreground_path"),
            })
        elif kind == "image-motion":
            mode = item.get("mode", "static")
            if mode not in ("static", "slow-push", "slow-pull", "horizontal-drift"):
                raise MediaEffectsError(f"{field}.mode must be static, slow-push, slow-pull, or horizontal-drift")
            direction = item.get("direction", "right")
            if direction not in ("left", "right"):
                raise MediaEffectsError(f"{field}.direction must be left or right")
            normalized.append({"type": kind, "mode": mode, "direction": direction})
        elif kind == "lower-third":
            result = {"type": kind, "label": _text(item.get("label"), f"{field}.label", 48)}
            for key in ("detail", "source"):
                if item.get(key) is not None:
                    result[key] = _text(item[key], f"{field}.{key}", 100)
            normalized.append(result)
        elif kind == "quote-card":
            result = {"type": kind, "quote": _text(item.get("quote"), f"{field}.quote", 320)}
            if item.get("attribution") is not None:
                result["attribution"] = _text(item["attribution"], f"{field}.attribution", 80)
            normalized.append(result)
        elif kind == "kinetic-captions":
            cues = item.get("cues")
            if not isinstance(cues, list) or not cues or len(cues) > 24:
                raise MediaEffectsError(f"{field}.cues must contain 1 to 24 timed cues")
            normalized_cues, previous_end = [], 0.0
            for cue_index, cue in enumerate(cues):
                if not isinstance(cue, dict):
                    raise MediaEffectsError(f"{field}.cues[{cue_index}] must be an object")
                start = _number(cue.get("start_seconds"), f"{field}.cues[{cue_index}].start_seconds", minimum=0)
                end = _number(cue.get("end_seconds"), f"{field}.cues[{cue_index}].end_seconds", minimum=0.1)
                if start < previous_end or end <= start:
                    raise MediaEffectsError(f"{field}.cues must be ordered and cannot overlap")
                text = _text(cue.get("text"), f"{field}.cues[{cue_index}].text", 140)
                normalized_cues.append({"start_seconds": start, "end_seconds": end, "text": text})
                previous_end = end
            normalized.append({"type": kind, "cues": normalized_cues})
        elif kind == "number-counter":
            decimals = item.get("decimals", 0)
            if not isinstance(decimals, int) or isinstance(decimals, bool) or not 0 <= decimals <= 2:
                raise MediaEffectsError(f"{field}.decimals must be an integer from 0 through 2")
            result = {"type": kind, "value": _number(item.get("value"), f"{field}.value", minimum=-1e12, maximum=1e12), "label": _text(item.get("label"), f"{field}.label", 80), "duration_seconds": _number(item.get("duration_seconds", 1.2), f"{field}.duration_seconds", minimum=0.2, maximum=5), "decimals": decimals}
            for key in ("prefix", "suffix"):
                text = item.get(key, "")
                if not isinstance(text, str):
                    raise MediaEffectsError(f"{field}.{key} must be a string")
                result[key] = _text(text, f"{field}.{key}", 12) if text.strip() else ""
            normalized.append(result)
        elif kind == "bar-chart":
            items = _chart_items(item.get("items"), f"{field}.items", 2, 6, "label")
            if any(entry["value"] < 0 for entry in items):
                raise MediaEffectsError(f"{field}.items values must be zero or greater")
            normalized.append({"type": kind, "title": _text(item.get("title"), f"{field}.title", 80), "items": items})
        elif kind == "line-chart":
            normalized.append({"type": kind, "title": _text(item.get("title"), f"{field}.title", 80), "points": _chart_items(item.get("points"), f"{field}.points", 2, 8, "label")})
        elif kind == "flow-diagram":
            steps = item.get("steps")
            if not isinstance(steps, list) or not 2 <= len(steps) <= 5:
                raise MediaEffectsError(f"{field}.steps must contain 2 to 5 steps")
            normalized.append({"type": kind, "steps": [_text(step, f"{field}.steps[{step_index}]", 48) for step_index, step in enumerate(steps)]})
        elif kind == "section-label":
            normalized.append({"type": kind, "text": _text(item.get("text"), f"{field}.text", 40)})
        elif kind == "image-treatment":
            style = item.get("style", "cinematic")
            if style not in ("cinematic", "warm", "cool", "mono"):
                raise MediaEffectsError(f"{field}.style must be cinematic, warm, cool, or mono")
            normalized.append({"type": kind, "style": style})
        elif kind == "scene-transition":
            mode = item.get("mode", "wipe")
            if mode not in ("cut", "fade", "dissolve", "wipe", "push", "none"):
                raise MediaEffectsError(f"{field}.mode must be cut, dissolve, wipe, push, or none")
            normalized.append({"type": kind, "mode": mode, "duration_seconds": _number(item.get("duration_seconds", 0.45), f"{field}.duration_seconds", minimum=0.2, maximum=2)})
    return normalized


def _theme(value: Any, base: Any = None) -> dict[str, str]:
    if not isinstance(value, dict):
        raise MediaEffectsError("theme must be an object")
    result = dict(THEME_DEFAULTS)
    if isinstance(base, dict):
        result.update({key: color for key, color in base.items() if key in _COLORS})
    for key, color in value.items():
        if key not in _COLORS or not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
            raise MediaEffectsError("theme colors must use background, foreground, accent, or muted with #RRGGBB values")
        try:
            int(color[1:], 16)
        except ValueError as error:
            raise MediaEffectsError(f"theme.{key} must use a valid #RRGGBB color") from error
        result[key] = color
    return result


def _merge_effects(scene: dict[str, Any], additions: list[dict[str, Any]]) -> None:
    current = scene.get("effects", [])
    if not isinstance(current, list):
        raise MediaEffectsError(f"scene {scene.get('id', '<unknown>')} effects must be an array")
    if any(not isinstance(effect, dict) or not isinstance(effect.get("type"), str) or effect.get("type") not in _EFFECTS for effect in current):
        raise MediaEffectsError(f"scene {scene.get('id', '<unknown>')} has an unsupported effect")
    by_type = {effect["type"]: effect for effect in current}
    for effect in additions:
        by_type[effect["type"]] = effect
    scene["effects"] = list(by_type.values())


def apply_config(project: dict[str, Any], config: dict[str, Any], project_dir: Path) -> dict[str, Any]:
    if config.get("schema_version") != SCHEMA:
        raise MediaEffectsError(f"Effects file must use schema {SCHEMA}")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes or any(not isinstance(scene, dict) for scene in scenes):
        raise MediaEffectsError("Scene project has no valid scenes")
    if "theme" in config:
        project["theme"] = _theme(config["theme"], project.get("theme"))
    global_effects = normalize_effects(config.get("effects", []), project_dir)
    if any(effect["type"] in _SCENE_ONLY for effect in global_effects):
        raise MediaEffectsError("Visual, data, and caption effects must be assigned to specific scenes")
    brand = next((effect for effect in global_effects if effect["type"] == "brand-motion-kit"), None)
    if brand:
        project["theme"] = _theme(brand["theme"], project.get("theme"))
        global_effects = [effect for effect in global_effects if effect["type"] != "brand-motion-kit"]
    for scene in scenes:
        if global_effects:
            _merge_effects(scene, global_effects)
    scene_effects = config.get("scenes", {})
    if not isinstance(scene_effects, dict):
        raise MediaEffectsError("scenes must map scene IDs to effect arrays")
    scene_by_id = {str(scene.get("id")): scene for scene in scenes}
    for scene_id, effects in scene_effects.items():
        if scene_id not in scene_by_id:
            raise MediaEffectsError(f"Unknown scene ID in effects configuration: {scene_id}")
        selected = normalize_effects(effects, project_dir)
        profile = project.get("style_profile", {})
        motion_profile = profile.get("motion", {}) if isinstance(profile, dict) else {}
        allowed_image_modes = motion_profile.get("image_modes")
        transition_profile = profile.get("transitions", {}) if isinstance(profile, dict) else {}
        allowed_transitions = transition_profile.get("allowed")
        for effect in selected:
            if effect["type"] == "image-motion" and isinstance(allowed_image_modes, list) and effect["mode"] not in allowed_image_modes:
                raise MediaEffectsError(f"Scene {scene_id} image motion {effect['mode']} is not allowed by the selected style profile")
            if effect["type"] == "scene-transition" and isinstance(allowed_transitions, list):
                transition_mode = "dissolve" if effect["mode"] == "fade" else effect["mode"]
                if transition_mode not in allowed_transitions:
                    raise MediaEffectsError(f"Scene {scene_id} transition {effect['mode']} is not allowed by the selected style profile")
        if any(effect["type"] == "brand-motion-kit" for effect in selected):
            raise MediaEffectsError("brand-motion-kit must be configured globally, not inside a scene")
        scene = scene_by_id[scene_id]
        current_types = {effect.get("type") for effect in scene.get("effects", []) if isinstance(effect, dict)}
        selected_types = {effect["type"] for effect in selected}
        panels = {"quote-card", "bar-chart", "line-chart", "flow-diagram"}
        value_cards = {"stat-callout", "number-counter"}
        combined_types = current_types | selected_types
        if len(combined_types & panels) > 1 or (combined_types & panels and combined_types & value_cards) or len(combined_types & value_cards) > 1:
            raise MediaEffectsError(f"Scene {scene_id} can contain one main content panel or one metric card, not both")
        if "image-treatment" in selected_types and not scene.get("image") and "image-parallax" not in current_types | selected_types:
            raise MediaEffectsError(f"Scene {scene_id} needs an image or image-parallax layers for image-treatment")
        scene_duration = scene.get("duration_seconds", 0)
        for effect in selected:
            if effect["type"] == "quote-card" and effect["quote"] not in scene.get("source_quotes", []):
                raise MediaEffectsError(f"Scene {scene_id} quote-card text must match an exact source quote")
            if effect["type"] == "kinetic-captions" and effect["cues"][-1]["end_seconds"] > scene_duration:
                raise MediaEffectsError(f"Scene {scene_id} caption cues must end within the scene duration")
        _merge_effects(scene, selected)
    project["effect_recipe"] = project.get("effect_recipe") or "custom"
    return project


def apply_recipe(project: dict[str, Any], recipe: str) -> dict[str, Any]:
    if recipe not in RECIPES:
        raise MediaEffectsError(f"Recipe must be one of: {', '.join(RECIPES)}")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes or any(not isinstance(scene, dict) for scene in scenes):
        raise MediaEffectsError("Scene project has no valid scenes")
    project["theme"] = dict(project.get("theme") or THEME_DEFAULTS)
    style = project.get("style_profile", {})
    quality_policy = style.get("quality_policy", {}) if isinstance(style, dict) else {}
    quote_card_limit = int(quality_policy.get("maximum_quote_cards", 1)) if isinstance(quality_policy, dict) else 1
    quote_cards_added = 0
    transition_profile = style.get("transitions", {}) if isinstance(style, dict) else {}
    allowed_transitions = transition_profile.get("allowed", ["cut"])
    transition_mode = next((mode for mode in ("dissolve", "wipe", "push") if mode in allowed_transitions), "cut")
    transition_duration = transition_profile.get("dissolve_seconds", transition_profile.get("wipe_seconds", 0.4))
    for scene in scenes:
        current = scene.get("effects", [])
        if not isinstance(current, list) or any(not isinstance(effect, dict) or not isinstance(effect.get("type"), str) or effect.get("type") not in _EFFECTS for effect in current):
            raise MediaEffectsError(f"scene {scene.get('id', '<unknown>')} has an invalid effects array")
        reset = {"kinetic-type", "editorial-pacing"}
        if recipe != "premium-newsletter":
            reset.add("stat-callout")
        if recipe in ("premium-newsletter", "premium-v2"):
            reset |= {"section-label", "scene-transition", "quote-card"}
        if recipe == "premium-v2":
            reset |= {"image-motion", "image-treatment"}
        scene["effects"] = [effect for effect in current if effect.get("type") not in reset]
    if recipe == "newsletter-editorial":
        additions = [
            {"type": "kinetic-type", "entrance": "rise", "emphasis": "underline"},
            {"type": "editorial-pacing", "tempo": "balanced"},
        ]
        for scene in scenes:
            _merge_effects(scene, additions)
    elif recipe == "data-story":
        for scene in scenes:
            if scene.get("kind") == "hook":
                _merge_effects(scene, [{"type": "kinetic-type", "entrance": "pop", "emphasis": "highlight"}])
            elif scene.get("kind") == "content":
                _merge_effects(scene, [{"type": "kinetic-type", "entrance": "rise", "emphasis": "underline"}, {"type": "editorial-pacing", "tempo": "energetic"}])
                metric = scene.get("metric")
                if isinstance(metric, dict):
                    _merge_effects(scene, normalize_effects([{"type": "stat-callout", "value": metric.get("value"), "label": metric.get("label"), "source": metric.get("source_quote")}]))
    elif recipe == "premium-newsletter":
        content_index = 0
        for scene in scenes:
            additions = [
                {"type": "kinetic-type", "entrance": "rise", "emphasis": "highlight" if scene.get("kind") == "hook" else "underline"},
                {"type": "editorial-pacing", "tempo": "balanced"},
                {"type": "scene-transition", "mode": transition_mode, "duration_seconds": transition_duration},
            ]
            if scene.get("kind") == "hook":
                additions.append({"type": "section-label", "text": "THE STORY"})
            elif scene.get("kind") == "cta":
                additions.append({"type": "section-label", "text": "TAKEAWAY"})
            else:
                content_index += 1
                additions.append({"type": "section-label", "text": f"INSIGHT {content_index:02d}"})
                types = {effect.get("type") for effect in scene["effects"] if isinstance(effect, dict)}
                quotes = scene.get("source_quotes")
                panels = {"quote-card", "bar-chart", "line-chart", "flow-diagram", "stat-callout", "number-counter"}
                if quote_cards_added < quote_card_limit and not scene.get("image") and not types.intersection(panels) and isinstance(quotes, list) and quotes and isinstance(quotes[0], str) and quotes[0].strip() and len(quotes[0]) <= 320:
                    additions.append({"type": "quote-card", "quote": quotes[0], "attribution": "SOURCE"})
                    quote_cards_added += 1
            _merge_effects(scene, normalize_effects(additions))
    else:
        transition_modes = [mode for mode in ("push", "wipe", "cut") if mode in allowed_transitions]
        if not transition_modes:
            transition_modes = ["cut"]
        for index, scene in enumerate(scenes):
            if scene.get("kind") == "hook":
                scene["layout"] = "hero-image"
            elif scene.get("kind") == "cta":
                scene["layout"] = "closing-frame"
            else:
                visual_mode = scene.get("visual_mode")
                requested_layout = scene.get("layout")
                if visual_mode == "data_graphic":
                    if not isinstance(scene.get("metric"), dict):
                        raise MediaEffectsError(f"Scene {scene.get('id')} uses data_graphic without a source-backed metric")
                    scene["layout"] = "metric-highlight"
                elif visual_mode == "diagram" or requested_layout == "process-flow":
                    steps = scene.get("diagram_steps")
                    if not isinstance(steps, list) or not 2 <= len(steps) <= 5 or any(not isinstance(step, str) or not step.strip() for step in steps):
                        raise MediaEffectsError(f"Scene {scene.get('id')} uses process-flow without 2 to 5 nonempty diagram_steps")
                    scene["layout"] = "process-flow"
                elif requested_layout in {"hero-image", "closing-frame", "split-editorial", "evidence-card"}:
                    scene["layout"] = requested_layout
                    if requested_layout == "evidence-card" and not scene.get("source_quotes"):
                        raise MediaEffectsError(f"Scene {scene.get('id')} uses evidence-card without a source quote")
                elif visual_mode in {"generated_image", "supplied_image"}:
                    scene["layout"] = "split-editorial"
                elif visual_mode == "quote":
                    scene["layout"] = "evidence-card"
                elif scene.get("image"):
                    scene["layout"] = "split-editorial"
                else:
                    scene["layout"] = "evidence-card"
            additions = [
                {"type": "kinetic-type", "entrance": "pop" if scene.get("kind") == "hook" else "rise", "emphasis": "highlight" if scene.get("kind") in ("hook", "cta") else "underline"},
                {"type": "editorial-pacing", "tempo": "energetic" if scene.get("layout") == "process-flow" else "balanced"},
                {"type": "scene-transition", "mode": transition_modes[index % len(transition_modes)], "duration_seconds": transition_duration},
            ]
            if scene.get("image"):
                additions.extend([
                    {"type": "image-motion", "mode": "slow-push" if index % 2 == 0 else "horizontal-drift", "direction": "right" if index % 2 == 0 else "left"},
                    {"type": "image-treatment", "style": "cinematic"},
                ])
            if scene.get("layout") == "evidence-card" and quote_cards_added < quote_card_limit:
                quotes = scene.get("source_quotes")
                if isinstance(quotes, list) and quotes and isinstance(quotes[0], str) and quotes[0].strip():
                    additions.append({"type": "quote-card", "quote": quotes[0], "attribution": "SOURCE"})
                    quote_cards_added += 1
            _merge_effects(scene, normalize_effects(additions))
    project["effect_recipe"] = recipe
    return project


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaEffectsError(f"Cannot read JSON file: {path}") from error
    if not isinstance(value, dict):
        raise MediaEffectsError(f"JSON file must contain an object: {path}")
    return value


def apply_to_bundle(bundle_dir: Path, *, recipe: str | None = None, effects_path: Path | None = None, config: dict[str, Any] | None = None) -> dict[str, Any]:
    if sum(value is not None for value in (recipe, effects_path, config)) != 1:
        raise MediaEffectsError("Choose exactly one of a recipe, an effects file, or a component configuration")
    bundle = bundle_dir.resolve()
    scene_path, html_path, manifest_path = bundle / "scene.json", bundle / "index.html", bundle / "manifest.json"
    if not bundle.is_dir() or not all(path.is_file() for path in (scene_path, html_path, manifest_path)):
        raise MediaEffectsError("Scene project is incomplete. Run atom skill scene-compose first.")
    project, manifest = _read_json(scene_path), _read_json(manifest_path)
    if project.get("schema_version") != "atom.media-scene/v1":
        raise MediaEffectsError("Unsupported scene project schema")
    effects_sha256 = None
    if recipe:
        project = apply_recipe(project, recipe)
    elif effects_path is not None:
        effects_path = effects_path.expanduser().resolve()
        effects_data = effects_path.read_bytes()
        effects_sha256 = hashlib.sha256(effects_data).hexdigest()
        try:
            effects_config = json.loads(effects_data)
        except json.JSONDecodeError as error:
            raise MediaEffectsError(f"Cannot read JSON file: {effects_path}") from error
        if not isinstance(effects_config, dict):
            raise MediaEffectsError(f"JSON file must contain an object: {effects_path}")
        project = apply_config(project, effects_config, bundle)
    else:
        assert config is not None
        effects_sha256 = hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        project = apply_config(project, config, bundle)
    from atom_media.scene import _render_html

    staged: list[tuple[Path, Path]] = []
    temporary_dir = Path(tempfile.mkdtemp(prefix=".atom-effects-", dir=bundle))
    try:
        scene_temp = temporary_dir / "scene.json"
        html_temp = temporary_dir / "index.html"
        manifest_temp = temporary_dir / "manifest.json"
        scene_temp.write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        html_temp.write_text(_render_html(project), encoding="utf-8")
        manifest["effects"] = {"schema": SCHEMA, "recipe": project["effect_recipe"], "config_sha256": effects_sha256}
        manifest_temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for source, destination in ((scene_temp, scene_path), (html_temp, html_path), (manifest_temp, manifest_path)):
            fd, name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=bundle)
            os.close(fd)
            staged_path = Path(name)
            shutil.copyfile(source, staged_path)
            staged.append((staged_path, destination))
        for source, destination in staged:
            os.replace(source, destination)
    finally:
        for source, _ in staged:
            source.unlink(missing_ok=True)
        shutil.rmtree(temporary_dir, ignore_errors=True)
    components = {effect["type"] for scene in project["scenes"] for effect in scene.get("effects", [])}
    if project.get("theme"):
        components.add("brand-motion-kit")
    return {"status": "succeeded", "skill": "scene-effects", "recipe": project["effect_recipe"], "project_dir": str(bundle), "scenes": len(project["scenes"]), "components": sorted(components)}
