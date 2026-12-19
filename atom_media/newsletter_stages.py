#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Deterministic scene-plan and component artifacts for the media Factory."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from atom_media.blocks import GPU_GRAPHICS, resolve_scene_blocks



def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fit_cta_headline(headline: str, max_characters: int, max_words: int, max_lines: int) -> str:
    """Shorten an overlong CTA at a clause boundary before dropping words."""
    def fits(value: str) -> bool:
        return (
            len(value) <= max_characters
            and len(value.split()) <= max_words
            and len([line for line in value.splitlines() if line.strip()]) <= max_lines
        )

    if fits(headline):
        return headline
    candidates = re.split(r"\s+(?:without|while|but|although|whereas|and)\s+|[;:!?]\s+", headline, maxsplit=1, flags=re.IGNORECASE)
    for candidate in candidates:
        candidate = candidate.strip(" .,:;!?—–-")
        if candidate and fits(candidate):
            return candidate
    words = headline.split()
    while words:
        words.pop()
        candidate = " ".join(words).rstrip(" .,:;!?—–-")
        if candidate and fits(candidate):
            return candidate
    raise ValueError("CTA headline cannot fit the selected format's text limits")


def build_scene_plan(project: Path, *, target_duration_seconds: int) -> dict[str, Any]:
    project = project.expanduser().resolve()
    storyboard = _read(project / "storyboard.json")
    timeline = _read(project / "scene.json")
    brief = _read(project / "content-brief.json")
    blueprint = _read(project / "video-blueprint.json")
    treatment = _read(project / "directorial-treatment.json")
    style = _read(project / "render-style.json")
    storyboard.setdefault("visual_style", str(style.get("style_id") or "editorial"))
    claims = brief.get("claims", [])
    if not isinstance(claims, list):
        raise ValueError("Content brief claims must be a list")
    source = (project / "source.md").read_text(encoding="utf-8")
    source_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if brief.get("source_sha256") and brief["source_sha256"] != source_sha:
        raise ValueError("Content brief was extracted from a different newsletter source")
    for required in ("style_id", "palette", "fonts", "type_scale", "safe_area", "screen_text", "quality_policy"):
        if required not in style:
            raise ValueError(f"Resolved style is missing required design tokens: {required}")
    if not isinstance(style.get("palette"), dict) or not isinstance(style.get("type_scale"), dict):
        raise ValueError("Resolved style needs palette and typography scale objects")
    if not isinstance(style.get("quality_policy"), dict):
        raise ValueError("Resolved style needs a measurable quality policy")
    editorial = style.get("editorial_system")
    if not isinstance(editorial, dict):
        raise ValueError("Resolved composition profile has no editorial system")
    required_roles = {"opening", "evidence", "conclusion"}
    configured_roles = editorial.get("narrative_roles", [])
    if not isinstance(configured_roles, list) or not required_roles.issubset({str(role).lower() for role in configured_roles}):
        raise ValueError("Editorial profile must define opening, evidence, and conclusion narrative roles")
    source_refs: list[str] = []
    for claim in claims:
        if isinstance(claim, dict) and isinstance(claim.get("id"), str):
            source_refs.append(claim["id"])
    story_by_id = {
        str(scene.get("id")): scene for scene in storyboard.get("scenes", [])
        if isinstance(scene, dict) and scene.get("id")
    }
    bookend_by_id = storyboard.get("bookend_assets", {})
    if not isinstance(bookend_by_id, dict):
        raise ValueError("Storyboard bookend_assets must be an object")
    timeline_scenes = timeline.get("scenes")
    if not isinstance(timeline_scenes, list) or len(timeline_scenes) < 3:
        raise ValueError("Composed project has no scenes")
    progression = treatment.get("narrative_progression")
    if not isinstance(progression, list) or len(progression) < 3:
        raise ValueError("Directorial treatment must define narrative_progression before scene planning")
    progression_by_id = {
        str(item.get("beat_id")): item for item in progression
        if isinstance(item, dict) and item.get("beat_id")
    }
    timeline_ids = [str(item.get("id", "")) for item in timeline_scenes if isinstance(item, dict)]
    if len(timeline_ids) != len(timeline_scenes) or len(timeline_ids) != len(set(timeline_ids)):
        raise ValueError("Every planned scene needs a unique ID before asset generation")
    if len(progression_by_id) != len(progression) or set(progression_by_id) != set(timeline_ids):
        missing = sorted(set(timeline_ids) - set(progression_by_id))
        extra = sorted(set(progression_by_id) - set(timeline_ids))
        raise ValueError(f"Director progression must cover the timeline exactly (missing={missing}, extra={extra})")
    if str(progression_by_id[timeline_ids[0]].get("role", "")).lower() not in {"opening", "hook"}:
        raise ValueError("The first scene must be the director's opening hook")
    if str(progression_by_id[timeline_ids[-1]].get("role", "")).lower() not in {"conclusion", "close", "closing"}:
        raise ValueError("The final scene must be the director's conclusion")
    for key in ("thesis", "opening_promise", "conclusion"):
        if not isinstance(treatment.get(key), str) or not treatment[key].strip():
            raise ValueError(f"Directorial treatment needs a nonempty {key}")
    narrative = _read(project / "narrative.json") if (project / "narrative.json").is_file() else {}
    if narrative:
        beats = narrative.get("beats", [])
        if not isinstance(beats, list):
            raise ValueError("Narrative beats must be a list")
        narration = " ".join(str(part).strip() for part in (narrative.get("opening", ""), *beats, narrative.get("closing", "")) if str(part).strip())
    else:
        narration = storyboard.get("narration", "")
    if not isinstance(narration, str) or not narration.strip():
        raise ValueError("Narration input is empty")
    words = len(re.findall(r"\b[\w’'-]+\b", narration))
    voice = style.get("narration", {})
    pace = voice.get("pace_wpm", 145) if isinstance(voice, dict) else 145
    if not isinstance(pace, (int, float)) or pace <= 0:
        raise ValueError("Resolved narration pace must be a positive number")
    estimated_seconds = words / float(pace) * 60
    if estimated_seconds > target_duration_seconds * 1.12 or estimated_seconds < target_duration_seconds * 0.48:
        raise ValueError(f"Narration pacing fails the {target_duration_seconds}s target ({words} words at {pace} wpm ≈ {estimated_seconds:.1f}s)")
    screen_policy = style.get("screen_text", {})
    max_chars = int(screen_policy.get("max_characters", 56)) if isinstance(screen_policy, dict) else 56
    max_words = int(screen_policy.get("max_words", 9)) if isinstance(screen_policy, dict) else 9
    max_lines = int(screen_policy.get("max_lines", 4)) if isinstance(screen_policy, dict) else 4
    editorial_typography = editorial.get("typography", {})
    if not isinstance(editorial_typography, dict) or not isinstance(editorial_typography.get("max_headline_lines"), int):
        raise ValueError("Editorial profile must specify a maximum headline line count")
    max_lines = min(max_lines, editorial_typography["max_headline_lines"])
    type_roles = editorial_typography.get("roles", {})
    headline_role = type_roles.get("headline", {}) if isinstance(type_roles, dict) else {}
    if isinstance(headline_role, dict):
        role_lines = headline_role.get("max_lines")
        if isinstance(role_lines, int):
            max_lines = min(max_lines, role_lines)
    quality_policy = style["quality_policy"]
    minimum_images = int(quality_policy.get("minimum_approved_image_scenes", 0))
    minimum_layouts = int(quality_policy.get("minimum_distinct_layouts", 0))
    maximum_layout_repetitions = int(quality_policy.get("maximum_layout_repetitions", len(timeline_scenes)))
    maximum_typography_scenes = int(quality_policy.get("maximum_typography_scenes", len(timeline_scenes)))
    maximum_scene_seconds = float(quality_policy.get("maximum_scene_seconds") or 0)
    opening_layout = str(quality_policy.get("required_hook_layout", "hero-image"))
    closing_layout = str(quality_policy.get("required_closing_layout", "closing-frame"))
    required_images = 0
    planned_image_sources = 0
    typography_scenes = 0
    output_scenes: list[dict[str, Any]] = []
    headline_normalizations: list[dict[str, str]] = []
    layout_normalizations: list[dict[str, str]] = []
    cursor = 0.0
    for item in timeline_scenes:
        if not isinstance(item, dict):
            raise ValueError("Composed scene entry is invalid")
        scene_id = str(item.get("id", ""))
        direction = progression_by_id.get(scene_id)
        if direction is None:
            raise ValueError(f"Scene '{scene_id}' is missing from the director's narrative progression")
        duration = item.get("duration_seconds")
        if not scene_id or not isinstance(duration, (int, float)) or duration <= 0:
            raise ValueError("Every scene needs an ID and positive duration")
        if scene_id not in {"hook", "cta"} and maximum_scene_seconds and duration > maximum_scene_seconds:  # a picture that stays longer stops being looked at (a real video held one for 9.4 s)
            raise ValueError(f"Scene '{scene_id}' lasts {duration:.1f} s over one picture, and the quality policy allows {maximum_scene_seconds:g} s at most: split its narration into two scenes")
        story = story_by_id.get(scene_id, bookend_by_id.get(scene_id, {}))
        if not isinstance(story, dict):
            story = {}
        scene_text_parts = [str(story.get(key, "")) for key in ("narration", "on_screen_text", "screen_support", "headline")]
        scene_text_parts.extend(str(item.get(key, "")) for key in ("headline", "body"))
        quotes = story.get("source_quotes", [])
        if isinstance(quotes, list):
            scene_text_parts.extend(str(item) for item in quotes)
        metric = story.get("metric")
        if isinstance(metric, dict):
            scene_text_parts.extend(str(metric.get(key, "")) for key in ("value", "label", "source_quote"))
        scene_text = " ".join(scene_text_parts)
        matched = [
            str(claim["id"]) for claim in claims
            if isinstance(claim, dict) and isinstance(claim.get("id"), str)
            and isinstance(claim.get("evidence_excerpt"), str)
            and (claim["evidence_excerpt"] in scene_text or str(claim.get("text", "")) in scene_text)
        ]
        direct_source_quotes = [
            str(quote).strip() for quote in quotes
            if isinstance(quote, str) and quote.strip() and quote.strip() in source
        ] if isinstance(quotes, list) else []
        if not matched and not direct_source_quotes and scene_id not in {"hook", "cta"}:
            raise ValueError(f"Scene '{scene_id}' has no exact source evidence; revise it before generating assets")
        headline = str(item.get("headline", "")).strip()
        if scene_id == "cta" and (len(headline) > max_chars or len(headline.split()) > max_words
                or len([line for line in headline.splitlines() if line.strip()]) > max_lines):
            shortened = _fit_cta_headline(headline, max_chars, max_words, max_lines)
            headline_normalizations.append({"scene_id": scene_id, "original": headline, "normalized": shortened, "reason": "format text limits"})
            headline = shortened
        if (len(headline) > max_chars or len(headline.split()) > max_words
                or len([line for line in headline.splitlines() if line.strip()]) > max_lines):
            raise ValueError(f"Scene '{scene_id}' headline exceeds the selected format's text limits")
        asset_required = bool(story.get("asset_required", False))
        if asset_required or bool(item.get("image")) or bool(story.get("image_path")):
            planned_image_sources += 1
        if asset_required:
            if (story.get("visual_mode") != "generated_image"
                    or not str(story.get("image_prompt", "")).strip()
                    or not str(story.get("visual_direction", "")).strip()):
                raise ValueError(f"Scene '{scene_id}' requires an image but lacks its visual direction or image prompt")
            required_images += 1
        if story.get("visual_mode") == "typography":
            typography_scenes += 1
        has_image = bool(item.get("image")) or bool(story.get("image_path"))
        layout = str(item.get("layout") or story.get("layout") or "editorial-copy")
        if scene_id not in {"hook", "cta"}:
            if re.search(r"\b\d+(?:\.\d+)?%", headline):
                if layout != "evidence-card":
                    layout_normalizations.append({"scene_id": scene_id, "original": layout, "normalized": "evidence-card", "reason": "source-backed metric headline"})
                layout = "evidence-card"
            elif layout in {opening_layout, closing_layout}:
                layout_normalizations.append({"scene_id": scene_id, "original": layout, "normalized": "split-editorial", "reason": "reserve image-led bookend layouts for opening and close"})
                layout = "split-editorial"
        blocks = item.get("design_blocks")
        if not isinstance(blocks, list) or not blocks:
            block_input = dict(item)
            block_input["layout"] = layout
            blocks = resolve_scene_blocks(block_input, str(item.get("kind", "content")), has_image=has_image)
        elif any(isinstance(block, dict) and block.get("layer") == "layout" for block in blocks):
            blocks = [dict(block) if isinstance(block, dict) else block for block in blocks]
            for block in blocks:
                if isinstance(block, dict) and block.get("layer") == "layout":
                    block["id"] = layout
                    block["role"] = {
                        "evidence-card": "source-backed metric with direct editorial labels",
                        "split-editorial": "asymmetric image and copy composition",
                    }.get(layout, block.get("role", "editorial scene layout"))
        is_3d_layout = any(isinstance(block, dict) and block.get("id") in GPU_GRAPHICS for block in blocks)
        canvas = timeline.get("canvas", {}) if isinstance(timeline.get("canvas"), dict) else {}
        canvas_width = int(canvas.get("width", 1080))
        safe_area = style.get("safe_area", {}) if isinstance(style.get("safe_area"), dict) else {}
        safe_width = canvas_width - int(safe_area.get("left", 0)) - int(safe_area.get("right", 0))
        role_width = headline_role.get("max_width_percent") if isinstance(headline_role, dict) else None
        if isinstance(role_width, int):
            headline_width = min(safe_width, int(canvas_width * role_width / 100))
        elif layout == "split-editorial":
            headline_width = min(safe_width, int(canvas_width * 0.55))
        elif layout == "process-flow" and is_3d_layout:
            headline_width = min(safe_width, 460)
        else:
            headline_width = min(safe_width, int(canvas_width * 0.88))
        title_size = style["type_scale"].get("hook", 104) if scene_id in {"hook", "cta"} else style["type_scale"].get("title", 76)
        size_role = type_roles.get("closing_action" if scene_id in {"hook", "cta"} else "headline", {}) if isinstance(type_roles, dict) else {}
        if isinstance(size_role, dict) and isinstance(size_role.get("min_size"), int) and isinstance(size_role.get("max_size"), int):  # the renderer clamps the size to the role range: estimate with what is drawn
            title_size = max(size_role["min_size"], min(size_role["max_size"], int(title_size)))
        estimated_chars_per_line = max(8, int(headline_width / (int(title_size) * 0.54)))
        estimated_headline_lines = max(1, (len(headline) + estimated_chars_per_line - 1) // estimated_chars_per_line)
        if estimated_headline_lines > max_lines:
            raise ValueError(f"Scene '{scene_id}' headline is too long for its {layout} layout ({estimated_headline_lines} estimated lines; maximum {max_lines})")
        required_gpu = any(
            isinstance(block, dict) and block.get("layer") == "graphics"
            and block.get("id") in GPU_GRAPHICS
            for block in blocks
        )
        output_scenes.append({
            "scene_id": scene_id,
            "story_beat": str(story.get("story_beat") or story.get("narration") or item.get("headline") or scene_id),
            "purpose": str(story.get("purpose") or direction.get("purpose") or direction.get("role") or item.get("kind") or "story beat"),
            "directorial_role": str(direction.get("role") or "story beat"),
            "narration": str(story.get("narration") or storyboard.get("hook" if scene_id == "hook" else "closing_cta" if scene_id == "cta" else "title", "")),
            "on_screen_text": headline,
            "supporting_text": str(item.get("body", "")),
            "duration_seconds": round(float(duration), 3),
            "start_seconds": round(cursor, 3),
            "source_refs": matched,
            "direct_source_quotes": direct_source_quotes,
            "layout": layout,
            "visual_motifs": [str(motif) for motif in direction.get("visual_motifs", []) if isinstance(motif, str)] if isinstance(direction.get("visual_motifs"), list) else [str(motif) for motif in treatment.get("visual_motifs", []) if isinstance(motif, str)],
            "design_blocks": blocks,
            "asset_brief": {
                "required": asset_required,
                "visual_direction": str(story.get("visual_direction", "")),
                "image_prompt": str(story.get("image_prompt", "")),
                "image_path": story.get("image_path"),
                "provenance_required": True,
                "rights_review_required": True,
                "rights_status_before_review": "not_verified",
            },
            "render_requirements": {
                "provider": "remote.gpu" if required_gpu else "remote.cpu",
                "webgl": required_gpu,
                "expected_device": "NVIDIA RTX" if required_gpu else None,
                "canvas": timeline.get("canvas", {"width": 1080, "height": 1920}),
            },
            "continuity_in": str(direction.get("continuity_in") or ("opening promise" if not output_scenes else f"continue {output_scenes[-1]['visual_motifs'][0]}" if output_scenes[-1]["visual_motifs"] else "carry forward the preceding scene's visual motif")),
            "continuity_out": str(direction.get("continuity_out") or (f"carry {output_scenes[-1]['visual_motifs'][0]} into the next scene" if output_scenes and output_scenes[-1]["visual_motifs"] else "carry the central visual motif into the next scene")),
            "review_checks": ["source relevance", "text fit", "safe areas", "asset presence", "frame is not blank"],
        })
        cursor += float(duration)
    if abs(cursor - target_duration_seconds) > 1 / 30:
        raise ValueError(f"Scene duration total {cursor:.3f}s does not match target {target_duration_seconds}s")
    layouts = {scene["layout"] for scene in output_scenes}
    if len(layouts) < minimum_layouts:
        raise ValueError(f"Premium policy requires {minimum_layouts} distinct layouts; the director supplied {len(layouts)}")
    layout_counts = {layout: sum(scene["layout"] == layout for scene in output_scenes) for layout in layouts}
    overused_layouts = {layout: count for layout, count in layout_counts.items() if count > maximum_layout_repetitions}
    if overused_layouts:
        raise ValueError(f"Premium policy limits layout repetition to {maximum_layout_repetitions}: {overused_layouts}")
    # Legacy storyboards without explicit bookend briefs borrow the first and
    # last story stills. Premium storyboards now plan dedicated bookend assets.
    explicit_bookends = all(scene_id in bookend_by_id for scene_id in ("hook", "cta"))
    image_led_scenes = planned_image_sources if explicit_bookends else planned_image_sources + (2 if planned_image_sources else 0)
    if image_led_scenes < minimum_images:
        raise ValueError(f"Premium policy requires {minimum_images} image-led scenes; the composition contains {image_led_scenes}")
    if typography_scenes > maximum_typography_scenes:
        raise ValueError(f"Premium policy allows at most {maximum_typography_scenes} typography-only scenes; the storyboard plans {typography_scenes}")
    if output_scenes[0]["layout"] != opening_layout or output_scenes[-1]["layout"] != closing_layout:
        raise ValueError(f"Premium policy requires {opening_layout} opening and {closing_layout} closing layouts")
    result = {
        "schema": "atom.scene-plan/v1",
        "source_artifact": {"type": "content-brief", "sha256": _digest(project / "content-brief.json"), "newsletter_sha256": source_sha},
        "directorial_treatment_sha256": _digest(project / "directorial-treatment.json"),
        "blueprint_sha256": _digest(project / "video-blueprint.json"),
        "directorial_thesis": str(treatment.get("thesis") or blueprint.get("narrative", {}).get("thesis", "")),
        "profile_versions": {"style": _read(project / "manifest.json").get("style", {}), "quality_policy": quality_policy, "editorial_system": style.get("editorial_system", {})},
        "preflight": {
            "result": "passed",
            "checks": {
                "source_identity": "passed", "director_arc": "passed", "narration_pacing": "passed",
                "scene_source_evidence": "passed", "screen_text_limits": "passed", "asset_prompts": "passed",
                "premium_image_coverage": "passed", "layout_variety": "passed", "layout_repetition": "passed",
                "bookend_layouts": "passed", "target_duration": "passed", "resolved_editorial_style": "passed",
                "asset_rights": "review_required_before_scene_assembly",
            },
            "metrics": {"narration_words": words, "estimated_narration_seconds": round(estimated_seconds, 2), "planned_image_scenes": image_led_scenes, "generated_image_assets": required_images, "distinct_layouts": len(layouts), "layout_counts": layout_counts},
        },
        "duration_seconds": target_duration_seconds,
        "fps": int(timeline.get("fps", 30)),
        "headline_normalizations": headline_normalizations,
        "layout_normalizations": layout_normalizations,
        "scenes": output_scenes,
    }
    ids = [scene["scene_id"] for scene in output_scenes]
    if len(ids) != len(set(ids)):
        raise ValueError("Scene IDs must be unique")
    _write(project / "scene-plan.json", result)
    _write(project / "storyboard.json", storyboard)
    return {"status": "succeeded", "skill": "scene-plan", "output": str(project / "scene-plan.json"), "scenes": len(output_scenes), "duration_seconds": cursor}


def build_scene_components(project: Path) -> dict[str, Any]:
    project = project.expanduser().resolve()
    plan = _read(project / "scene-plan.json")
    timeline = _read(project / "scene.json")
    timeline_scenes = timeline.get("scenes", [])
    timeline_by_id = {str(item.get("id")): item for item in timeline_scenes if isinstance(item, dict)}
    storyboard = _read(project / "storyboard.json")
    storyboard_by_id = {str(item.get("id")): item for item in storyboard.get("scenes", []) if isinstance(item, dict)}
    bookend_assets = storyboard.get("bookend_assets", {})
    if isinstance(bookend_assets, dict):
        storyboard_by_id.update({str(key): value for key, value in bookend_assets.items() if key in {"hook", "cta"} and isinstance(value, dict)})
    asset_plan = _read(project / "asset-plan.json")
    if asset_plan.get("review_status") != "approved_by_operator":
        raise ValueError("Scene assembly requires an approved asset board")
    assets_for_review = asset_plan.get("assets", [])
    if not isinstance(assets_for_review, list):
        raise ValueError("Asset plan assets must be a list")
    rights_pending = [
        str(item.get("scene_id", "unknown")) for item in assets_for_review
        if isinstance(item, dict) and item.get("rights_review_status") != "reviewed_by_operator"
    ]
    manifest = _read(project / "manifest.json")
    style = manifest.get("style", {})
    style_id = style.get("id") if isinstance(style, dict) else None
    target = project / "scene-components"
    target.mkdir(parents=True, exist_ok=True)
    components: list[dict[str, Any]] = []
    for scene in plan.get("scenes", []):
        if not isinstance(scene, dict):
            raise ValueError("Scene plan contains an invalid scene")
        scene_id = str(scene["scene_id"])
        render_scene = timeline_by_id.get(scene_id)
        if render_scene is None:
            raise ValueError(f"Scene '{scene_id}' is missing from the composed timeline")
        if round(float(render_scene.get("duration_seconds", 0)), 3) != round(float(scene.get("duration_seconds", 0)), 3):
            raise ValueError(f"Scene '{scene_id}' duration differs between the plan and timeline")
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "-", scene_id).strip("-") or "scene"
        planned_scene = dict(scene)
        story = storyboard_by_id.get(scene_id)
        if story is not None:
            for source_key, target_key in (("narration", "narration"), ("on_screen_text", "on_screen_text"), ("screen_support", "supporting_text"), ("layout", "layout"), ("diagram_steps", "diagram_steps")):
                if source_key in story:
                    planned_scene[target_key] = story[source_key]
            planned_scene["design_blocks"] = resolve_scene_blocks(planned_scene, str(story.get("kind", "content")), has_image=bool(story.get("image_path")))
        component = {
            "schema": "atom.hyperframes-scene-component/v1",
            "scene_id": scene_id,
            "scene": planned_scene,
            "render_scene": render_scene,
            "plan_sha256": _digest(project / "scene-plan.json"),
            "storyboard_sha256": _digest(project / "storyboard.json"),
            "profile_id": style_id,
            "assets": [asset for asset in assets_for_review if isinstance(asset, dict) and asset.get("scene_id") == scene_id],
            "renderer": "HyperFrames",
        }
        component_bytes = json.dumps(component, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(component_bytes).hexdigest()
        component["sha256"] = digest
        folder = target / f"{safe_id}-{digest[:10]}"
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder / "component.json", component)
        components.append({"scene_id": scene_id, "path": folder.name, "sha256": digest, "duration_seconds": scene["duration_seconds"], "design_blocks": [f"{block.get('layer')}.{block.get('id')}" for block in planned_scene["design_blocks"] if isinstance(block, dict)]})
    _write(target / "manifest.json", {
        "schema": "atom.scene-components/v1", "plan_sha256": _digest(project / "scene-plan.json"),
        "components": components,
        "publication_clearance": "pending_rights_review" if rights_pending else "cleared_by_operator",
        "rights_review_pending_scenes": rights_pending,
    })
    return {"status": "succeeded", "skill": "scene-components", "output_dir": str(target), "components": len(components)}
