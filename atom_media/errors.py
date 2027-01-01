from __future__ import annotations

from atom_skill.errors import AtomSkillError


class MediaError(AtomSkillError):
    """A media operation failed. The message says why, for a person."""
