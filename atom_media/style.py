#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Versioned creative profiles shared by Atom's local media Skills."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "atom.media-style/v1"
PROFILE_DIR = Path(__file__).resolve().parents[1] / "style_profiles"
REQUIRED = ("style_id", "version", "canvas", "safe_area", "palette", "fonts", "type_scale", "imagery", "graphics", "motion", "transitions", "captions", "narration")


class StyleError(ValueError):
    pass


def _ratio(a: str, b: str) -> float:
    def channel(value: int) -> float:
        value /= 255
        return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
    def luminance(color: str) -> float:
        values = [int(color[index:index + 2], 16) for index in (1, 3, 5)]
        return sum(weight * channel(value) for weight, value in zip((.2126, .7152, .0722), values))
    bright, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (bright + .05) / (dark + .05)


def load_style_profile(profile: str | Path) -> dict[str, Any]:
    path = Path(profile)
    if not path.is_file():
        path = PROFILE_DIR / (f"{profile}.json" if not str(profile).endswith(".json") else str(profile))
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise StyleError(f"Cannot read style profile: {profile}") from error
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise StyleError(f"Style profile must use schema {SCHEMA}")
    missing = [key for key in REQUIRED if key not in value]
    if missing:
        raise StyleError("Style profile is missing: " + ", ".join(missing))
    canvas = value["canvas"]
    if (not isinstance(canvas, dict) or canvas.get("width") != 1080 or canvas.get("height") != 1920 or canvas.get("fps") != 30):
        raise StyleError("Current Media renderer requires 1080 × 1920 at 30 fps")
    safe = value["safe_area"]
    if not isinstance(safe, dict) or any(not isinstance(safe.get(k), int) or safe[k] < 0 for k in ("left", "right", "top", "bottom")):
        raise StyleError("safe_area must contain nonnegative left, right, top, and bottom pixels")
    if safe["left"] + safe["right"] >= 1080 or safe["top"] + safe["bottom"] >= 1920:
        raise StyleError("safe_area leaves no content area")
    palette = value["palette"]
    if not isinstance(palette, dict) or not palette:
        raise StyleError("palette must be a nonempty color map")
    for name, color in palette.items():
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise StyleError(f"palette.{name} must be a #RRGGBB color")
    scale = value["type_scale"]
    if not isinstance(scale, dict) or not scale:
        raise StyleError("type_scale must be a nonempty map")
    if any(not isinstance(size, int) or size < 32 for size in scale.values()):
        raise StyleError("Every type_scale size must be at least 32 px")
    fonts = value["fonts"]
    if not isinstance(fonts, dict) or not fonts:
        raise StyleError("fonts must be a nonempty map")
    font_hashes = {}
    for name, font in fonts.items():
        if not isinstance(font, dict) or not isinstance(font.get("family"), str) or not font["family"].strip():
            raise StyleError(f"fonts.{name} needs a family name")
        weights = font.get("weights")
        if not isinstance(weights, list) or not weights or any(not isinstance(weight, int) or isinstance(weight, bool) or weight < 100 or weight > 900 or weight % 100 for weight in weights):
            raise StyleError(f"fonts.{name}.weights must list supported CSS weights from 100 to 900")
        if font.get("file"):
            font_path = (path.parent / font["file"]).resolve()
            try:
                font_path.relative_to(path.parent.resolve())
            except ValueError as error:
                raise StyleError(f"fonts.{name} file escapes the style profile directory") from error
            if not font_path.is_file():
                raise StyleError(f"Missing bundled font: {font_path}")
            font_hashes[name] = hashlib.sha256(font_path.read_bytes()).hexdigest()
    backgrounds = [key for key in ("background", "paper") if key in palette]
    foreground = "foreground" if "foreground" in palette else "ink"
    if not backgrounds or foreground not in palette:
        raise StyleError("palette needs a background or paper color and a foreground or ink color")
    background = backgrounds[0]
    normal_contrast = _ratio(palette[foreground], palette[background])
    panel = palette.get("panel", palette[background])
    panel_contrast = _ratio(palette[foreground], panel)
    display_pairs = []
    for key in ("accent", "secondary"):
        if key in palette:
            ratio = _ratio(palette[key], palette[background])
            display_pairs.append({"foreground": key, "background": background, "ratio": round(ratio, 2)})
            if ratio < 3.0:
                raise StyleError(f"Insufficient display contrast: palette.{key} on palette.{background} is {ratio:.2f}:1")
    if normal_contrast < 4.5:
        raise StyleError(f"Insufficient text contrast: palette.{foreground} on palette.{background} is {normal_contrast:.2f}:1")
    if panel_contrast < 4.5:
        raise StyleError(f"Insufficient text contrast: palette.{foreground} on palette.panel is {panel_contrast:.2f}:1")
    motion = value["motion"]
    supported_motion = {"static", "slow-push", "slow-pull", "horizontal-drift"}
    if not isinstance(motion, dict) or not isinstance(motion.get("image_modes"), list) or not motion["image_modes"] or any(item not in supported_motion for item in motion["image_modes"]):
        raise StyleError("motion.image_modes contains an unsupported preset")
    if motion.get("default_image_motion") not in supported_motion:
        raise StyleError("motion.default_image_motion is an unsupported preset")
    if motion.get("default_image_motion") not in motion["image_modes"]:
        raise StyleError("motion.default_image_motion must be listed in motion.image_modes")
    maximum_motion = motion.get("max_scale_change")
    if not isinstance(maximum_motion, (int, float)) or isinstance(maximum_motion, bool) or not 0 <= maximum_motion <= 0.08:
        raise StyleError("motion.max_scale_change must be from 0 through 0.08")
    transitions = value["transitions"]
    supported_transitions = {"cut", "dissolve", "wipe", "push"}
    if not isinstance(transitions, dict) or not isinstance(transitions.get("allowed"), list) or not transitions["allowed"] or any(item not in supported_transitions for item in transitions["allowed"]):
        raise StyleError("transitions.allowed contains an unsupported preset")
    if transitions.get("default") not in transitions["allowed"]:
        raise StyleError("transitions.default must be listed in transitions.allowed")
    for section in ("imagery", "graphics", "captions", "narration"):
        if not isinstance(value[section], dict):
            raise StyleError(f"{section} must be an object")
    editorial_system = value.get("editorial_system", {})
    if editorial_system:
        if not isinstance(editorial_system, dict):
            raise StyleError("editorial_system must be an object")
        typography = editorial_system.get("typography", {})
        if not isinstance(typography, dict) or not isinstance(typography.get("max_headline_lines"), int) or typography["max_headline_lines"] not in range(1, 6):
            raise StyleError("editorial_system.typography.max_headline_lines must be from 1 to 5")
        role_tokens = typography.get("roles", {})
        required_roles = {"headline", "supporting_line", "body", "metric", "source_label", "caption", "closing_action"}
        if role_tokens:
            if not isinstance(role_tokens, dict) or not required_roles.issubset(role_tokens):
                raise StyleError("editorial_system.typography.roles must define headline, supporting_line, body, metric, source_label, caption, and closing_action")
            for role_name in required_roles:
                role = role_tokens[role_name]
                if not isinstance(role, dict):
                    raise StyleError(f"editorial_system.typography.roles.{role_name} must be an object")
                if role.get("font") not in {"display", "body", "mono"}:
                    raise StyleError(f"editorial_system.typography.roles.{role_name}.font must be display, body, or mono")
                scale_name = role.get("scale")
                if scale_name not in scale or not isinstance(role.get("weight"), int):
                    raise StyleError(f"editorial_system.typography.roles.{role_name} needs a known scale and integer weight")
                minimum, maximum = role.get("min_size"), role.get("max_size")
                if not isinstance(minimum, int) or not isinstance(maximum, int) or minimum < 24 or maximum < minimum or maximum > 240:
                    raise StyleError(f"editorial_system.typography.roles.{role_name} has an invalid size range")
                line_height = role.get("line_height")
                if not isinstance(line_height, (int, float)) or isinstance(line_height, bool) or not 0.8 <= line_height <= 1.6:
                    raise StyleError(f"editorial_system.typography.roles.{role_name}.line_height must be from 0.8 through 1.6")
                width, lines = role.get("max_width_percent"), role.get("max_lines")
                if not isinstance(width, int) or not 50 <= width <= 100 or not isinstance(lines, int) or not 1 <= lines <= 8:
                    raise StyleError(f"editorial_system.typography.roles.{role_name} needs a width from 50 to 100 and 1 to 8 lines")
                contrast = role.get("minimum_contrast")
                if not isinstance(contrast, (int, float)) or isinstance(contrast, bool) or not 1 <= contrast <= 21:
                    raise StyleError(f"editorial_system.typography.roles.{role_name}.minimum_contrast must be from 1 through 21")
        layout = editorial_system.get("layout", {})
        if not isinstance(layout, dict) or not isinstance(layout.get("headline_max_width_percent"), int) or not 50 <= layout["headline_max_width_percent"] <= 100:
            raise StyleError("editorial_system.layout.headline_max_width_percent must be from 50 to 100")
        roles = editorial_system.get("narrative_roles", [])
        if not isinstance(roles, list) or not {"opening", "evidence", "conclusion"}.issubset({str(role).lower() for role in roles}):
            raise StyleError("editorial_system.narrative_roles must include opening, evidence, and conclusion")
    canonical = json.dumps({"profile": value, "fonts": font_hashes}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {**value, "profile_path": str(path.resolve()), "font_hashes": font_hashes, "sha256": hashlib.sha256(canonical).hexdigest(), "contrast_ratio": round(normal_contrast, 2), "contrast": {"normal_text": round(normal_contrast, 2), "panel_text": round(panel_contrast, 2), "display": display_pairs}}


def available_profiles() -> list[str]:
    return sorted(path.stem for path in PROFILE_DIR.glob("*.json"))
