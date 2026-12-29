#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""Render Atom scene bundles through the native HyperFrames HTML runtime."""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from atom_media.animation import camera_of
from atom_media.blocks import GPU_GRAPHICS
from atom_media import premium_motion
from atom_media.quality import require_premium_quality

REPOSITORY = Path(__file__).resolve().parents[1]
HYPERFRAMES_DIR = REPOSITORY / "hyperframes"


class HyperFramesRenderError(RuntimeError):
    pass


def hyperframes_executable() -> str | None:
    configured = os.environ.get("ATOM_HYPERFRAMES_CLI")
    candidates = [configured] if configured else []
    candidates.extend([
        str(HYPERFRAMES_DIR / "node_modules/.bin/hyperframes"),
        shutil.which("hyperframes"),
    ])
    return next((item for item in candidates if item and Path(item).is_file()), None)


def hyperframes_requirements() -> dict[str, bool]:
    executable = hyperframes_executable()
    browser = False
    if executable:
        try:
            browser_path = _run([executable, "browser", "path"], HYPERFRAMES_DIR, 30).stdout.strip()
            browser = bool(browser_path and Path(browser_path).is_file())
        except HyperFramesRenderError:
            browser = False
    return {
        "node": bool(shutil.which("node")),
        "hyperframes": executable is not None,
        "gsap": (HYPERFRAMES_DIR / "node_modules/gsap/dist/gsap.min.js").is_file(),
        "chromium": browser,
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "ffprobe": bool(shutil.which("ffprobe")),
    }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise HyperFramesRenderError(f"Cannot read project JSON: {path.name}") from error
    if not isinstance(value, dict):
        raise HyperFramesRenderError(f"Project JSON must be an object: {path.name}")
    return value


def _safe_bundle_file(bundle: Path, relative: str) -> Path:
    candidate = Path(relative)
    if candidate.is_absolute():
        raise HyperFramesRenderError("Bundle asset paths must be relative")
    resolved = (bundle / candidate).resolve()
    try:
        resolved.relative_to(bundle)
    except ValueError as error:
        raise HyperFramesRenderError("Bundle asset path escapes the project") from error
    if not resolved.is_file():
        raise HyperFramesRenderError(f"Bundle asset does not exist: {relative}")
    return resolved


def metric_of_scene(scene: dict[str, Any]) -> bool:
    return isinstance(scene.get("metric"), dict) and bool(scene["metric"])


def _scene_transition(scene: dict[str, Any]) -> str:
    motion = scene.get("motion", {})
    transition = motion.get("transition", {}) if isinstance(motion, dict) else {}
    value = transition.get("kind") if isinstance(transition, dict) else None
    if isinstance(value, str):
        return value
    for effect in scene.get("effects", []):
        if isinstance(effect, dict) and effect.get("type") == "scene-transition":
            return str(effect.get("mode", "cut"))
    for block in scene.get("design_blocks", []):
        if isinstance(block, dict) and block.get("layer") == "transition":
            return str(block.get("id", "cut"))
    return "cut"


def _theme(project: dict[str, Any]) -> dict[str, str]:
    raw = project.get("theme", {})
    raw = raw if isinstance(raw, dict) else {}
    aliases = {
        "background": ("background", "ground"),
        "panel": ("panel", "surface", "secondary"),
        "foreground": ("foreground", "ink", "text"),
        "muted": ("muted", "secondary_text"),
        "accent": ("accent", "primary"),
        "highlight": ("highlight", "secondary_accent"),
    }
    defaults = {"background": "#0b241b", "panel": "#15362a", "foreground": "#f7f5ed", "muted": "#c8d2cc", "accent": "#efa94f", "highlight": "#f4c36a"}
    result = {}
    for key, names in aliases.items():
        value = next((raw[name] for name in names if isinstance(raw.get(name), str)), defaults[key])
        if len(value) > 80 or any(char in value for char in "<>;{}"):
            raise HyperFramesRenderError(f"Theme value for {key} is not a valid CSS token")
        result[key] = value
    return result


def _display_qualifiers_removed(value: Any) -> str:
    """Text for the screen: parenthetical qualifiers such as "(about)" stay in the stored data and are not drawn."""
    return re.sub(r"\s{2,}", " ", re.sub(r"\s*\([^)]*\)", "", str(value or ""))).strip()


def _repeats_figure(headline: str, value: str) -> bool:
    match = re.search(r"\d[\d.,]*", value)
    return bool(match and match.group(0).rstrip(".,") in headline)


def text_zone_scrim(picture: Path, tokens: dict[str, Any] | None = None) -> tuple[float, float]:
    """The strength of the dark veil over a picture, from how bright and how busy the lower part of it is (where the headline and the captions sit): a pale shelf, a white wall or a railing
    against the sky washes out white type (the video critic called it a blocker), a dark calm picture needs no more than the usual veil. Returns the middle and the end of the gradient.
    The numbers are the `layout.scrim` of the composition profile (base_mid, base_end, brightness_from, brightness_gain, busy_from, busy_gain, maximum_extra); these are the defaults."""
    tokens = tokens or {}
    base_mid, base_end = float(tokens.get("base_mid", 0.34)), float(tokens.get("base_end", 0.9))
    try:
        from PIL import Image, ImageStat
        with Image.open(picture) as image:
            gray = image.convert("L")
            width, height = gray.size
            zone = ImageStat.Stat(gray.crop((0, int(height * 0.45), width, height)).resize((64, 64)))
            brightness, busy = zone.mean[0] / 255, zone.stddev[0] / 255
    except (OSError, ValueError, ImportError):
        return base_mid, base_end
    extra = max(0.0, (brightness - float(tokens.get("brightness_from", 0.25))) * float(tokens.get("brightness_gain", 1.6)))
    extra += max(0.0, (busy - float(tokens.get("busy_from", 0.2))) * float(tokens.get("busy_gain", 0.0)))  # a busy picture hides type even when it is not bright
    extra = min(float(tokens.get("maximum_extra", 0.5)), extra)
    return round(base_mid + extra, 2), round(min(0.95, base_end + extra / 4), 2)


def build_hyperframes_project(bundle_dir: Path, *, quality_scope: str | None = None) -> Path:
    """Create a self-contained, root-relative HyperFrames project in the bundle."""
    bundle = bundle_dir.expanduser().resolve()
    require_premium_quality(bundle, scope=quality_scope)
    project = _read_json(bundle / "scene.json")
    storyboard = _read_json(bundle / "storyboard.json")
    asset_plan = _read_json(bundle / "asset-plan.json")
    scenes = project.get("scenes")
    duration = project.get("target_duration_seconds")
    fps = project.get("fps", 30)
    canvas = project.get("canvas", {"width": 1080, "height": 1920})
    if (not isinstance(scenes, list) or not scenes or not isinstance(duration, (int, float))
            or isinstance(duration, bool) or not 30 <= duration <= 60 or fps != 30
            or canvas != {"width": 1080, "height": 1920}):
        raise HyperFramesRenderError("Premium scene project must use a 30–60 second, 1080×1920, 30 fps timeline")
    if abs(sum(float(scene.get("duration_seconds", 0)) for scene in scenes) - duration) > 0.01:
        raise HyperFramesRenderError("Scene durations do not match the project duration")

    # Factory runs compile each planned scene into a content-addressed
    # HyperFrames component. Consume those components as the render source and
    # reject stale or edited manifests before creating the composition.
    component_manifest_path = bundle / "scene-components" / "manifest.json"
    if component_manifest_path.is_file():
        component_manifest = _read_json(component_manifest_path)
        plan_path = bundle / "scene-plan.json"
        if not plan_path.is_file() or component_manifest.get("plan_sha256") != hashlib.sha256(plan_path.read_bytes()).hexdigest():
            raise HyperFramesRenderError("Scene components do not match the current scene plan; rebuild scene.component.build")
        entries = component_manifest.get("components")
        expected_ids = [str(scene.get("id", "")) for scene in scenes if isinstance(scene, dict)]
        if not isinstance(entries, list) or [str(item.get("scene_id", "")) for item in entries if isinstance(item, dict)] != expected_ids:
            raise HyperFramesRenderError("Scene component manifest does not cover the timeline in order")
        latest_timeline = {str(scene.get("id")): scene for scene in scenes if isinstance(scene, dict)}
        compiled_scenes: list[dict[str, Any]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise HyperFramesRenderError("Scene component manifest contains an invalid entry")
            relative = Path("scene-components") / str(entry.get("path", "")) / "component.json"
            component_path = _safe_bundle_file(bundle, relative.as_posix())
            component = _read_json(component_path)
            unsigned_component = {key: value for key, value in component.items() if key != "sha256"}
            actual_digest = hashlib.sha256(json.dumps(unsigned_component, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            if component.get("sha256") != actual_digest or entry.get("sha256") != actual_digest:
                raise HyperFramesRenderError(f"Scene component hash is invalid: {entry.get('scene_id')}")
            if component.get("plan_sha256") != component_manifest.get("plan_sha256"):
                raise HyperFramesRenderError(f"Scene component is stale: {entry.get('scene_id')}")
            component_scene = component.get("render_scene")
            scene_id = str(entry.get("scene_id"))
            scene_data = latest_timeline.get(scene_id)
            if not isinstance(component_scene, dict) or not isinstance(scene_data, dict) or str(component_scene.get("id")) != scene_id:
                raise HyperFramesRenderError(f"Scene component has no matching render scene: {entry.get('scene_id')}")
            if round(float(scene_data.get("duration_seconds", 0)), 3) != round(float(entry.get("duration_seconds", 0)), 3):
                raise HyperFramesRenderError(f"Scene duration changed after component review: {scene_id}; rebuild the scene component")
            planned = component.get("scene")
            if isinstance(planned, dict) and isinstance(planned.get("design_blocks"), list):
                scene_data = {**scene_data, "design_blocks": planned["design_blocks"]}
            compiled_scenes.append(scene_data)
        scenes = compiled_scenes

    root = bundle / "hyperframes-project"
    assets_dir = root / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    gsap_source = HYPERFRAMES_DIR / "node_modules/gsap/dist/gsap.min.js"
    if not gsap_source.is_file():
        raise HyperFramesRenderError("HyperFrames and GSAP are missing. Run `cd hyperframes && npm ci`.")
    shutil.copy2(gsap_source, assets_dir / "gsap.min.js")
    graphics_used = {str(block.get("id")) for scene in scenes if isinstance(scene, dict) for block in scene.get("design_blocks", [])
                     if isinstance(block, dict) and block.get("layer") == "graphics" and block.get("id") in GPU_GRAPHICS}
    has_3d = bool(graphics_used)
    if has_3d:
        three_module = HYPERFRAMES_DIR / "node_modules/three/build/three.module.min.js"
        three_core_module = HYPERFRAMES_DIR / "node_modules/three/build/three.core.min.js"
        three_license = HYPERFRAMES_DIR / "node_modules/three/LICENSE"
        scripts = {"root-zone-cutaway-3d": "three-root-zone.js", "process-line-3d": "three-process-line.js"}
        sources = [REPOSITORY / "media-blocks" / scripts[name] for name in sorted(graphics_used)]
        if not all(path.is_file() for path in (three_module, three_core_module, three_license, *sources)):
            raise HyperFramesRenderError("The bundled Three.js block is incomplete")
        shutil.copy2(three_module, assets_dir / "three.module.min.js")
        shutil.copy2(three_core_module, assets_dir / "three.core.min.js")
        for source in sources:
            shutil.copy2(source, assets_dir / source.name)
        shutil.copy2(three_license, assets_dir / "THREE-LICENSE.txt")

    approved = {str(item.get("scene_id")) for item in asset_plan.get("approved_assets", []) if isinstance(item, dict) and item.get("scene_id")}
    storyboard_by_id = {str(item.get("id")): item for item in storyboard.get("scenes", []) if isinstance(item, dict) and item.get("id")}
    bookend_assets = storyboard.get("bookend_assets", {})
    if isinstance(bookend_assets, dict):
        storyboard_by_id.update({str(key): value for key, value in bookend_assets.items() if key in {"hook", "cta"} and isinstance(value, dict)})
    compiled = {str(item.get("source_path")): str(item.get("path")) for item in project.get("assets", []) if isinstance(item, dict) and item.get("source_path") and item.get("path")}
    image_paths: dict[str, str] = {}
    ordered_ids = ["hook", *(str(item.get("id")) for item in storyboard.get("scenes", []) if isinstance(item, dict)), "cta"]
    ordered_approved = [scene_id for scene_id in ordered_ids if scene_id in approved]
    for scene_id in ordered_approved:
        story = storyboard_by_id.get(scene_id, {})
        source = story.get("image_path")
        if not isinstance(source, str):
            continue
        if source not in compiled:
            raise HyperFramesRenderError(f"Approved image is absent from the scene bundle: {source}")
        image = _safe_bundle_file(bundle, compiled[source])
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        scene_digest = hashlib.sha256(scene_id.encode("utf-8")).hexdigest()[:8]
        target_name = f"{scene_digest}-{digest[:16]}{image.suffix.lower()}"
        shutil.copy2(image, assets_dir / target_name)
        image_paths[scene_id] = f"assets/{target_name}"
    if ordered_approved:
        image_paths.setdefault("hook", image_paths[ordered_approved[0]])
        image_paths.setdefault("cta", image_paths[ordered_approved[-1]])

    theme = _theme(project)
    style = project.get("style_profile", {})
    layout_tokens = style.get("layout") if isinstance(style, dict) and isinstance(style.get("layout"), dict) else {}  # the sizes of the scenes come from the composition profile
    call_to_action = style.get("call_to_action") if isinstance(style, dict) and isinstance(style.get("call_to_action"), dict) else {}
    metric_tokens = layout_tokens.get("metric") if isinstance(layout_tokens.get("metric"), dict) else {}
    process_tokens = layout_tokens.get("process") if isinstance(layout_tokens.get("process"), dict) else {}
    closing_tokens = layout_tokens.get("closing") if isinstance(layout_tokens.get("closing"), dict) else {}
    entrance_tokens = layout_tokens.get("entrance") if isinstance(layout_tokens.get("entrance"), dict) else {}
    reframe_tokens = layout_tokens.get("reframe") if isinstance(layout_tokens.get("reframe"), dict) else {}
    backdrop_tokens = layout_tokens.get("backdrop") if isinstance(layout_tokens.get("backdrop"), dict) else {}
    entrance_alpha = min(1.0, max(0.0, float(entrance_tokens.get("start_alpha", 0.5))))
    entrance_seconds = min(1.0, max(0.1, float(entrance_tokens.get("seconds", 0.5))))
    entrance_rise = min(80, max(0, int(entrance_tokens.get("rise_px", 28))))
    fonts = style.get("fonts", {}) if isinstance(style, dict) else {}
    font_faces = []
    font_families: dict[str, str] = {}
    profile_path = style.get("profile_path") if isinstance(style, dict) else None
    if isinstance(profile_path, str):
        for role, item in fonts.items():
            if not isinstance(item, dict) or not isinstance(item.get("file"), str):
                continue
            font_file = _safe_bundle_file(bundle, (Path(profile_path).parent / item["file"]).as_posix())
            suffix = font_file.suffix.lower()
            if suffix not in {".ttf", ".otf", ".woff", ".woff2"}:
                raise HyperFramesRenderError(f"Unsupported brand font format: {font_file.name}")
            digest = hashlib.sha256(font_file.read_bytes()).hexdigest()
            name = f"{digest[:16]}{suffix}"
            shutil.copy2(font_file, assets_dir / name)
            family = str(item.get("family") or role)
            if not re.fullmatch(r"[A-Za-z0-9 _-]{1,80}", family):
                raise HyperFramesRenderError(f"Brand font family is not a safe CSS name: {role}")
            font_families[str(role)] = family
            font_faces.append(f"@font-face{{font-family:'{family}';src:url('assets/{name}')}}")

    kit = layout_tokens.get("motion_kit") == premium_motion.KIT
    scene_html, timeline_js = [], []
    cursor = 0.0
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise HyperFramesRenderError("Scene list contains a non-object entry")
        scene_id = str(scene.get("id", f"scene-{index+1}"))
        seconds = float(scene.get("duration_seconds", 0))
        if not seconds > 0:
            raise HyperFramesRenderError(f"Scene {scene_id} has an invalid duration")
        start, end = cursor, cursor + seconds
        cursor = end
        layout = str(scene.get("layout") or "hero-image")
        headline = html.escape(str(scene.get("headline") or ""))
        body = html.escape(str(scene.get("body") or ""))
        body_html = f'<p class="body">{body}</p>' if body and layout not in {"process-flow", "metric-highlight", "evidence-card"} else ""
        image = image_paths.get(scene_id)
        background = f"<img class=\"scene-image\" src=\"{html.escape(image, quote=True)}\" alt=\"\">" if image else ""
        if not image and backdrop_tokens:
            # A figure card has no picture of its own: the nearest picture of the video is its backdrop, dark and out of focus, so that the card is not on a flat wall.
            neighbours = [image_paths.get(str(other.get("id", ""))) for other in scenes[index - 1::-1]] if index else []
            neighbours += [image_paths.get(str(other.get("id", ""))) for other in scenes[index + 1:]]
            near = next((item for item in neighbours if item), None)
            if near and metric_of_scene(scene):
                blur = min(60, max(0, int(backdrop_tokens.get("blur_px", 28))))
                dim = min(1.0, max(0.1, float(backdrop_tokens.get("brightness", 0.45))))
                background = f"<img class=\"scene-image backdrop\" src=\"{html.escape(near, quote=True)}\" alt=\"\" style=\"filter:blur({blur}px) brightness({dim});transform:scale(1.2)\">"
        scrim = text_zone_scrim(root / image, layout_tokens.get("scrim") if isinstance(layout_tokens.get("scrim"), dict) else None) if image and (root / image).is_file() else (0.34, 0.9)
        scrim_style = f' style="--scrim-mid:{scrim[0]};--scrim-end:{scrim[1]}"'
        eyebrow = html.escape(str(scene.get("section_label") or ""))
        metric = scene.get("metric") if isinstance(scene.get("metric"), dict) else {}
        metric_html = ""
        headline_class = "headline"
        if metric:
            metric_value = _display_qualifiers_removed(metric.get("value"))
            metric_label = _display_qualifiers_removed(metric.get("label"))
            source = str(metric.get("source_quote") or "").strip()
            source_html = f"<p class=\"metric-source\">&ldquo;{html.escape(source)}&rdquo;</p>" if source and metric_tokens.get("show_source_quote") and len(source) <= 160 else ""
            metric_html = f"<div class=\"metric\"><strong>{html.escape(metric_value)}</strong><span>{html.escape(metric_label)}</span>{source_html}</div>"
            if metric_label and _repeats_figure(str(scene.get("headline") or ""), metric_value):
                headline_class = "headline is-repeat"  # the card already says it: the headline stays in the markup for accessibility but is not drawn twice
        steps = scene.get("diagram_steps") if isinstance(scene.get("diagram_steps"), list) else []
        diagram_html = ""
        if steps:
            if not 2 <= len(steps) <= 5:
                raise HyperFramesRenderError(f"Diagram scene {scene_id} must contain 2–5 steps")
            longest = max(len(str(step)) for step in steps)
            step_size = 46 if longest <= 22 else 42 if longest <= 32 else 38 if longest <= 44 else 34  # a long step is said smaller, not cut by its card
            diagram_html = f"<ol class=\"steps\" style=\"--step-size:{step_size}px\">" + "".join(f"<li><b>{i:02d}</b><span>{html.escape(str(step))}</span></li>" for i, step in enumerate(steps, 1)) + "</ol>"
        quote_html = ""
        cta_html = ""
        if layout == "closing-frame" and call_to_action.get("label"):
            detail = f"<small>{html.escape(str(call_to_action['detail']))}</small>" if call_to_action.get("detail") else ""
            cta_html = f"<div class=\"cta\"><b>{html.escape(str(call_to_action['label']))}</b>{detail}</div>"
        design_blocks = [item for item in scene.get("design_blocks", []) if isinstance(item, dict)]
        block_classes = " ".join("block-" + re.sub(r"[^a-z0-9-]", "", str(item.get("id", ""))) for item in design_blocks if item.get("id"))
        graphic_id = next((str(item.get("id")) for item in design_blocks if item.get("layer") == "graphics" and item.get("id") in GPU_GRAPHICS), None)
        graphic_html = ""
        if graphic_id == "root-zone-cutaway-3d":
            graphic_html = f'<div class="three-panel" data-atom-graphic="root-zone-cutaway-3d" data-start="{start:.4f}" data-duration="{seconds:.4f}"><canvas aria-label="Three-dimensional root-zone and soil moisture cutaway"></canvas><span class="three-label">ROOT-ZONE MOISTURE</span></div>'
        elif graphic_id == "process-line-3d":
            steps_count = len(scene.get("diagram_steps") or [])
            graphic_html = f'<div class="three-panel" data-atom-graphic="process-line-3d" data-steps="{steps_count}" data-start="{start:.4f}" data-duration="{seconds:.4f}"><canvas aria-label="Three-dimensional process line with {steps_count} stations"></canvas></div>'
        classes = "scene " + layout + ("" if metric else " no-metric") + (" kit" if kit else "")
        move = premium_motion.lead_move(layout, has_metric=bool(metric), steps=len(steps)) if kit else ""
        if move in {"headline", "settle"} and headline_class == "headline":
            headline = premium_motion.words(headline)
        if move == "figure":
            metric_html = metric_html.replace('<div class="metric">', '<div class="metric"><i class="rule"></i>', 1)
        leak_html = '<div class="leak"></div>' if kit and index == 0 else ""
        image_style = " has-image" if image else ""
        scene_html.append(
            f'<section id="scene-{index}" class="{classes}{image_style} {block_classes}" data-track-index="{index}">'
            f'<div class="image-layer">{background}</div><div class="shade"{scrim_style}></div>'
            f'{graphic_html}<div class="content"><p class="eyebrow">{eyebrow}</p><h1 class="{headline_class}">{headline}</h1>'
            f'{body_html}{metric_html}{diagram_html}{quote_html}{cta_html}</div>{leak_html}'
            f'<div class="progress"><i></i></div></section>'
        )
        if kit:
            timeline_js.extend(premium_motion.moves(index, move, start, seconds, steps=len(steps)))
        transition = _scene_transition(scene)
        easing = "power3.out"
        timeline_js.append(f"tl.set('#scene-{index}',{{opacity:1,zIndex:{index+1}}},{start:.4f});")
        # The content comes in while the scene comes in (it starts half visible: a cut to a plain background would show an empty frame), and a scene is never faded out before the next one covers it: the two cross, and no frame is left empty.
        timeline_js.append(f"tl.fromTo('#scene-{index} .content',{{y:{entrance_rise},autoAlpha:{entrance_alpha}}},{{y:0,autoAlpha:1,duration:{entrance_seconds},ease:'{easing}'}},{start:.4f});")
        if cta_html:  # the call to action rises a moment after the headline, and stays
            timeline_js.append(f"tl.fromTo('#scene-{index} .cta',{{y:36,autoAlpha:0}},{{y:0,autoAlpha:1,duration:.55,ease:'power3.out'}},{start + min(0.7, max(0.2, seconds * 0.3)):.4f});")
        if image:
            motion = scene.get("motion", {})
            camera = motion.get("camera", {}) if isinstance(motion, dict) else {}
            scale = 1.06 if camera.get("mode") == "slow-push" else 1.0
            animated = camera_of(asset_plan, scene_id)
            if animated:  # the opening and closing pictures: the camera move that the image generation planned
                timeline_js.append(f"tl.fromTo('#scene-{index} .scene-image',{{scale:{animated['scale_from']},xPercent:{animated['x_from']},yPercent:{animated['y_from']}}},{{scale:{animated['scale_to']},xPercent:{animated['x_to']},yPercent:{animated['y_to']},duration:{seconds:.4f},ease:'power1.inOut'}},{start:.4f});")
            else:
                timeline_js.append(f"tl.fromTo('#scene-{index} .scene-image',{{scale:1.12,xPercent:-1}},{{scale:{scale},xPercent:1,duration:{seconds:.4f},ease:'none'}},{start:.4f});")
        if image and reframe_tokens and seconds >= float(reframe_tokens.get("minimum_seconds", 99)):
            # A long picture is cut once to a tighter crop of itself (a punch-in on a detail), so that the eye has something new without a new picture.
            at = start + seconds * min(0.8, max(0.2, float(reframe_tokens.get("at", 0.5))))
            origin = str(reframe_tokens.get("origin", "62% 38%"))
            if re.fullmatch(r"\d{1,3}% \d{1,3}%", origin):
                timeline_js.append(f"tl.set('#scene-{index} .image-layer',{{scale:{float(reframe_tokens.get('scale', 1.16)):.3f},transformOrigin:'{origin}'}},{at:.4f});")
        timeline_js.append(f"tl.fromTo('#scene-{index} .progress i',{{scaleX:0}},{{scaleX:1,duration:{seconds:.4f},ease:'none'}},{start:.4f});")
        if index and transition == "masked-reveal":
            timeline_js.append(f"tl.fromTo('#scene-{index}',{{clipPath:'inset(0 0 100% 0)'}},{{clipPath:'inset(0 0 0% 0)',duration:.62,ease:'power2.inOut'}},{start:.4f});")
        elif index and transition in {"dissolve", "fade", "opening-reveal", "resolve"}:
            timeline_js.append(f"tl.fromTo('#scene-{index}',{{opacity:0}},{{opacity:1,duration:.42,ease:'power1.out'}},{start:.4f});")
        if index == len(scenes) - 1:
            timeline_js.append(f"tl.to('#scene-{index}',{{opacity:0,duration:.28,ease:'power1.in'}},{max(start, end-.28):.4f});")

    display_font = font_families.get("display", "Inter")
    body_font = font_families.get("body", display_font)
    scale = style.get("type_scale", {}) if isinstance(style, dict) else {}
    safe = style.get("safe_area", {}) if isinstance(style, dict) else {}
    title_px = int(scale.get("title", 86)) if isinstance(scale, dict) else 86
    hook_px = int(scale.get("hook", 104)) if isinstance(scale, dict) else 104
    body_px = int(scale.get("body", 44)) if isinstance(scale, dict) else 44
    label_px = int(scale.get("label", 32)) if isinstance(scale, dict) else 32
    metric_px = max(128, int(scale.get("numeric", 80))) if isinstance(scale, dict) else 128
    safe_top = int(safe.get("top", 128)) if isinstance(safe, dict) else 128
    safe_right = int(safe.get("right", 88)) if isinstance(safe, dict) else 88
    safe_bottom = int(safe.get("bottom", 224)) if isinstance(safe, dict) else 224
    safe_left = int(safe.get("left", 88)) if isinstance(safe, dict) else 88
    editorial = style.get("editorial_system", {}) if isinstance(style, dict) else {}
    typography_rules = editorial.get("typography", {}) if isinstance(editorial, dict) else {}
    roles = typography_rules.get("roles", {}) if isinstance(typography_rules, dict) else {}
    roles = roles if isinstance(roles, dict) else {}

    def role_size(role_name: str, fallback: int) -> int:
        role = roles.get(role_name, {})
        if not isinstance(role, dict):
            return fallback
        scale_name = role.get("scale")
        value = scale.get(scale_name, fallback) if isinstance(scale_name, str) and isinstance(scale, dict) else fallback
        return max(int(role.get("min_size", fallback)), min(int(role.get("max_size", fallback)), int(value)))

    def role_font(role_name: str, fallback: str) -> str:
        role = roles.get(role_name, {})
        role = role if isinstance(role, dict) else {}
        family = role.get("font")
        if family == "mono":
            return font_families.get("mono", "Menlo")
        if family == "body":
            return body_font
        if family == "display":
            return display_font
        return fallback

    headline_role = roles.get("headline", {}) if isinstance(roles.get("headline", {}), dict) else {}
    supporting_role = roles.get("supporting_line", {}) if isinstance(roles.get("supporting_line", {}), dict) else {}
    body_role = roles.get("body", {}) if isinstance(roles.get("body", {}), dict) else {}
    metric_role = roles.get("metric", {}) if isinstance(roles.get("metric", {}), dict) else {}
    source_role = roles.get("source_label", {}) if isinstance(roles.get("source_label", {}), dict) else {}
    closing_role = roles.get("closing_action", {}) if isinstance(roles.get("closing_action", {}), dict) else {}
    layout_rules = editorial.get("layout", {}) if isinstance(editorial, dict) else {}
    headline_percent = int(layout_rules.get("headline_max_width_percent", 84)) if isinstance(layout_rules, dict) else 84
    headline_percent = int(headline_role.get("max_width_percent", headline_percent))
    headline_width = round(1080 * headline_percent / 100)
    title_px = role_size("headline", title_px)
    hook_px = role_size("closing_action", hook_px)
    body_px = role_size("body", body_px)
    label_px = role_size("source_label", label_px)
    metric_px = max(128, role_size("metric", metric_px))
    zones = layout_tokens.get("zones") if isinstance(layout_tokens.get("zones"), dict) else {}  # where text and cards may be, from the composition profile
    content_bottom = min(1500, max(960, int(zones.get("content_bottom_px", 1320))))
    minimum_fit = min(1.0, max(0.5, float(zones.get("minimum_fit_scale", 0.7))))
    css_theme = ";".join(f"--{key}:{value}" for key, value in theme.items()) + f";--content-bottom:{content_bottom}px;--safe-top:{safe_top}px;--safe-right:{safe_right}px;--safe-bottom:{safe_bottom}px;--safe-left:{safe_left}px;--font-display:'{display_font}',Arial,sans-serif;--font-body:'{body_font}',Arial,sans-serif;--font-headline:'{role_font('headline', display_font)}',Arial,sans-serif;--font-support:'{role_font('supporting_line', body_font)}',Arial,sans-serif;--font-label:'{role_font('source_label', body_font)}',Arial,sans-serif;--font-metric:'{role_font('metric', 'Menlo')}',monospace;--type-title:{title_px}px;--type-hook:{hook_px}px;--type-body:{body_px}px;--type-support:{role_size('supporting_line', body_px)}px;--type-label:{label_px}px;--type-metric:{metric_px}px;--headline-line-height:{headline_role.get('line_height', 1.08)};--support-line-height:{supporting_role.get('line_height', 1.2)};--body-line-height:{body_role.get('line_height', 1.3)};--source-line-height:{source_role.get('line_height', 1.1)};--headline-weight:{headline_role.get('weight', 750)};--body-weight:{body_role.get('weight', 450)};--headline-width:{headline_width}px;--metric-figure:{int(metric_tokens.get('figure_px', 300))}px;--metric-label:{int(metric_tokens.get('label_px', 56))}px;--metric-min-height:{int(metric_tokens.get('min_height_px', 760))}px;--metric-padding:{int(metric_tokens.get('padding_px', 96))}px;--metric-source:{int(metric_tokens.get('source_quote_px', 38))}px;--source-fade:{min(80, max(0, int(metric_tokens.get('source_quote_fade_percent', 40))))}%;--cta-detail-ratio:{min(0.8, max(0.4, float(closing_tokens.get('detail_ratio', 0.58))))};--cta-detail-opacity:{min(1.0, max(0.5, float(closing_tokens.get('detail_opacity', 0.82))))};--steps-left:{int(process_tokens.get('steps_left_px', 88))}px;--steps-width:{int(process_tokens.get('steps_width_px', 460))}px;--panel-width:{int(process_tokens.get('panel_width_px', 500))}px;--cta-size:{int(closing_tokens.get('call_to_action_px', 52))}px"
    css = f"""
:root{{{css_theme}}}
*{{box-sizing:border-box}}html,body{{margin:0;width:1080px;height:1920px;overflow:hidden;background:var(--background);color:var(--foreground);font-family:var(--font-body)}}
#root{{position:relative;width:1080px;height:1920px;overflow:hidden;background:var(--background)}}
.scene{{position:absolute;inset:0;width:1080px;height:1920px;overflow:hidden;opacity:0;background:var(--background)}}
.image-layer,.shade{{position:absolute;inset:0}}.scene-image{{width:100%;height:100%;object-fit:cover;transform-origin:center}}
.shade{{background:linear-gradient(180deg,rgba(7,22,17,.12) 0%,rgba(7,22,17,var(--scrim-mid,.24)) 32%,rgba(7,22,17,var(--scrim-end,.88)) 100%)}}
.content{{position:absolute;inset:0;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;padding:var(--safe-top) var(--safe-right) calc(1920px - var(--content-bottom)) var(--safe-left);gap:36px}}
.hero-image .content,.closing-frame .content,.evidence-card.no-metric .content{{justify-content:flex-end}}
.metric-highlight .content,.process-flow .content{{justify-content:center}}.eyebrow{{font-family:var(--font-label);font-size:var(--type-label);line-height:var(--source-line-height);font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--accent);margin:0 0 18px;min-height:0}}
.headline{{font-family:var(--font-headline);font-size:var(--type-title);line-height:var(--headline-line-height);letter-spacing:-.045em;font-weight:var(--headline-weight);max-width:min(904px,var(--headline-width));margin:0;text-wrap:balance;overflow-wrap:anywhere}}.headline.is-repeat{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}
.hero-image .headline,.closing-frame .headline{{font-size:var(--type-hook)}}.hero-image .headline,.closing-frame .headline,.evidence-card.no-metric .headline{{text-shadow:0 2px 22px rgba(0,0,0,.6),0 0 2px rgba(0,0,0,.5)}}
.body{{font-size:var(--type-body);line-height:var(--body-line-height);font-weight:var(--body-weight);color:var(--muted);max-width:850px;margin:0}}
.metric{{display:flex;flex-direction:column;justify-content:center;gap:40px;width:100%;min-height:var(--metric-min-height);padding:var(--metric-padding) 72px;border:1px solid color-mix(in srgb,var(--accent),transparent 36%);border-radius:36px;background:color-mix(in srgb,var(--panel),transparent 6%)}}
.metric strong{{font-family:var(--font-metric);font-size:max(var(--type-metric),var(--metric-figure));line-height:1;font-variant-numeric:tabular-nums;color:var(--accent)}}.metric-source{{font-size:var(--metric-source);line-height:1.3;color:color-mix(in srgb,var(--foreground),transparent var(--source-fade));margin:0;font-style:italic;border-top:2px solid color-mix(in srgb,var(--accent),transparent 60%);padding-top:28px}}.metric span{{font-size:max(var(--type-support),var(--metric-label));line-height:1.2;font-weight:650}}
.steps{{list-style:none;padding:0;margin:0;width:100%;display:grid;gap:20px}}.steps li{{display:flex;align-items:center;gap:22px;padding:24px 28px;border:1px solid color-mix(in srgb,var(--accent),transparent 50%);border-radius:24px;background:linear-gradient(135deg,color-mix(in srgb,var(--panel),transparent 2%),color-mix(in srgb,var(--background),transparent 4%));font-size:max(var(--type-label),var(--step-size,46px));line-height:1.16;font-weight:650;box-shadow:0 16px 48px rgba(0,0,0,.18)}}.steps b{{flex:0 0 auto;color:var(--accent);font-size:max(var(--type-label),38px);font-variant-numeric:tabular-nums}}
.process-flow.block-root-zone-cutaway-3d .content,.process-flow.block-process-line-3d .content{{justify-content:flex-start;padding-top:calc(var(--safe-top) + 24px)}}
.process-flow.block-root-zone-cutaway-3d .steps,.process-flow.block-process-line-3d .steps{{width:var(--steps-width);margin-top:20px;position:absolute;left:var(--steps-left);top:580px;height:calc(var(--content-bottom) - 600px);grid-auto-rows:minmax(0,1fr);gap:14px}}.process-flow.block-root-zone-cutaway-3d .steps li,.process-flow.block-process-line-3d .steps li{{padding:12px 24px;gap:18px}}
.process-flow.block-root-zone-cutaway-3d .body,.process-flow.block-process-line-3d .body{{display:none}}
.three-panel{{position:absolute;z-index:2;right:36px;top:580px;width:var(--panel-width);height:calc(var(--content-bottom) - 580px);overflow:hidden;border:1px solid color-mix(in srgb,var(--accent),transparent 65%);border-radius:36px;background:radial-gradient(ellipse at 42% 38%,rgba(72,117,78,.2),transparent 64%),linear-gradient(150deg,rgba(20,49,37,.18),rgba(6,22,17,.75));mask-image:linear-gradient(180deg,transparent 0%,black 6%,black 94%,transparent 100%)}}
.three-panel canvas{{width:100%;height:100%;display:block}}.three-label{{position:absolute;left:32px;bottom:76px;color:var(--accent);font-size:30px;font-weight:750;letter-spacing:.16em;text-transform:uppercase}}
blockquote{{border-left:10px solid var(--accent);padding:12px 0 12px 42px;margin:28px 0 0;font-size:42px;line-height:1.25;font-weight:600;max-width:880px}}
.cta{{display:inline-flex;flex-direction:column;gap:6px;align-self:flex-start;margin-top:20px;padding:22px 36px;border-radius:999px;background:var(--accent);color:#10131e;box-shadow:0 14px 40px rgba(0,0,0,.35)}}.cta b{{font-size:var(--cta-size);line-height:1.1;font-weight:800;letter-spacing:-.01em}}.cta small{{font-size:calc(var(--cta-size) * var(--cta-detail-ratio));font-weight:700;opacity:var(--cta-detail-opacity)}}
.progress{{position:absolute;left:88px;right:88px;bottom:78px;height:5px;background:rgba(255,255,255,.22);transform-origin:left}}.progress i{{display:block;width:100%;height:100%;background:var(--accent);transform:scaleX(0);transform-origin:left}}
.has-image:not(.hero-image):not(.closing-frame) .shade{{background:linear-gradient(90deg,rgba(7,22,17,.94),rgba(7,22,17,.72) 48%,rgba(7,22,17,.28))}}
.scene.evidence-card.no-metric.has-image .shade{{background:linear-gradient(180deg,rgba(7,22,17,.10) 0%,rgba(7,22,17,var(--scrim-mid,.20)) 40%,rgba(7,22,17,var(--scrim-end,.90)) 100%)}}
/* split-editorial: the photograph keeps the upper 56% of the frame untouched; the text sits on a solid panel below it. */
.split-editorial .image-layer{{bottom:auto;height:calc(var(--content-bottom) - 300px);overflow:hidden}}.scene.split-editorial.has-image .shade{{bottom:auto;height:calc(var(--content-bottom) - 300px);background:linear-gradient(180deg,rgba(7,22,17,.06),rgba(7,22,17,0) 55%)}}
.split-editorial .content{{top:calc(var(--content-bottom) - 300px);bottom:calc(1920px - var(--content-bottom));justify-content:center;padding-top:24px;padding-bottom:0;background:var(--background);border-top:6px solid var(--accent)}}
.split-editorial .body{{font-size:var(--type-body)}}
"""
    three_script = "".join(f'<script type="module" src="assets/{name}"></script>' for name in ("three-root-zone.js" if "root-zone-cutaway-3d" in graphics_used else "", "three-process-line.js" if "process-line-3d" in graphics_used else "") if name)
    # What does not fit between the top of its box and the end of the content zone is made smaller until it does. Offsets are measured, so that the entrance of a scene (a transform) does not count.
    fit_script = (
        "<script>(()=>{const fit=()=>document.querySelectorAll('.scene .content').forEach(box=>{"
        "const items=[...box.children].filter(e=>e.offsetHeight>1&&getComputedStyle(e).position!=='absolute');if(!items.length)return;"
        "const style=getComputedStyle(box),top=parseFloat(style.paddingTop),end=box.clientHeight-parseFloat(style.paddingBottom);"
        "const outside=()=>{const frame=box.getBoundingClientRect();return items.some(e=>{const moved=e.style.transform,shift=e.style.translate;e.style.transform='none';e.style.translate='none';const r=e.getBoundingClientRect();e.style.transform=moved;e.style.translate=shift;return r.top-frame.top-box.clientTop<top-1||r.bottom-frame.top-box.clientTop>end+1;});};"
        f"for(let scale=1;scale>={minimum_fit};scale-=0.03){{items.forEach(e=>e.style.zoom=scale);box.style.gap=(36*scale)+'px';if(!outside())break;}}"
        "box.dataset.fits=outside()?'no':'yes';});fit();document.fonts.ready.then(fit);})();</script>"
    )
    (root / "index.html").write_text(
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=1080,height=1920\"><title>Atom media composition</title>"
        f"<style>{''.join(font_faces)}{css}{premium_motion.CSS if kit else ''}</style><script src=\"assets/gsap.min.js\"></script></head><body>"
        f'<div id="root" data-hf-root data-composition-id="atom-newsletter-video" data-start="0" data-duration="{float(duration):.4f}" data-fps="30" data-width="1080" data-height="1920">'
        f'{"".join(scene_html)}</div><script>window.__timelines=window.__timelines||{{}};const tl=gsap.timeline({{paused:true}});{"".join(timeline_js)}window.__timelines["atom-newsletter-video"]=tl;tl.seek(0);</script>{fit_script}{three_script}</body></html>',
        encoding="utf-8",
    )
    return root


def _run(command: list[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        environment = dict(os.environ)
        environment["HYPERFRAMES_NO_TELEMETRY"] = "1"
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout, env=environment)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HyperFramesRenderError(f"Could not run {Path(command[0]).name}: {error}") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-3000:]
        raise HyperFramesRenderError(f"{Path(command[0]).name} failed: {detail or 'no diagnostic output'}")
    return result


def _probe(path: Path) -> dict[str, Any]:
    result = _run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path)], path.parent, 120)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise HyperFramesRenderError("ffprobe returned invalid JSON for the HyperFrames MP4") from error


def render_hyperframes(bundle_dir: Path, output_path: Path, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Lint and render a quality-approved Atom bundle with CPU browser and encoding paths."""
    requirements = hyperframes_requirements()
    missing = [name for name, ready in requirements.items() if not ready]
    if missing:
        raise HyperFramesRenderError("Missing HyperFrames render requirements: " + ", ".join(missing) + ". Run `cd hyperframes && npm ci && npx hyperframes browser ensure`; install FFmpeg if it is missing.")
    bundle = bundle_dir.expanduser().resolve()
    output = output_path.expanduser().resolve()
    if output.suffix.lower() != ".mp4":
        raise HyperFramesRenderError("LinkedIn render output must use the .mp4 extension")
    project_dir = build_hyperframes_project(bundle)
    executable = hyperframes_executable()
    assert executable is not None
    _run([executable, "lint", str(project_dir), "--json"], project_dir, 120)
    if progress:
        progress("Rendering with HyperFrames on the local CPU")
    output.parent.mkdir(parents=True, exist_ok=True)
    scene = _read_json(bundle / "scene.json")
    duration = float(scene["target_duration_seconds"])
    started = time.monotonic()
    command = [executable, "render", "-o", str(output), "--no-browser-gpu"]
    result = _run(command, project_dir, max(300, int(duration * 12)))
    metadata = _probe(output)
    stream = next((item for item in metadata.get("streams", []) if item.get("codec_type") == "video"), None)
    actual_duration = float(metadata.get("format", {}).get("duration", 0))
    try:
        frames = int(stream.get("nb_read_frames", 0)) if stream else 0
    except (TypeError, ValueError):
        frames = 0
    expected_frames = round(duration * 30)
    if (not stream or stream.get("codec_name") != "h264" or stream.get("width") != 1080 or stream.get("height") != 1920
            or frames != expected_frames or abs(actual_duration - duration) > 2 / 30):
        raise HyperFramesRenderError("ffprobe could not validate the HyperFrames H.264 video, frame count, dimensions, and duration")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    return {
        "path": str(output), "bytes": output.stat().st_size, "sha256": digest,
        "codec": "h264", "container": "mp4", "width": 1080, "height": 1920, "fps": 30,
        "frames": frames, "duration_seconds": round(actual_duration, 3),
        "render_elapsed_ms": round((time.monotonic() - started) * 1000), "engine": "hyperframes",
        "hyperframes_output": result.stdout.strip()[-1000:],
    }


def render_hyperframes_stills(bundle_dir: Path, frames: list[tuple[int, Path]]) -> None:
    """Capture deterministic review stills through HyperFrames' snapshot command."""
    project_dir = build_hyperframes_project(bundle_dir)
    if not frames:
        raise HyperFramesRenderError("At least one HyperFrames review frame is required")
    outputs = [(max(0, int(frame)) / 30, output.expanduser().resolve()) for frame, output in frames]
    for _, output in outputs:
        output.parent.mkdir(parents=True, exist_ok=True)
    executable = hyperframes_executable()
    if not executable:
        raise HyperFramesRenderError("The pinned HyperFrames CLI is required for review frames")
    with tempfile.TemporaryDirectory(prefix="atom-hyperframes-snapshot-") as temporary:
        command = [executable, "snapshot", str(project_dir), "--at", ",".join(f"{seconds:.6f}" for seconds, _ in outputs),
                   "--no-end", "--no-browser-gpu", "--output-dir", temporary, "--json"]
        result = _run(command, project_dir, 300)
        try:
            report = json.loads(result.stdout)
            captured = report.get("frames", [])
        except json.JSONDecodeError as error:
            raise HyperFramesRenderError("HyperFrames snapshot returned invalid JSON") from error
        if not report.get("ok") or len(captured) != len(outputs):
            raise HyperFramesRenderError("HyperFrames snapshot did not capture every requested review frame")
        for item, (_, output) in zip(captured, outputs):
            source = Path(str(item.get("path", "")))
            if not source.is_file() or source.stat().st_size == 0:
                raise HyperFramesRenderError("HyperFrames snapshot returned a missing or empty frame")
            shutil.copy2(source, output)


def render_hyperframes_still(bundle_dir: Path, frame: int, output_path: Path) -> None:
    """Capture one deterministic review still using the same composition project."""
    render_hyperframes_stills(bundle_dir, [(frame, output_path)])
