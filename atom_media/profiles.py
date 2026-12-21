#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Load reusable media inputs and compile them into a run-scoped style."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
from typing import Any


ROOT = Path(__file__).resolve().parents[1] / "media_profiles"
COMPOSITION_DIR = ROOT / "compositions"
FORMAT_DIR = ROOT / "formats"
QUALITY_DIR = ROOT / "quality"
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class MediaProfileError(ValueError):
    """A profile input is invalid or incompatible with another input."""


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MediaProfileError(f"Cannot read profile: {path}") from error
    if not isinstance(value, dict):
        raise MediaProfileError(f"Profile must be a JSON object: {path}")
    return value


def _catalog(directory: Path) -> list[str]:
    return sorted(path.stem for path in directory.glob("*.json"))


def available_compositions() -> list[str]:
    return _catalog(COMPOSITION_DIR)


def available_formats() -> list[str]:
    return _catalog(FORMAT_DIR)


def available_quality_profiles() -> list[str]:
    return _catalog(QUALITY_DIR)


def _load_catalog(directory: Path, profile_id: str, kind: str) -> dict[str, Any]:
    if profile_id not in _catalog(directory):
        raise MediaProfileError(f"Unknown {kind} profile '{profile_id}'")
    value = _read(directory / f"{profile_id}.json")
    if value.get("id") != profile_id or not isinstance(value.get("version"), str):
        raise MediaProfileError(f"Invalid {kind} profile '{profile_id}'")
    return value


def _load_profile(directory: Path, profile_id: str, kind: str, source_path: Path | None) -> tuple[dict[str, Any], Path]:
    if source_path is None:
        return _load_catalog(directory, profile_id, kind), directory / f"{profile_id}.json"
    value = _read(source_path)
    if value.get("id") != profile_id or not isinstance(value.get("version"), str) or not value["version"]:
        raise MediaProfileError(f"Invalid {kind} profile input '{source_path}'")
    return value, source_path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _color(value: object, field: str) -> str:
    if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
        raise MediaProfileError(f"{field} must be a #RRGGBB color")
    return value.upper()


def _brand_palette(brand: dict[str, Any]) -> dict[str, str]:
    raw = brand.get("palette", brand.get("colors"))
    if not isinstance(raw, dict):
        raise MediaProfileError("Brand Profile needs a palette object")
    aliases = {"paper": "background", "ink": "foreground"}
    palette = {aliases.get(key, key): _color(value, f"brand.palette.{key}") for key, value in raw.items()}
    if not {"background", "foreground", "accent"}.issubset(palette):
        raise MediaProfileError("Brand palette needs background, foreground, and accent roles")
    derived_panel = _blend(palette["background"], palette["foreground"], 0.12)
    derived_muted = _blend(palette["foreground"], palette["background"], 0.16)
    if palette.get("panel", palette["background"]) == palette["background"]:
        palette["panel"] = derived_panel
    if palette.get("muted", palette["foreground"]) == palette["foreground"]:
        palette["muted"] = derived_muted
    palette.setdefault("secondary", palette["accent"])
    palette.setdefault("highlight", palette["accent"])
    return palette


def _blend(first: str, second: str, amount: float) -> str:
    """Mix two validated colors; use the result for omitted style roles only."""
    left, right = first.lstrip("#"), second.lstrip("#")
    channels = [round(int(left[index:index + 2], 16) * (1 - amount) + int(right[index:index + 2], 16) * amount) for index in (0, 2, 4)]
    return "#" + "".join(f"{channel:02X}" for channel in channels)


def _brand_typography(brand: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    raw = brand.get("typography")
    if not isinstance(raw, dict):
        raise MediaProfileError("Brand Profile needs a typography object")
    fonts_raw = raw.get("fonts", raw)
    fonts: dict[str, Any] = {}
    if isinstance(fonts_raw, dict):
        for role in ("sans", "serif", "mono"):
            item = fonts_raw.get(role)
            if isinstance(item, str) and item.strip():
                fonts[role] = {"family": item.strip(), "weights": [400, 600, 700]}
            elif isinstance(item, dict) and isinstance(item.get("family"), str) and item["family"].strip():
                font = {"family": item["family"].strip(), "weights": item.get("weights", [400, 600, 700])}
                if item.get("file"):
                    font["file"] = item["file"]
                if item.get("license"):
                    font["license"] = item["license"]
                fonts[role] = font
    fonts.setdefault("sans", {"family": "Arial", "weights": [400, 600, 700]})
    fonts.setdefault("serif", {"family": "Georgia", "weights": [400, 600]})
    fonts.setdefault("mono", {"family": "Menlo", "weights": [400, 600]})
    scale_raw = raw.get("scale", raw.get("type_scale", {}))
    scale = {"hook": 104, "title": 76, "body": 44, "caption": 42, "label": 32, "detail": 32, "numeric": 80, "minimum": 32}
    if isinstance(scale_raw, dict):
        for key, value in scale_raw.items():
            if key in scale and isinstance(value, int) and not isinstance(value, bool):
                scale[key] = value
    if min(scale.values()) < 32 or max(scale.values()) > 240:
        raise MediaProfileError("Brand type sizes must be between 32 and 240 px")
    return fonts, scale


def resolve_media_profile(
    brand_path: Path, composition_id: str, format_id: str, quality_id: str, output_dir: Path,
    *, composition_path: Path | None = None, format_path: Path | None = None, quality_path: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate independent inputs and write immutable run-scoped profile artifacts."""
    brand = _read(brand_path)
    if brand.get("schema") not in {"atom.brand-profile/v1", None}:
        raise MediaProfileError("Unsupported Brand Profile schema")
    approval = brand.get("approval", {})
    if isinstance(approval, dict) and approval.get("status", "approved") != "approved":
        raise MediaProfileError("Brand Profile must be approved before a Media Run")
    validation = brand.get("validation", {})
    if isinstance(validation, dict) and validation.get("result") not in (None, "passed"):
        raise MediaProfileError("Brand Profile has unresolved validation failures")
    brand_meta = brand.get("brand", {})
    if not isinstance(brand_meta, dict):
        brand_meta = {}
    brand_id = brand_meta.get("id", brand.get("id", brand.get("brand_id", "unversioned-brand")))
    brand_version = brand_meta.get("version", brand.get("version", "unversioned"))
    if not isinstance(brand_id, str) or not brand_id or not isinstance(brand_version, str) or not brand_version:
        raise MediaProfileError("Brand Profile needs a brand id and version")

    composition, composition_source = _load_profile(COMPOSITION_DIR, composition_id, "composition", composition_path)
    output_format, format_source = _load_profile(FORMAT_DIR, format_id, "format", format_path)
    quality, quality_source = _load_profile(QUALITY_DIR, quality_id, "quality", quality_path)
    pattern = composition.get("pattern")
    recipe = composition.get("effects_recipe")
    from atom_media.scene import PATTERNS
    from atom_media.effects import RECIPES
    if pattern not in PATTERNS:
        raise MediaProfileError(f"Composition profile selects unsupported scene pattern: {pattern}")
    if recipe not in RECIPES:
        raise MediaProfileError(f"Composition profile selects unsupported effects recipe: {recipe}")
    canvas = output_format.get("canvas")
    safe = output_format.get("safe_area")
    if not isinstance(canvas, dict) or not all(isinstance(canvas.get(key), int) and canvas[key] > 0 for key in ("width", "height", "fps")):
        raise MediaProfileError("Format profile canvas must define positive width, height, and fps")
    if canvas != {"width": 1080, "height": 1920, "fps": 30}:
        raise MediaProfileError("The current Media Line supports vertical 1080x1920 video at 30 fps")
    if not isinstance(safe, dict) or not all(isinstance(safe.get(key), int) and safe[key] >= 0 for key in ("left", "right", "top", "bottom")):
        raise MediaProfileError("Format safe_area must define nonnegative left, right, top, and bottom")
    if safe["left"] + safe["right"] >= canvas["width"] or safe["top"] + safe["bottom"] >= canvas["height"]:
        raise MediaProfileError("Format safe areas leave no content area")
    channel = output_format.get("channel")
    if channel is not None and (
        not isinstance(channel, dict)
        or not isinstance(channel.get("id"), str)
        or not channel["id"].strip()
        or not isinstance(channel.get("placement"), str)
        or not channel["placement"].strip()
        or ("audience" in channel and (not isinstance(channel["audience"], str) or not channel["audience"].strip()))
    ):
        raise MediaProfileError("Format channel must define nonempty id and placement")
    target_duration = output_format.get("target_duration_seconds")
    if target_duration is not None and (
        not isinstance(target_duration, int) or isinstance(target_duration, bool) or not 30 <= target_duration <= 60
    ):
        raise MediaProfileError("Format target_duration_seconds must be an integer from 30 through 60")
    screen_text = output_format.get("screen_text", {})
    if not isinstance(screen_text, dict):
        raise MediaProfileError("Format screen_text must be an object")
    for key, default in (("max_characters", 56), ("max_words", 9), ("max_lines", 4)):
        limit = screen_text.get(key, default)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise MediaProfileError(f"Format screen_text.{key} must be a positive integer")
    if "instruction" in screen_text and (not isinstance(screen_text["instruction"], str) or not screen_text["instruction"].strip()):
        raise MediaProfileError("Format screen_text.instruction must be nonempty text")
    export = output_format.get("export", {"container": "mp4", "video_codec": "h264", "pixel_format": "yuv420p"})
    if not isinstance(export, dict) or export != {"container": "mp4", "video_codec": "h264", "pixel_format": "yuv420p"}:
        raise MediaProfileError("The current Media Line exports H.264 MP4 with yuv420p pixel format")

    palette = _brand_palette(brand)
    fonts, type_scale = _brand_typography(brand)
    for role, font in fonts.items():
        relative_font = font.get("file")
        if not isinstance(relative_font, str):
            continue
        source = (brand_path.parent / relative_font).resolve()
        try:
            source.relative_to(brand_path.parent.resolve())
        except ValueError as error:
            raise MediaProfileError(f"Brand font for {role} escapes its profile directory") from error
        if not source.is_file():
            raise MediaProfileError(f"Brand font for {role} is missing: {relative_font}")
        license = font.get("license")
        license_sidecar = source.with_suffix(source.suffix + ".license")
        if not license and not license_sidecar.is_file():
            raise MediaProfileError(f"Brand font license is missing for {role}")
        if not license and not license_sidecar.read_text(encoding="utf-8").strip():
            raise MediaProfileError(f"Brand font license record is empty for {role}")
        fonts_dir = output_dir / "fonts"
        fonts_dir.mkdir(parents=True, exist_ok=True)
        digest = _sha(source)
        copied = fonts_dir / f"{digest[:12]}{source.suffix.lower()}"
        shutil.copy2(source, copied)
        font["file"] = f"fonts/{copied.name}"
        if license_sidecar.is_file():
            copied_license = copied.with_suffix(copied.suffix + ".license")
            shutil.copy2(license_sidecar, copied_license)
            if not license:
                font["license"] = license_sidecar.read_text(encoding="utf-8").strip()
    brand_voice = brand.get("voice", {"tone": brand.get("tone", "clear and conversational"), "pace_wpm": 145})
    if isinstance(brand_voice, str):
        brand_voice = {"tone": brand_voice}
    if not isinstance(brand_voice, dict) or not isinstance(brand_voice.get("tone", "clear and conversational"), str):
        raise MediaProfileError("Brand Profile voice must define a tone")
    imagery = brand.get("imagery", {"style": "editorial", "constraints": []})
    if not isinstance(imagery, dict):
        raise MediaProfileError("Brand Profile imagery must be an object")

    quality_policy = quality.get("policy")
    if not isinstance(quality_policy, dict):
        raise MediaProfileError("Quality Profile needs a policy object")
    required = {"minimum_approved_image_scenes", "maximum_typography_scenes", "minimum_distinct_layouts", "maximum_layout_repetitions"}
    if not required.issubset(quality_policy) or any(not isinstance(quality_policy[key], int) or quality_policy[key] < 0 for key in required):
        raise MediaProfileError("Quality policy has invalid measurable thresholds")

    composition_imagery = composition.get("imagery", {})
    if not isinstance(composition_imagery, dict):
        raise MediaProfileError("Composition imagery rules must be an object")
    combined_imagery = {**composition_imagery, **imagery}
    for key in ("prompt_rules", "constraints"):
        merged = []
        for source in (composition_imagery.get(key, []), imagery.get(key, [])):
            if isinstance(source, list):
                merged.extend(value for value in source if isinstance(value, str))
        if merged:
            combined_imagery[key] = list(dict.fromkeys(merged))
    call_to_action = brand.get("call_to_action") if isinstance(brand.get("call_to_action"), dict) else {}
    if call_to_action and (not isinstance(call_to_action.get("label"), str) or not call_to_action["label"].strip() or len(call_to_action["label"]) > 48):
        raise MediaProfileError("Brand Profile call_to_action needs a `label` of at most 48 characters (and may have a `detail` of at most 72)")
    resolved = {
        "schema": "atom.resolved-media-profile/v1",
        "brand": {"id": brand_id, "version": brand_version, "sha256": _sha(brand_path)},
        "composition": {"id": composition_id, "version": composition["version"], "sha256": _sha(composition_source)},
        "format": {
            "id": format_id, "version": output_format["version"], "sha256": _sha(format_source),
            **({"channel": channel} if isinstance(channel, dict) else {}),
            **({"target_duration_seconds": target_duration} if target_duration is not None else {}),
        },
        "quality": {"id": quality_id, "version": quality["version"], "sha256": _sha(quality_source)},
        "palette": palette,
        "fonts": fonts,
        "type_scale": type_scale,
        "voice": brand_voice,
        "imagery": combined_imagery,
        "composition_rules": composition,
        "format_rules": output_format,
        "quality_policy": quality_policy,
        "screen_text": output_format.get("screen_text", {"max_characters": 56, "max_words": 9, "max_lines": 4}),
    }
    profile_id = f"{brand_id}-{composition_id}-{format_id}-{quality_id}"
    effective_style = {
        "schema": "atom.media-style/v1",
        "style_id": profile_id,
        "version": 1,
        "canvas": canvas,
        "safe_area": safe,
        "palette": palette,
        "fonts": fonts,
        "type_scale": type_scale,
        "imagery": resolved["imagery"],
        "graphics": composition.get("graphics", {"style": "editorial", "panel_radius": 20, "line_weight": 5, "chart_labels": "direct"}),
        "editorial_system": composition.get("editorial_system", {}),
        "layout": composition.get("layout", {}),
        "call_to_action": {key: str(call_to_action[key]) for key in ("label", "detail") if call_to_action.get(key)},
        "motion": composition.get("motion", {"image_modes": ["slow-push", "slow-pull"], "default_image_motion": "slow-push", "max_scale_change": 0.08}),
        "transitions": composition.get("transitions", {"allowed": ["cut", "dissolve", "wipe"], "default": "dissolve", "wipe_seconds": 0.4}),
        "captions": {"font": "sans", "size": type_scale["caption"], "max_lines": 2, "position": "lower-safe-area"},
        "screen_text": resolved["screen_text"],
        "narration": {**brand_voice},
        "quality_policy": quality_policy,
        "composition_profile": resolved["composition"],
        "format_profile": resolved["format"],
        "brand_profile": resolved["brand"],
        "quality_profile": resolved["quality"],
    }
    canonical = json.dumps({"resolved": resolved, "style": effective_style}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    resolved["sha256"] = hashlib.sha256(canonical).hexdigest()
    effective_style["sha256"] = resolved["sha256"]
    effective_style["profile_path"] = "render-style.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "resolved-media-profile.json").write_text(json.dumps(resolved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "render-style.json").write_text(json.dumps(effective_style, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        from atom_media.style import load_style_profile
        load_style_profile(output_dir / "render-style.json")
    except (ValueError, OSError) as error:
        raise MediaProfileError(f"Resolved brand and format values fail style validation: {error}") from error
    return resolved, effective_style
