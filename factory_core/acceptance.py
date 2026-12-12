"""What a consumer checks before it takes an Artifact instance as an input (OPS-009)."""

from __future__ import annotations

from .definitions import ArtifactDefinition
from .ports import ArtifactRef, ArtifactStore


def _version(text: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in text.split("."))
    return major, minor, patch


def input_problems(ref: ArtifactRef, wanted: ArtifactDefinition, store: ArtifactStore) -> list[str]:
    """Return why the instance cannot be used, or an empty list. Declared validation is never trusted alone: the digest is verified."""
    problems = []
    if ref.type != wanted.id:
        problems.append(f"the instance is a '{ref.type}' and the Stage needs a '{wanted.id}'")
        return problems
    have, need = _version(ref.type_version), _version(wanted.version)
    if have[0] != need[0] or have < need:
        problems.append(f"contract version {ref.type_version} does not satisfy {wanted.version}: the major version must be equal and the version not older")
    if ref.validation != "passed":
        problems.append(f"the instance validation is '{ref.validation}'")
    if not store.verify(ref):
        problems.append("the stored content does not match its digest")
    return problems
