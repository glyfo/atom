#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Generate and review optional per-scene still images for a newsletter project."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Callable


class SceneAssetError(ValueError):
    pass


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
    for item in assets:
        scene = next(row for row in storyboard["scenes"] if row["id"] == item["scene_id"])
        cards.append(
            "<article><img src=\"" + html.escape(item["path"], quote=True) + "\"><h2>" + html.escape(item["scene_id"]) + " · " + html.escape(scene["on_screen_text"]) + "</h2>"
            "<p>" + html.escape(scene["visual_direction"]) + "</p><details><summary>Image prompt</summary><pre>" + html.escape(item["prompt"]) + "</pre></details>"
            "<p class=\"meta\">" + html.escape(item.get("model") or "model reported by Atom") + " · " + str(item["width"]) + " × " + str(item["height"]) + " · sha256 " + item["sha256"] + "</p></article>"
        )
    message = "No generated scene images are registered. Add visual_mode=generated_image with image_prompt to selected scenes." if not cards else "Review every image for source relevance, crop, visual continuity, and any invented text before recomposing."
    document = "<!doctype html><html><head><meta charset=\"utf-8\"><title>Atom scene asset review</title><style>body{font:16px system-ui;max-width:1100px;margin:32px auto;padding:0 20px;color:#17212b}h1{font-size:28px}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px}article{border:1px solid #d5dbe2;padding:14px;border-radius:14px}img{width:100%;aspect-ratio:16/10;object-fit:cover;background:#e8edf2;border-radius:8px}h2{font-size:19px;margin:12px 0 6px}pre{white-space:pre-wrap;overflow-wrap:anywhere}.meta{font:12px ui-monospace,monospace;color:#53606b}</style></head><body><h1>Scene image review</h1><p>" + html.escape(message) + "</p><section>" + "".join(cards) + "</section></body></html>"
    target = project / "asset-review.html"
    target.write_text(document, encoding="utf-8")
    return target


def build_scene_assets(project_dir: Path, *, generate_missing: bool, scene_ids: list[str] | None, force: bool, generate: Callable[[str, Path, int, int, int], dict[str, Any]] | None, style_prompt_rules: list[str] | None = None, width: int = 1024, height: int = 576, steps: int = 12) -> dict[str, Any]:
    project = project_dir.expanduser().resolve()
    story_path = project / "storyboard.json"
    if not story_path.is_file():
        raise SceneAssetError(f"Cannot find storyboard: {story_path}")
    try:
        storyboard = json.loads(story_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SceneAssetError("Storyboard JSON is invalid") from error
    if not isinstance(storyboard, dict) or not isinstance(storyboard.get("scenes"), list):
        raise SceneAssetError("Storyboard must contain a scenes array")
    selected = set(scene_ids or [])
    known = {scene.get("id") for scene in storyboard["scenes"] if isinstance(scene, dict)}
    unknown = selected - known
    if unknown:
        raise SceneAssetError("Unknown scene ID(s): " + ", ".join(sorted(unknown)))
    if force and len(selected) != 1:
        raise SceneAssetError("--force requires exactly one --scene ID")
    if not generate_missing and not selected:
        raise SceneAssetError("Choose --generate-missing or --scene ID")
    if generate_missing and generate is None:
        raise SceneAssetError("Generating stills requires a connected Atom server")
    eligible = [scene for scene in storyboard["scenes"] if scene.get("visual_mode") == "generated_image" and (not selected or scene.get("id") in selected)]
    if selected and any(next(row for row in storyboard["scenes"] if row.get("id") == key).get("visual_mode") != "generated_image" for key in selected):
        raise SceneAssetError("Only generated_image scenes can request a generated still")
    if len(eligible) > 5:
        raise SceneAssetError("Generate at most five still images per command")
    if force and eligible[0].get("image_path") is None:
        raise SceneAssetError("--force is only for regenerating a scene that already has an image_path")
    if force:
        prior = plan_path = project / "asset-plan.json"
        try:
            old_plan = json.loads(prior.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            old_plan = {}
        old_assets = old_plan.get("assets", []) if isinstance(old_plan, dict) else []
        if not any(item.get("scene_id") == eligible[0].get("id") and str(item.get("path", "")).startswith("assets/generated/") for item in old_assets if isinstance(item, dict)):
            raise SceneAssetError("--force will not replace supplied images; this scene has no Atom-generated asset record")
    results: list[dict[str, Any]] = []
    plan_path = project / "asset-plan.json"
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.is_file() else {"schema": "atom.scene-assets/v1", "assets": []}
    except (OSError, json.JSONDecodeError):
        plan = {"schema": "atom.scene-assets/v1", "assets": []}
    if not isinstance(plan.get("assets"), list):
        plan["assets"] = []
    for scene in eligible:
        scene_id = str(scene["id"])
        if scene.get("image_path") and not force:
            continue
        prompt = str(scene.get("image_prompt", "")).strip()
        if not prompt:
            raise SceneAssetError(f"Scene {scene_id} needs an image_prompt before image generation")
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "-", scene_id).strip("-") or "scene"
        safe_id += "-" + hashlib.sha256(scene_id.encode()).hexdigest()[:6]
        target = project / "assets" / "generated" / f"{safe_id}.png"
        if target.exists() and not force:
            raise SceneAssetError(f"Refusing to overwrite {target}; use --force --scene {scene_id} to regenerate")
        full_prompt = prompt
        if style_prompt_rules:
            full_prompt += "\nArt direction: " + "; ".join(style_prompt_rules)
        full_prompt += "\nDo not include lettering, labels, logos, signatures, UI, watermarks, or charts."
        target.parent.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        generated = generate(full_prompt, target, width, height, steps)  # type: ignore[misc]
        elapsed = round((time.monotonic() - started) * 1000)
        actual_width, actual_height = _png_dimensions(target)
        record = {"scene_id": scene_id, "path": str(target.relative_to(project)), "prompt": full_prompt, "model": generated.get("profile"), "width": actual_width, "height": actual_height, "bytes": target.stat().st_size, "sha256": _digest(target), "elapsed_ms": elapsed, "runtime": "connected-image-endpoint"}
        plan["assets"] = [item for item in plan["assets"] if item.get("scene_id") != scene_id]
        plan["assets"].append(record)
        plan["review_status"] = "needs_review"
        scene["image_path"] = record["path"]
        results.append(record)
        _write_json(story_path, storyboard)
        _write_json(plan_path, plan)
    all_assets = [item for item in plan["assets"] if item.get("path") and (project / item["path"]).is_file()]
    review = _write_review(project, storyboard, all_assets)
    return {"status": "succeeded", "skill": "scene-assets", "project_dir": str(project), "generated": len(results), "assets": results, "plan": str(plan_path), "review": str(review), "recompose": f"atom skill scene-compose --storyboard {story_path} --output-dir {project}"}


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
    plan["review_status"] = "approved_by_operator"
    plan["approved_assets"] = [{"scene_id": item["scene_id"], "sha256": item["sha256"]} for item in plan["assets"]]
    _write_json(plan_path, plan)
    return {"status": "succeeded", "skill": "scene-assets", "review_status": plan["review_status"], "plan": str(plan_path)}
