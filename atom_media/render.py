"""Render a composed project: here, or on the GPU of an Atom Server when a scene needs WebGL."""

from __future__ import annotations

from pathlib import Path
import shutil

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


def render_project(project: Path, output: Path, quality: str = "high") -> None:
    """Render the project here, or on the GPU of the Atom Server when a scene needs WebGL. A preview asks for `draft` quality; the server takes `draft`, `standard` or `high`."""
    # The renderer builds `hyperframes-project/` from the project. One that an earlier render left in the Artifact holds links to the same files,
    # and the build refuses to copy a file onto itself. It is a product of the render, so it goes.
    shutil.rmtree(project / "hyperframes-project", ignore_errors=True)
    if needs_gpu(project):
        from atom_capabilities.atom_server import AtomClientError, remote_hyperframes_render
        from atom_media.hyperframes import HyperFramesRenderError, build_hyperframes_project

        try:
            remote_hyperframes_render(build_hyperframes_project(project), output, "remote.gpu", fps=30, quality=quality)
        except (AtomClientError, HyperFramesRenderError) as error:
            raise MediaError(f"a scene needs the GPU of an Atom Server to be drawn, and the render failed: {error}") from error
        return
    try:
        render(project, output, "linkedin")
    except RenderError as error:
        raise MediaError(str(error)) from error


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
