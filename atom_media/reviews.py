#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Validate Factory scene and sequence review submissions against current previews."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from atom_media.scene import compose as compose_scene
from atom_media.style import load_style_profile
from atom_media.storyboard import StoryboardError, validate_storyboard


def _read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def consume_review_submission(project: Path, evidence_path: Path, output: Path, *, kind: str) -> dict[str, Any]:
    project = project.expanduser().resolve()
    evidence = _read(evidence_path)
    submission = evidence.get("review")
    if not isinstance(submission, dict):
        raise ValueError("Review submission evidence is malformed")
    preview_dir = project / ("scene-previews" if kind == "scene" else "sequence-preview")
    preview = _read(preview_dir / "manifest.json")
    actual_hash = preview.get("render", {}).get("sha256") if isinstance(preview.get("render"), dict) else None
    if submission.get("preview_sha256") != actual_hash:
        raise ValueError("Review submission refers to a different preview; use the current review-template.json")
    reviewer = submission.get("reviewer")
    decision = submission.get("decision")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Review submission must identify reviewer")
    if decision not in {"passed", "revise"}:
        raise ValueError("Review decision must be passed or revise")
    plan = _read(project / "scene-plan.json")
    scene_ids = {str(item.get("scene_id")) for item in plan.get("scenes", []) if isinstance(item, dict)}
    if kind == "scene":
        rows = submission.get("scenes")
        if (not isinstance(rows, list) or len(rows) != len(scene_ids)
                or {str(row.get("scene_id")) for row in rows if isinstance(row, dict)} != scene_ids):
            raise ValueError("Scene review must contain exactly one decision for every planned scene")
        for row in rows:
            if not isinstance(row, dict) or row.get("decision") not in {"passed", "revise"}:
                raise ValueError("Each scene needs a passed or revise decision")
            if not isinstance(row.get("findings", []), list) or not isinstance(row.get("requested_changes", []), list):
                raise ValueError("Scene findings and requested_changes must be arrays")
            if row["decision"] == "revise" and (not row.get("requested_changes") or not isinstance(row.get("patch"), dict) or not row["patch"]):
                raise ValueError(f"Scene '{row['scene_id']}' needs concrete requested_changes and a nonempty structured patch")
        derived = "passed" if all(row["decision"] == "passed" for row in rows) else "revise"
        if decision != derived:
            raise ValueError("Overall scene decision must match the individual scene decisions")
        changed = [row for row in rows if row["decision"] == "revise"]
        if changed:
            _apply_scene_patches(project, changed)
        report = {
            "schema": "atom.scene-review-report/v1", "decision": decision,
            "reviewer": reviewer, "reviewer_model": submission.get("reviewer_model"),
            "preview_sha256": actual_hash, "preview_manifest": "../scene-previews/manifest.json",
            "scenes": rows, "submitted_at": evidence.get("submitted_at"),
            "trace_id": evidence.get("trace_id"),
        }
    else:
        findings = submission.get("findings", [])
        affected = submission.get("scene_ids", [])
        if not isinstance(findings, list) or not isinstance(affected, list):
            raise ValueError("Sequence findings and scene_ids must be arrays")
        if any(str(scene_id) not in scene_ids for scene_id in affected):
            raise ValueError("Sequence review refers to an unknown scene ID")
        if decision == "revise" and not affected:
            raise ValueError("A sequence revision must identify at least one affected scene")
        patches = submission.get("scene_patches", [])
        if patches:
            if not isinstance(patches, list):
                raise ValueError("scene_patches must be an array")
            patch_ids = {str(row.get("scene_id")) for row in patches if isinstance(row, dict) and isinstance(row.get("patch"), dict) and row["patch"]}
            if decision == "revise" and not set(map(str, affected)).issubset(patch_ids):
                raise ValueError("Every affected scene needs a nonempty structured patch to resume production")
            _apply_scene_patches(project, patches)
        elif decision == "revise":
            raise ValueError("A sequence revision requires scene_patches with concrete field changes")
        report = {
            "schema": "atom.sequence-review-report/v1", "decision": decision,
            "reviewer": reviewer, "reviewer_model": submission.get("reviewer_model"),
            "preview_sha256": actual_hash, "preview_manifest": "../sequence-preview/manifest.json",
            "findings": findings, "scene_ids": affected,
            "scene_patches": patches,
            "pacing": submission.get("pacing"), "continuity": submission.get("continuity"),
            "source_coverage": submission.get("source_coverage"),
            "narration_alignment": submission.get("narration_alignment"),
            "submitted_at": evidence.get("submitted_at"), "trace_id": evidence.get("trace_id"),
        }
    _write(output, report)
    return {"status": "succeeded", "skill": f"{kind}-review-submit", "decision": decision, "output": str(output), "revision_scene_ids": [row.get("scene_id") for row in report.get("scenes", []) if isinstance(row, dict) and row.get("decision") == "revise"] if kind == "scene" else report.get("scene_ids", [])}


def _apply_scene_patches(project: Path, rows: list[dict[str, Any]]) -> None:
    path = project / "storyboard.json"
    storyboard = _read(path)
    scenes = storyboard.get("scenes")
    if not isinstance(scenes, list):
        raise ValueError("Storyboard has no scenes to revise")
    allowed = {"narration", "on_screen_text", "layout", "diagram_steps"}
    for row in rows:
        scene_id = str(row.get("scene_id", ""))
        patches = row.get("patch", {})
        if not isinstance(patches, dict):
            raise ValueError("Scene patch must be an object")
        unknown = set(patches) - allowed
        if unknown:
            raise ValueError(f"Unsupported scene patch field(s): {', '.join(sorted(unknown))}")
        target = next((item for item in scenes if isinstance(item, dict) and str(item.get("id")) == scene_id), None)
        if target is None and scene_id in {"hook", "cta"}:
            key = "hook" if scene_id == "hook" else "closing_cta"
            text = patches.get("on_screen_text") or patches.get("narration")
            if text:
                storyboard[key] = str(text)
            extra = set(patches) - {"on_screen_text", "narration"}
            if extra:
                raise ValueError(f"Bookend scene patch fields are limited to narration and on_screen_text: {sorted(extra)}")
            continue
        if target is None and patches:
            raise ValueError(f"Cannot patch unknown storyboard scene '{scene_id}'")
        if target is not None:
            target.update(patches)
    source = (project / "source.md").read_text(encoding="utf-8")
    manifest = _read(project / "manifest.json")
    style = manifest.get("style", {})
    style_id = style.get("id") if isinstance(style, dict) else None
    profile_path = style.get("profile_path") if isinstance(style, dict) else None
    profile_source = (project / str(profile_path)) if isinstance(profile_path, str) else style_id
    if isinstance(profile_source, Path) and not profile_source.is_file():
        profile_source = style_id
    profile = load_style_profile(profile_source) if profile_source else {}
    quality_profile = profile.get("quality_profile", {}) if isinstance(profile, dict) else {}
    validation_style_id = "cinematic-premium-v2" if isinstance(quality_profile, dict) and quality_profile.get("id") == "premium" else style_id
    try:
        storyboard = validate_storyboard(
            storyboard, source, int(storyboard.get("target_duration_seconds", 35)),
            storyboard.get("source_url"), str(validation_style_id) if validation_style_id else None,
            profile.get("screen_text", {}) if isinstance(profile, dict) else {},
        )
    except StoryboardError as error:
        raise ValueError(f"Scene revision failed storyboard validation: {error}") from error
    _write(path, storyboard)
    if any(isinstance(row.get("patch"), dict) and row["patch"] for row in rows):
        narrative_path = project / "narrative.json"
        if narrative_path.is_file():
            narrative = _read(narrative_path)
            story_scenes = [item for item in scenes if isinstance(item, dict)]
            narrative["opening"] = str(storyboard.get("hook", narrative.get("opening", "")))
            narrative["beats"] = [str(item.get("narration", "")).strip() for item in story_scenes if str(item.get("narration", "")).strip()]
            narrative["closing"] = str(storyboard.get("closing_cta", narrative.get("closing", "")))
            _write(narrative_path, narrative)
        source_path = project / "source.md"
        compose_scene(
            storyboard, str(manifest.get("pattern", "hook-story-cta")), project,
            source_text=source, source_path=source_path, source_url=storyboard.get("source_url"),
            generation=manifest.get("generation"), style_id=str(profile_source) if profile_source else None,
        )
