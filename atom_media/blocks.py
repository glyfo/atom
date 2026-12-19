#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Reusable, layered visual blocks for Atom's newsletter video Line."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
CATALOG_PATH = REPOSITORY / "media-blocks" / "catalog.json"


def load_catalog() -> dict[str, Any]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    if catalog.get("schema") != "atom.media-block-catalog/v1":
        raise ValueError("Unsupported media block catalog schema")
    return catalog


def _block(catalog: dict[str, Any], layer: str, identifier: str) -> dict[str, Any]:
    try:
        block = catalog["layers"][layer][identifier]
    except (KeyError, TypeError) as error:
        raise ValueError(f"Unknown media block {layer}.{identifier}") from error
    return {"layer": layer, "id": identifier, **block}


GPU_GRAPHICS = frozenset({"root-zone-cutaway-3d", "process-line-3d"})  # WebGL: only the GPU of the node draws them


def resolve_scene_blocks(scene: dict[str, Any], kind: str, *, has_image: bool = False) -> list[dict[str, Any]]:
    """Choose a ready-made stack from the catalog; authoring agents needn't search."""
    catalog = load_catalog()
    layout = str(scene.get("layout") or ("hero-image" if kind == "hook" else "closing-frame" if kind == "cta" else "editorial-image" if has_image else "editorial-copy"))
    if layout == "editorial-image":
        layout = "split-editorial"
    if layout == "editorial-copy":
        layout = "evidence-card" if scene.get("metric") else "process-flow" if scene.get("diagram_steps") else "editorial-copy"
    visual = scene.get("visual_mode")
    subject_text = " ".join([
        str(scene.get("headline", "")), str(scene.get("visual_direction", "")),
        " ".join(str(item) for item in scene.get("diagram_steps", [])),
        " ".join(str(item) for item in scene.get("source_quotes", [])),
    ]).lower()
    root_zone_terms = ("soil", "root", "moisture", "sensor", "irrigat")
    graphic = (
        "root-zone-cutaway-3d" if layout == "process-flow" and scene.get("diagram_steps") and any(term in subject_text for term in root_zone_terms)
        else "process-line-3d" if layout == "process-flow" and scene.get("diagram_steps")
        else "source-backed-metric" if scene.get("metric") else "none"
    )
    motion = "slow-push" if has_image else "staggered-reveal"
    transition = "match-cut" if layout in {"hero-image", "split-editorial", "closing-frame"} else "masked-reveal"
    return [
        _block(catalog, "layout", layout),
        _block(catalog, "typography", "editorial-hierarchy"),
        _block(catalog, "imagery", "documentary-still" if has_image or visual == "generated_image" else "none"),
        _block(catalog, "graphics", graphic),
        _block(catalog, "motion", motion),
        _block(catalog, "transition", transition),
    ]


def resolve_line_blocks() -> dict[str, Any]:
    catalog = load_catalog()
    return {
        "schema": "atom.media-block-stack/v1",
        "preset": "linkedin-editorial-premium",
        "layers": [
            _block(catalog, "narrative", "newsletter-story"),
            _block(catalog, "typography", "editorial-hierarchy"),
            _block(catalog, "audio", "narrated-intro-close"),
            _block(catalog, "render", "hyperframes-remote-gpu"),
        ],
    }
