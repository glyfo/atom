"""What a kit or a Factory outside this repository may import from Atom. Anything else of Atom is internal and may change without notice."""

from __future__ import annotations

ALLOWED = (
    "atom_skill",  # how a Skill with code is served and what it returns
    "atom_capabilities.atom_server",  # the client of the GPU node
    "atom_capabilities.providers",
    "media_motion",  # shared with the server until the server leaves
)
