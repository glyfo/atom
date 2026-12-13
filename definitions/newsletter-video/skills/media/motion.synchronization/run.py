"""Align motion with narration and music."""

from __future__ import annotations

from atom_skill import local, serve
from atom_skill.media import motion_technique

handle = motion_technique("motion.synchronization")


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
