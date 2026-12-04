#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Quality policy checks for premium Atom scene projects."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


PREMIUM_STYLE_ID = "cinematic-premium-v2"
DEFAULT_POLICY = {
    "minimum_approved_image_assets": 3,
    "maximum_typography_scenes": 2,
    "minimum_layouts": 4,
    "maximum_layout_repeats": 2,
    "maximum_quote_cards": 1,
    "required_layouts": {"hook": "hero-image", "cta": "closing-frame"},
}


class PremiumQualityError(ValueError):
    pass


def _read_json(path: Path, *, required: bool = True) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        if not required:
            return {}
        raise PremiumQualityError(f"Cannot read project JSON: {path}") from error
    if not isinstance(value, dict):
        raise PremiumQualityError(f"Project JSON must be an object: {path}")
    return value


def _check(identifier: str, passed: bool, **details: Any) -> dict[str, Any]:
    return {"id": identifier, "passed": passed, **details}


def _scene_effects(scene: dict[str, Any]) -> set[str]:
    return {
        effect.get("type")
        for effect in scene.get("effects", [])
        if isinstance(effect, dict) and isinstance(effect.get("type"), str)
    }


def _profile_policy(project_dir: Path, style: dict[str, Any]) -> dict[str, Any]:
    embedded = style.get("quality_policy")
    if isinstance(embedded, dict):
        return embedded
    profile_path = style.get("profile_path")
    if not isinstance(profile_path, str):
        return {}
    candidate = (project_dir / profile_path).resolve()
    try:
        candidate.relative_to(project_dir)
    except ValueError:
        return {}
    return _read_json(candidate, required=False).get("quality_policy", {})


def premium_quality_report(project_dir: Path) -> dict[str, Any]:
    """Return deterministic premium visual-policy checks for a scene bundle."""
    project_dir = project_dir.expanduser().resolve()
    project = _read_json(project_dir / "scene.json")
    style = project.get("style_profile", {})
    if not isinstance(style, dict) or style.get("style_id") != PREMIUM_STYLE_ID:
        return {
            "schema": "atom.premium-quality/v1",
            "applicable": False,
            "result": "not_applicable",
            "checks": [],
        }
    storyboard = _read_json(project_dir / "storyboard.json")
    asset_plan = _read_json(project_dir / "asset-plan.json", required=False)
    scenes = [scene for scene in project.get("scenes", []) if isinstance(scene, dict)]
    storyboard_scenes = {
        str(scene.get("id")): scene
        for scene in storyboard.get("scenes", [])
        if isinstance(scene, dict) and scene.get("id")
    }
    profile_policy = _profile_policy(project_dir, style)
    if not isinstance(profile_policy, dict):
        profile_policy = {}
    policy = {
        **DEFAULT_POLICY,
        "minimum_approved_image_assets": profile_policy.get("minimum_approved_image_scenes", DEFAULT_POLICY["minimum_approved_image_assets"]),
        "minimum_layouts": profile_policy.get("minimum_distinct_layouts", DEFAULT_POLICY["minimum_layouts"]),
        "maximum_layout_repeats": profile_policy.get("maximum_layout_repetitions", DEFAULT_POLICY["maximum_layout_repeats"]),
        "maximum_typography_scenes": profile_policy.get("maximum_typography_scenes", DEFAULT_POLICY["maximum_typography_scenes"]),
        "maximum_quote_cards": profile_policy.get("maximum_quote_cards", DEFAULT_POLICY["maximum_quote_cards"]),
        "required_layouts": {
            "hook": profile_policy.get("required_hook_layout", DEFAULT_POLICY["required_layouts"]["hook"]),
            "cta": profile_policy.get("required_closing_layout", DEFAULT_POLICY["required_layouts"]["cta"]),
        },
    }

    required_asset_ids = {
        scene_id for scene_id, scene in storyboard_scenes.items()
        if scene.get("asset_required") is True
    }
    project_images = {str(scene.get("id")) for scene in scenes if scene.get("image")}
    approved_assets = {
        str(item.get("scene_id"))
        for item in asset_plan.get("approved_assets", [])
        if isinstance(item, dict) and item.get("scene_id")
    }
    plan_approved = asset_plan.get("review_status") == "approved_by_operator"
    required_missing = sorted(required_asset_ids - project_images)
    approved_required = required_asset_ids <= approved_assets if required_asset_ids else True
    image_count = len(project_images.intersection(required_asset_ids))
    minimum_images = int(policy["minimum_approved_image_assets"])
    checks = [
        _check(
            "approved_image_assets",
            plan_approved and approved_required and image_count >= minimum_images and not required_missing,
            required=sorted(required_asset_ids), approved=sorted(approved_assets), image_scene_count=image_count,
            minimum=minimum_images, missing_images=required_missing, review_status=asset_plan.get("review_status"),
        ),
    ]

    content_storyboard = list(storyboard_scenes.values())
    typography_ids = sorted(str(scene.get("id")) for scene in content_storyboard if scene.get("visual_mode") == "typography")
    checks.append(_check(
        "typography_limit",
        len(typography_ids) <= int(policy["maximum_typography_scenes"]),
        scenes=typography_ids, maximum=int(policy["maximum_typography_scenes"]),
    ))

    layouts: dict[str, str] = {}
    for scene in scenes:
        scene_id = str(scene.get("id"))
        layout = scene.get("layout")
        if not isinstance(layout, str):
            layout = storyboard_scenes.get(scene_id, {}).get("layout")
        if isinstance(layout, str) and layout:
            layouts[scene_id] = layout
    counts = {layout: list(layouts.values()).count(layout) for layout in sorted(set(layouts.values()))}
    checks.append(_check(
        "layout_variety",
        len(counts) >= int(policy["minimum_layouts"]) and all(value <= int(policy["maximum_layout_repeats"]) for value in counts.values()),
        layouts=layouts, distinct=len(counts), minimum=int(policy["minimum_layouts"]), repeats=counts,
        maximum_repeats=int(policy["maximum_layout_repeats"]),
    ))

    required_layouts = policy["required_layouts"]
    wrong_required = {
        scene_id: {"expected": expected, "actual": layouts.get(scene_id)}
        for scene_id, expected in required_layouts.items()
        if layouts.get(scene_id) != expected
    }
    checks.append(_check("required_layouts", not wrong_required, findings=wrong_required))

    image_motion_missing = []
    image_treatment_missing = []
    transitions = []
    for scene in scenes:
        scene_id = str(scene.get("id"))
        effects = _scene_effects(scene)
        if scene_id in project_images:
            if not effects.intersection({"image-motion", "image-parallax"}):
                image_motion_missing.append(scene_id)
            if "image-treatment" not in effects:
                image_treatment_missing.append(scene_id)
        transition = next((effect.get("mode", "cut") for effect in scene.get("effects", []) if isinstance(effect, dict) and effect.get("type") == "scene-transition"), None)
        if transition is not None:
            transitions.append(str(transition))
    repeated_transitions = [transitions[index] for index in range(1, len(transitions)) if transitions[index] == transitions[index - 1]]
    checks.append(_check(
        "motion_and_transition_variety",
        not image_motion_missing and not image_treatment_missing and len(transitions) >= max(0, len(scenes) - 1) and not repeated_transitions,
        images_missing_motion=image_motion_missing, images_missing_treatment=image_treatment_missing,
        transitions=transitions, repeated_transitions=repeated_transitions,
    ))

    quote_scene_ids = [str(scene.get("id")) for scene in scenes if "quote-card" in _scene_effects(scene)]
    invalid_quote_layouts = [scene_id for scene_id in quote_scene_ids if layouts.get(scene_id) != "evidence-card"]
    checks.append(_check(
        "quote_card_limit",
        len(quote_scene_ids) <= int(policy["maximum_quote_cards"]) and not invalid_quote_layouts,
        scenes=quote_scene_ids, maximum=int(policy["maximum_quote_cards"]), invalid_layouts=invalid_quote_layouts,
    ))
    return {
        "schema": "atom.premium-quality/v1",
        "applicable": True,
        "style": PREMIUM_STYLE_ID,
        "checks": checks,
        "result": "passed" if all(check["passed"] for check in checks) else "failed",
    }


def require_premium_quality(project_dir: Path) -> None:
    """Raise when a premium project fails its deterministic visual policy."""
    report = premium_quality_report(project_dir)
    if report["applicable"] and report["result"] != "passed":
        failed = [check["id"] for check in report["checks"] if not check["passed"]]
        raise PremiumQualityError("Premium quality failed: " + ", ".join(failed))
