"""Compose the project of a video from its storyboard, with the legacy composer."""

from __future__ import annotations

import argparse

from atom_media.errors import MediaError
from atom_media.project import Scratch


def compose_project(project: Scratch, *, duration: int, pattern: str, with_plan: bool) -> None:
    """Write the scene project (`scene.json`, `index.html`, `manifest.json`) from `storyboard.json` and `source.md` in the scratch project."""
    from atom_capabilities.atom_server import AtomClientError
    from atom_media.composition import compose_newsletter_project

    arguments = argparse.Namespace(
        output_dir=project.root, pattern=pattern, style=project.path("render-style.json"), newsletter=None, storyboard=project.path("storyboard.json"), source=project.path("source.md"),
        duration=duration, source_url=None, scene_plan=project.path("scene-plan.json") if with_plan else None, audience="", tone="", model=None, name=None, factory_stage=None,
    )
    try:
        compose_newsletter_project(arguments, None)
    except AtomClientError as error:
        raise MediaError(str(error)) from error
