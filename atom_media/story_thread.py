"""The story thread of a video: one object that the viewer follows from the failure in the first second to the approval at the end.

The blueprint declares it (`thread`) and the finishing draws it. It is an illustration: its two values are examples, never facts of the source.
"""

from __future__ import annotations

from typing import Any, Sequence

STATES = ("flawed", "checking", "approved")
LIMITS = {"label": 28, "right": 24, "wrong": 24}


def problems(thread: Any, scene_ids: Sequence[str] | None = None) -> list[str]:
    """What keeps a thread from being drawn, one line each. No lines: it can be drawn."""
    if not isinstance(thread, dict):
        return ["thread must be an object"]
    found = []
    for key, limit in LIMITS.items():
        value = thread.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            found.append(f"thread.{key} must be a text of at most {limit} characters")
    if thread.get("right") == thread.get("wrong"):
        found.append("thread.right and thread.wrong must differ")
    states = thread.get("states")
    if not isinstance(states, dict) or any(value not in STATES for value in states.values()):
        return [*found, f"thread.states must give each scene one of: {', '.join(STATES)}"]
    if states.get("hook") != "flawed":
        found.append("the hook must show the failure: thread.states.hook is 'flawed'")
    if states.get("cta") != "approved":
        found.append("the video ends solved: thread.states.cta is 'approved'")
    if scene_ids is not None:
        missing = [item for item in scene_ids if item not in states]
        if missing:
            found.append("thread.states is missing: " + ", ".join(missing))
    return found
