"""Animation of the opening and closing pictures: a camera move recorded in the asset plan and drawn by the render.

A probe of the Atom Server's image_to_video (Wan 2.1 VACE 1.3B, 480x720, 33 frames at 16 fps) took about 350 s for a 2 s clip, and the clip
did not stay faithful to the still (the desk and books were lost). The method that is used is therefore a camera move planned here and
drawn by HyperFrames on the original still; it costs no GPU time and cannot fail the Line: when planning fails the scene keeps the still.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

ANIMATED_SCENES = ("hook", "cta")
METHOD = "camera-push"
STILL = "still"

# from/to scale, and the drift in percent of the picture (x, y). The hook pushes in and drifts up; the closing frame settles back.
CAMERAS: dict[str, dict[str, float]] = {
    "hook": {"scale_from": 1.08, "scale_to": 1.26, "x_from": -1.5, "x_to": 1.5, "y_from": 1.0, "y_to": -1.5},
    "cta": {"scale_from": 1.24, "scale_to": 1.08, "x_from": 1.0, "x_to": -1.0, "y_from": -1.0, "y_to": 0.5},
}

Animator = Callable[[str, Path, float], dict[str, Any]]


def plan_camera(scene_id: str, still: Path, seconds: float) -> dict[str, Any]:
    """The default animator: the camera move of the scene, checked against the picture it moves over."""
    if not still.is_file():
        raise FileNotFoundError(f"no still to animate: {still}")
    if not seconds > 0:
        raise ValueError(f"scene {scene_id} has no duration")
    return {"camera": dict(CAMERAS[scene_id]), "ease": "power1.inOut"}


def animate(scene_id: str, still: Path, seconds: float, animator: Animator | None = None) -> dict[str, Any]:
    """The animation record of one scene. Never raises: a failed animation is a record that says `still` and why."""
    started = time.monotonic()
    try:
        made = (animator or plan_camera)(scene_id, still, seconds)
        return {"method": METHOD, "path": None, "seconds": round(float(seconds), 3), **made, "elapsed_ms": round((time.monotonic() - started) * 1000)}
    except Exception as error:  # noqa: BLE001 - the animation is an improvement, never a reason to fail the Line
        return {"method": STILL, "path": None, "seconds": round(float(seconds), 3), "elapsed_ms": round((time.monotonic() - started) * 1000),
                "failed": f"{type(error).__name__}: {error}"[:300]}


def scene_seconds(project: Path, scene_id: str) -> float:
    """How long the scene lasts: the scene plan says it (the voice gave it its time)."""
    try:
        plan = json.loads((project / "scene-plan.json").read_text(encoding="utf-8"))
        for scene in plan.get("scenes", []):
            if isinstance(scene, dict) and str(scene.get("scene_id")) == scene_id:
                return float(scene.get("duration_seconds") or 0)
    except (OSError, ValueError):
        pass
    return 0.0


def animate_assets(project: Path, plan: dict[str, Any], trace_events: list[dict[str, Any]], write: Callable[[], None], animator: Animator | None = None) -> None:
    """Animate the `hook` and `cta` assets of the plan in place; `write` saves the plan and the trace after each one."""
    for record in plan.get("assets", []):
        scene_id = str(record.get("scene_id")) if isinstance(record, dict) else ""
        if scene_id not in ANIMATED_SCENES or not record.get("path") or (record.get("reused") and record.get("animation")):  # a picture that was kept keeps its camera move
            continue
        still = project / str(record["path"])
        animation = animate(scene_id, still, scene_seconds(project, scene_id) or (3.0 if scene_id == "hook" else 6.0), animator)
        animation["path"] = record["path"]  # the picture that moves: the camera is drawn over the still, there is no other file
        record["animation"] = animation
        attributes: dict[str, Any] = {"scene": scene_id, "method": animation["method"], "elapsed_ms": animation["elapsed_ms"], "seconds": animation["seconds"]}
        if animation.get("failed"):
            attributes["failed"] = animation["failed"]
        trace_events.append({"name": "image.animation", "attributes": attributes})
        write()


def camera_of(asset_plan: dict[str, Any], scene_id: str) -> dict[str, float] | None:
    """The camera move that the render draws for a scene, or None when the scene keeps the usual one."""
    if scene_id not in ANIMATED_SCENES:
        return None
    for record in asset_plan.get("assets", []):
        if isinstance(record, dict) and record.get("scene_id") == scene_id:
            animation = record.get("animation")
            camera = animation.get("camera") if isinstance(animation, dict) and animation.get("method") == METHOD else None
            if isinstance(camera, dict) and all(isinstance(camera.get(key), (int, float)) for key in CAMERAS[scene_id]):
                return {key: float(camera[key]) for key in CAMERAS[scene_id]}
    return None
