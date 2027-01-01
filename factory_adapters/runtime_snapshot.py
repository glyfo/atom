"""The configuration that a Run started with, kept beside its records and never rewritten.

`definition_digest` of the Run record says which definitions were used, and not which code, which agent or which settings ran them. This snapshot says that. It is a sidecar
(`records/<run>/runtime.json`), because the Run schema of AI Factory has no field for it. Its digest covers `configuration` only, so that two Runs with the same configuration have the
same digest; `observed` holds what is worth knowing but does not stop a Run (the version of an agent CLI, which updates itself)."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

from factory_core.safety import create_text_exclusive, read_json_object, validate_identifier

SCHEMA = "atom.runtime-snapshot/1"
FILE_NAME = "runtime.json"
NOT_CODE = ("tests",)
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE|SIGNATURE)", re.I)


class RuntimeChangedError(RuntimeError):
    """The effective configuration differs from the one the Run started with. Configurations are never mixed in one Run."""


def digest_of(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def without_secrets(values: Mapping[str, str]) -> dict[str, str]:
    """The settings without what must not be written down: the value of a secret, and the user, query and fragment of a URL (a signed URL carries its key there)."""
    clean: dict[str, str] = {}
    for name, value in values.items():
        text = str(value)
        if SECRET_NAME.search(name):
            text = "redacted"
        elif "://" in text:
            try:
                parts = urlsplit(text)
                text = urlunsplit((parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", ""))
            except ValueError:
                text = "redacted"
        clean[name] = text
    return clean


def code_digest(repository: Path, definitions: Path, kits: tuple[Path, ...] = ()) -> str:
    """One digest of the programs of the runtime (its Python packages) and of every file of the set of definitions, which the definition digest does not cover: the code of the Skills."""
    found: list[tuple[str, Path]] = [(f"runtime/{path.name}", path) for path in repository.glob("*.py")]
    for package in repository.iterdir():
        if package.name not in NOT_CODE and (package / "__init__.py").is_file():
            found += [(f"runtime/{path.relative_to(repository).as_posix()}", path) for path in package.rglob("*.py")]
    for label, root in [("definitions", definitions), *((f"kit/{kit.name}", kit) for kit in kits)]:
        for path in root.rglob("*"):
            relative = path.relative_to(root)
            if path.is_file() and path.suffix != ".pyc" and not any(part in ("__pycache__", "node_modules") or part.startswith(".") for part in relative.parts):
                found.append((f"{label}/{relative.as_posix()}", path))
    total = hashlib.sha256()
    for name, path in sorted(found):
        total.update(f"{name}\0{hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode("utf-8"))
    return total.hexdigest()


def _path(records_root: Path, run_id: str) -> Path:
    return records_root / validate_identifier(run_id, "Run id") / FILE_NAME


def read(records_root: Path, run_id: str) -> dict[str, Any] | None:
    path = _path(records_root, run_id)
    if not path.is_file():
        return None
    body = read_json_object(path, "Runtime snapshot")
    if body.get("digest") != digest_of(body.get("configuration")):
        raise RuntimeChangedError(f"The runtime snapshot of Run '{run_id}' was altered: its digest does not match its content")
    return body


def differences(before: object, after: object, where: str = "") -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        return [item for key in sorted(set(before) | set(after)) for item in differences(before.get(key), after.get(key), f"{where}.{key}" if where else str(key))]
    return [] if before == after else [f"{where}: {before!r} -> {after!r}"]


def check(records_root: Path, run_id: str, status: str, configuration: Mapping[str, Any], observed: Mapping[str, Any]) -> None:
    """Record the configuration of a Run that is starting, or refuse to continue a Run whose configuration changed.

    A Run that had already started without a snapshot (made before Atom kept them) goes on without one: what it started with is not known, and it is not made up."""
    saved = read(records_root, run_id)
    if saved is None:
        if status == "requested":
            body = {"schema": SCHEMA, "run": run_id, "digest": digest_of(configuration), "configuration": configuration, "observed": observed}
            create_text_exclusive(_path(records_root, run_id), json.dumps(body, indent=2, sort_keys=True) + "\n")
        return
    changed = differences(saved["configuration"], json.loads(json.dumps(configuration)))
    if changed:
        raise RuntimeChangedError(
            f"The configuration changed since Run '{run_id}' started, and it does not continue: " + "; ".join(changed)
            + ". Restore that configuration (the same Atom version and settings) to resume it, or start a new production.")
