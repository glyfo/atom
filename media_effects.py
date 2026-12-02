#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Composable, deterministic motion components for Atom media scenes."""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any


SCHEMA = "atom.media-effects/v1"
RECIPES = ("newsletter-editorial", "data-story")
COMPONENTS = ("kinetic-type", "image-parallax", "stat-callout", "brand-motion-kit", "editorial-pacing")
THEME_DEFAULTS = {
    "background": "#111722",
    "foreground": "#f5f3ee",
    "accent": "#54d6bd",
    "muted": "#b8c5d0",
}
_COLORS = frozenset(THEME_DEFAULTS)
_EFFECTS = frozenset(("kinetic-type", "image-parallax", "stat-callout", "brand-motion-kit", "editorial-pacing"))


class MediaEffectsError(ValueError):
    pass


def _text(value: Any, field: str, limit: int = 160) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise MediaEffectsError(f"{field} must be a nonempty string of at most {limit} characters")
    return value.strip()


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
        else:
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
    if any(effect["type"] in ("image-parallax", "stat-callout") for effect in global_effects):
        raise MediaEffectsError("image-parallax and stat-callout must be assigned to specific scenes")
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
        if any(effect["type"] == "brand-motion-kit" for effect in selected):
            raise MediaEffectsError("brand-motion-kit must be configured globally, not inside a scene")
        _merge_effects(scene_by_id[scene_id], selected)
    project["effect_recipe"] = project.get("effect_recipe") or "custom"
    return project


def apply_recipe(project: dict[str, Any], recipe: str) -> dict[str, Any]:
    if recipe not in RECIPES:
        raise MediaEffectsError(f"Recipe must be one of: {', '.join(RECIPES)}")
    scenes = project.get("scenes")
    if not isinstance(scenes, list) or not scenes or any(not isinstance(scene, dict) for scene in scenes):
        raise MediaEffectsError("Scene project has no valid scenes")
    project["theme"] = dict(THEME_DEFAULTS)
    for scene in scenes:
        current = scene.get("effects", [])
        if not isinstance(current, list) or any(not isinstance(effect, dict) or not isinstance(effect.get("type"), str) or effect.get("type") not in _EFFECTS for effect in current):
            raise MediaEffectsError(f"scene {scene.get('id', '<unknown>')} has an invalid effects array")
        scene["effects"] = [effect for effect in current if effect.get("type") not in ("kinetic-type", "stat-callout", "editorial-pacing")]
    if recipe == "newsletter-editorial":
        additions = [
            {"type": "kinetic-type", "entrance": "rise", "emphasis": "underline"},
            {"type": "editorial-pacing", "tempo": "balanced"},
        ]
        for scene in scenes:
            _merge_effects(scene, additions)
    else:
        for scene in scenes:
            if scene.get("kind") == "hook":
                _merge_effects(scene, [{"type": "kinetic-type", "entrance": "pop", "emphasis": "highlight"}])
            elif scene.get("kind") == "content":
                _merge_effects(scene, [{"type": "kinetic-type", "entrance": "rise", "emphasis": "underline"}, {"type": "editorial-pacing", "tempo": "energetic"}])
                metric = scene.get("metric")
                if isinstance(metric, dict):
                    _merge_effects(scene, normalize_effects([{"type": "stat-callout", "value": metric.get("value"), "label": metric.get("label"), "source": metric.get("source_quote")}]))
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
    from media_scene import _render_html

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
