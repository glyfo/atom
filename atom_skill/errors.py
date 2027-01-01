"""The error of a Skill. It belongs to Atom: a library that a Factory brings derives its own errors from it, and one `except` covers both."""

from __future__ import annotations


class AtomSkillError(RuntimeError):
    """A Skill could not do its work. The message says why, for a person."""
