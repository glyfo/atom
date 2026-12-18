#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Quality policy checks for premium Atom scene projects."""
from __future__ import annotations

import hashlib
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
    return {
        "id": identifier,
        "passed": passed,
        "criterion": identifier,
        "method": "deterministic",
        "result": "passed" if passed else "failed",
        "evidence": details,
        **details,
    }


def _image_fingerprint(project_dir: Path, image: Any) -> str:
    """The SHA-256 of the image file. The path is not the image: two files with two names can be one picture.

    A timeline scene may carry the picture itself as a data URI of megabytes: that string is the content, and it is never turned into a path (resolving
    a path of thousands of components took more than 45 minutes in a real production)."""
    text = str(image or "")
    if text.startswith("data:") or len(text) > 4096:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    path = (project_dir / text).resolve()
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return hashlib.sha256(str(image or "").encode("utf-8")).hexdigest()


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


def premium_quality_report(project_dir: Path, *, scope: str | None = None) -> dict[str, Any]:
    """Return deterministic premium visual-policy checks for a scene bundle."""
    project_dir = project_dir.expanduser().resolve()
    project = _read_json(project_dir / "scene.json")
    style = project.get("style_profile", {})
    quality_profile = style.get("quality_profile") if isinstance(style, dict) else None
    quality_id = quality_profile.get("id") if isinstance(quality_profile, dict) else None
    legacy_premium = isinstance(style, dict) and style.get("style_id") == PREMIUM_STYLE_ID
    if not isinstance(style, dict) or (quality_id is None and not legacy_premium):
        return {
            "schema": "atom.premium-quality/v1",
            "subject": "media-project",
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
    bookend_assets = storyboard.get("bookend_assets", {})
    if isinstance(bookend_assets, dict):
        required_asset_ids.update(
            str(scene_id) for scene_id, scene in bookend_assets.items()
            if scene_id in {"hook", "cta"} and isinstance(scene, dict) and scene.get("asset_required") is True
        )
    approved_assets = {
        str(item.get("scene_id"))
        for item in asset_plan.get("approved_assets", [])
        if isinstance(item, dict) and item.get("scene_id")
    }
    project_images = {str(scene.get("id")) for scene in scenes if scene.get("image")}
    plan_approved = asset_plan.get("review_status") == "approved_by_operator"
    required_missing = sorted(required_asset_ids - project_images)
    approved_required = required_asset_ids <= approved_assets if required_asset_ids else True
    # Count images that are present in the project and explicitly approved in
    # the asset plan, even when the storyboard does not require each image.
    image_count = sum(
        1 for scene in scenes
        if scene.get("image") and (
            str(scene.get("id")) in approved_assets
            or str(scene.get("image_source_scene_id", "")) in approved_assets
        )
    )
    minimum_images = int(policy["minimum_approved_image_assets"])
    checks = [
        _check(
            "approved_image_assets",
            plan_approved and approved_required and image_count >= minimum_images and not required_missing,
            required=sorted(required_asset_ids), approved=sorted(approved_assets), image_scene_count=image_count,
            minimum=minimum_images, missing_images=required_missing, review_status=asset_plan.get("review_status"),
        ),
    ]
    if isinstance(bookend_assets, dict) and all(key in bookend_assets for key in ("hook", "cta")):
        timeline_by_id = {str(scene.get("id")): scene for scene in scenes}
        bookend_findings = []
        content_fingerprints = {
            _image_fingerprint(project_dir, scene.get("image"))
            for scene in scenes if scene.get("kind") == "content" and scene.get("image")
        }
        bookend_fingerprints = []
        for scene_id in ("hook", "cta"):
            scene = timeline_by_id.get(scene_id, {})
            image = scene.get("image")
            fingerprint = _image_fingerprint(project_dir, image)
            if not image or scene.get("image_source_scene_id") != scene_id or fingerprint in content_fingerprints:
                bookend_findings.append({"scene_id": scene_id, "image_present": bool(image), "image_source_scene_id": scene.get("image_source_scene_id"), "reuses_story_image": fingerprint in content_fingerprints if image else None})
            if image:
                bookend_fingerprints.append(fingerprint)
        if len(bookend_fingerprints) != len(set(bookend_fingerprints)):
            bookend_findings.append({"scene_id": "hook/cta", "issue": "bookends reuse the same image"})
        checks.append(_check("independent_bookend_images", not bookend_findings, findings=bookend_findings))

    shown: dict[str, list[str]] = {}
    for scene in scenes:
        if scene.get("image"):
            shown.setdefault(_image_fingerprint(project_dir, scene["image"]), []).append(str(scene.get("id")))
    repeated = [{"scenes": ids} for ids in shown.values() if len(ids) > 1]
    checks.append(_check("unique_scene_images", not repeated, findings=repeated))

    content_storyboard = list(storyboard_scenes.values())
    screen_text_policy = style.get("screen_text", {}) if isinstance(style, dict) else {}
    max_screen_chars = int(screen_text_policy.get("max_characters", 56)) if isinstance(screen_text_policy, dict) else 56
    max_screen_words = int(screen_text_policy.get("max_words", 9)) if isinstance(screen_text_policy, dict) else 9
    overlong_screen_copy = [
        {"scene_id": str(scene.get("id")), "characters": len(str(scene.get("on_screen_text", ""))),
         "words": len(str(scene.get("on_screen_text", "")).split()), "max_characters": max_screen_chars,
         "max_words": max_screen_words}
        for scene in content_storyboard
        if len(str(scene.get("on_screen_text", ""))) > max_screen_chars
        or len(str(scene.get("on_screen_text", "")).split()) > max_screen_words
    ]
    checks.append(_check("screen_copy_fit", not overlong_screen_copy, findings=overlong_screen_copy,
                         max_characters=max_screen_chars, max_words=max_screen_words,
                         max_lines=screen_text_policy.get("max_lines", 4) if isinstance(screen_text_policy, dict) else 4))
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
        if expected and layouts.get(scene_id) != expected
    }
    checks.append(_check("required_layouts", not wrong_required, findings=wrong_required))

    semantic_mismatches = []
    for scene in scenes:
        scene_id = str(scene.get("id"))
        story_scene = storyboard_scenes.get(scene_id, {})
        visual_mode = scene.get("visual_mode", story_scene.get("visual_mode"))
        layout = layouts.get(scene_id)
        metric = scene.get("metric", story_scene.get("metric"))
        diagram_steps = scene.get("diagram_steps", story_scene.get("diagram_steps"))
        if visual_mode == "data_graphic" and (layout != "metric-highlight" or not isinstance(metric, dict)):
            semantic_mismatches.append({"scene_id": scene_id, "visual_mode": visual_mode, "layout": layout, "reason": "data graphics need a source-backed metric-highlight layout"})
        elif visual_mode == "diagram" and (layout != "process-flow" or not isinstance(diagram_steps, list) or not 2 <= len(diagram_steps) <= 5):
            semantic_mismatches.append({"scene_id": scene_id, "visual_mode": visual_mode, "layout": layout, "reason": "diagrams need two to five explicit steps in a process-flow layout"})
        elif layout == "process-flow" and (not isinstance(diagram_steps, list) or not 2 <= len(diagram_steps) <= 5):
            semantic_mismatches.append({"scene_id": scene_id, "visual_mode": visual_mode, "layout": layout, "reason": "process-flow needs two to five explicit steps"})
        elif layout == "metric-highlight" and (not isinstance(metric, dict) or not metric.get("value") or not metric.get("label")):
            semantic_mismatches.append({"scene_id": scene_id, "visual_mode": visual_mode, "layout": layout, "reason": "metric-highlight needs a value and label"})
    checks.append(_check("scene_layout_semantics", not semantic_mismatches, findings=semantic_mismatches))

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
    motion_check = _check(
        "motion_and_transition_variety",
        not image_motion_missing and not image_treatment_missing and len(transitions) >= max(0, len(scenes) - 1) and not repeated_transitions,
        images_missing_motion=image_motion_missing, images_missing_treatment=image_treatment_missing,
        transitions=transitions, repeated_transitions=repeated_transitions,
    )
    if scope == "scene-preview":
        motion_check.update({"passed": True, "result": "deferred", "deferred": True,
                             "reason": "Motion design and timeline transitions are produced by later Stages."})
    checks.append(motion_check)

    quote_scene_ids = [str(scene.get("id")) for scene in scenes if "quote-card" in _scene_effects(scene)]
    invalid_quote_layouts = [scene_id for scene_id in quote_scene_ids if layouts.get(scene_id) != "evidence-card"]
    checks.append(_check(
        "quote_card_limit",
        len(quote_scene_ids) <= int(policy["maximum_quote_cards"]) and not invalid_quote_layouts,
        scenes=quote_scene_ids, maximum=int(policy["maximum_quote_cards"]), invalid_layouts=invalid_quote_layouts,
    ))
    return {
        "schema": "atom.premium-quality/v1",
        "subject": "media-project",
        "applicable": True,
        "quality_profile": quality_id or PREMIUM_STYLE_ID,
        "style": style.get("style_id"),
        "checks": checks,
        "result": "passed" if all(check["passed"] for check in checks) else "failed",
    }


def require_premium_quality(project_dir: Path, *, scope: str | None = None) -> None:
    """Raise when a premium project fails its deterministic visual policy."""
    report = premium_quality_report(project_dir, scope=scope)
    if report["applicable"] and report["result"] != "passed":
        failed = [check["id"] for check in report["checks"] if not check["passed"]]
        raise PremiumQualityError("Premium quality failed: " + ", ".join(failed))
