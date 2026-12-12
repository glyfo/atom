"""Which Stage can run next. Order follows from the Artifacts each Stage needs, never from a list of edges."""

from __future__ import annotations

from .definitions import Snapshot


def producers(snapshot: Snapshot) -> dict[str, str]:
    """Map each Artifact type produced inside the Line to the Stage that produces it."""
    return {artifact: stage_id for stage_id in snapshot.line.stages for artifact in snapshot.stages[stage_id].outputs}


def provider_of(snapshot: Snapshot, artifact: str) -> str | None:
    """The Stage that provides an Artifact to the Line, or None when the Line itself receives it."""
    return producers(snapshot).get(artifact)


def ready(snapshot: Snapshot, done: set[str]) -> list[str]:
    """Stages that are not done and whose inputs are all provided, in Line order."""
    origin = producers(snapshot)
    result = []
    for stage_id in snapshot.line.stages:
        if stage_id in done:
            continue
        if all(artifact in snapshot.line.inputs or origin.get(artifact) in done for artifact in snapshot.stages[stage_id].inputs):
            result.append(stage_id)
    return result


def downstream(snapshot: Snapshot, stage_id: str) -> list[str]:
    """Every Stage that depends on the Stage directly or through other Stages, in Line order."""
    origin = producers(snapshot)
    affected: set[str] = {stage_id}
    changed = True
    while changed:
        changed = False
        for candidate in snapshot.line.stages:
            if candidate not in affected and any(origin.get(artifact) in affected for artifact in snapshot.stages[candidate].inputs):
                affected.add(candidate)
                changed = True
    return [item for item in snapshot.line.stages if item in affected and item != stage_id]
