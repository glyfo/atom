"""Render a composed project: here, or on the GPU of an Atom Server when a scene needs WebGL."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import time

from atom_media.errors import MediaError
from atom_media.project import read_json
from atom_media.tools import ffmpeg
from atom_media.renderer import RenderError, render


def needs_gpu(project: Path) -> bool:
    """Whether the plan has a scene that only a GPU can draw (a WebGL graphic), which this machine's renderer cannot."""
    plan = project / "scene-plan.json"
    if not plan.is_file():
        return False
    return any(isinstance(item, dict) and (item.get("render_requirements") or {}).get("webgl") is True for item in read_json(plan).get("scenes", []))  # type: ignore[union-attr]


def _render_limit_ms(quality: str) -> int | None:
    """How long a render of this quality may take on the node, from the settings of the set of definitions (`ATOM_RENDER_MAX_SECONDS_DRAFT`, `..._HIGH` in its environment.json); none when it says nothing."""
    try:
        seconds = float(os.environ.get(f"ATOM_RENDER_MAX_SECONDS_{quality.upper()}", "0"))
    except ValueError:
        return None
    return int(seconds * 1000) if seconds > 0 else None


def _render_workers() -> int | None:
    """How many browser pages capture frames at once on the node, from the settings of the set of definitions (`ATOM_RENDER_WORKERS`); none when it says nothing (the server then uses one)."""
    try:
        workers = int(os.environ.get("ATOM_RENDER_WORKERS", "0"))
    except ValueError:
        return None
    return workers if workers > 1 else None


def render_project(project: Path, output: Path, quality: str = "high", provider: str | None = None, fps: int = 30) -> dict[str, object]:
    """Render the project here, or on the GPU of the Atom Server when a scene needs WebGL. A preview asks for `draft` quality; the server takes `draft`, `standard` or `high`."""
    # The renderer builds `hyperframes-project/` from the project. One that an earlier render left in the Artifact holds links to the same files,
    # and the build refuses to copy a file onto itself. It is a product of the render, so it goes.
    shutil.rmtree(project / "hyperframes-project", ignore_errors=True)
    # The provider is chosen by what the scenes need, and a person can ask for the GPU of the node for any video (ATOM_RENDER_PROVIDER=remote.gpu).
    requested = provider or os.environ.get("ATOM_RENDER_PROVIDER") or None
    if requested not in (None, "local.cpu", "remote.gpu"):
        raise MediaError(f"The render provider '{requested}' is not known: use local.cpu or remote.gpu")
    started = time.monotonic()
    info: dict[str, object] = {"quality": quality, "fps": fps, "needs_gpu": needs_gpu(project)}
    if info["needs_gpu"] or requested == "remote.gpu":
        from atom_capabilities.atom_server import AtomClientError, remote_hyperframes_render
        from atom_media.hyperframes import HyperFramesRenderError, build_hyperframes_project

        info["reason"] = "a scene draws WebGL" if info["needs_gpu"] else "requested"
        try:
            workers = _render_workers()
            limit = _render_limit_ms(quality)  # a render that hangs on the node is failed after this, not after the 4 hours that a client waits by default
            result = remote_hyperframes_render(build_hyperframes_project(project), output, "remote.gpu", fps=fps, quality=quality, **({"max_render_ms": limit} if limit else {}), **({"workers": workers} if workers else {}))
        except (AtomClientError, HyperFramesRenderError) as error:
            raise MediaError(f"a scene needs the GPU of an Atom Server to be drawn, and the render failed: {error}") from error
        info.update({"provider": "remote.gpu", "render_elapsed_ms": result.get("render_elapsed_ms")})
        try:
            transfer = json.loads(Path(str(result["manifest"])).read_text(encoding="utf-8")).get("transfer", {})
        except (OSError, ValueError, KeyError):
            transfer = {}
        info.update({"project_bytes": transfer.get("project_bytes"), "video_bytes": transfer.get("video_bytes")})
        execution = result.get("execution") if isinstance(result.get("execution"), dict) else {}
        info["gpu"] = {key: execution[key] for key in ("backend", "gpu", "browser_gpu", "browser_renderer", "peak_utilization_gpu_percent", "peak_memory_used_mb") if key in execution}
        metrics = execution.get("gpu_metrics") if isinstance(execution.get("gpu_metrics"), dict) else {}  # how the GPU was while it drew (server 0.6.5): temperature, clock, power, slowdowns
        info["gpu"].update({key: metrics[key] for key in ("peak_temperature_c", "mean_sm_clock_mhz", "max_sm_clock_mhz", "max_power_w", "throttle_reasons_seen") if metrics.get(key) is not None})
    else:
        info.update({"provider": "local.cpu", "reason": "no scene needs the GPU"})
        try:
            render(project, output, "linkedin")
        except RenderError as error:
            raise MediaError(str(error)) from error
    info["elapsed_ms"] = round((time.monotonic() - started) * 1000)
    info["video_bytes"] = info.get("video_bytes") or (output.stat().st_size if output.is_file() else None)
    return info


def stills_of(project: Path, video: Path, folder: Path) -> list[dict[str, object]]:
    """One still at the middle of every scene of the timeline."""
    folder.mkdir(parents=True, exist_ok=True)
    elapsed, records = 0.0, []
    for index, scene in enumerate(read_json(project / "scene.json")["scenes"], 1):  # type: ignore[union-attr]
        middle = elapsed + float(scene["duration_seconds"]) / 2
        target = folder / f"scene-{index:02d}-{scene['id']}.png"
        ffmpeg("-ss", f"{middle:.3f}", "-i", str(video), "-frames:v", "1", str(target))
        records.append({"scene_id": scene["id"], "path": target.name, "seconds": round(middle, 3)})
        elapsed += float(scene["duration_seconds"])
    return records
