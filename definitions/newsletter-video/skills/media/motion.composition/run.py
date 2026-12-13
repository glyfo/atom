"""Compose layers of motion on a timeline."""

from __future__ import annotations

from atom_skill import local, serve
from atom_skill.media import motion_technique

handle = motion_technique("motion.composition")


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
