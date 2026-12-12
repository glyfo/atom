"""Guards shared by the runtime: typed record errors, identifier validation and atomic writes."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile

IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _umask() -> int:
    current = os.umask(0)
    os.umask(current)
    return current


class CorruptRecordError(RuntimeError):
    """A stored record exists and cannot be trusted. It is never read as empty."""


class InvalidIdentifierError(ValueError):
    """An identifier that becomes part of a path is not a plain name."""


def validate_identifier(value: object, kind: str) -> str:
    """Return the identifier when it is safe to use as one path segment, and raise otherwise."""
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value) or ".." in value:
        raise InvalidIdentifierError(f"Invalid {kind}: {value!r}")
    return value


def _write_temporary(path: Path, text: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o666 & ~_umask())
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return temporary


def write_text_atomic(path: Path, text: str) -> None:
    """Write a file so that a reader sees the old content or the new content and never a mix.

    The temporary file has a unique name in the same directory, so concurrent writers do not collide.
    """
    temporary = _write_temporary(path, text)
    try:
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def create_text_exclusive(path: Path, text: str) -> None:
    """Create a file that must not exist yet, atomically. Raises FileExistsError when it does, and never overwrites."""
    temporary = _write_temporary(path, text)
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise
        except OSError:
            _create_without_links(Path(temporary), path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _create_without_links(source: Path, path: Path) -> None:
    """For a volume that has no hard links: still exclusive, but the content is copied after the name is taken."""
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666 & ~_umask())
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(source.read_bytes())
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def read_json_object(path: Path, what: str) -> dict[str, object]:
    """Read a JSON object. A missing file raises FileNotFoundError, and a damaged one raises CorruptRecordError."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise
    except (OSError, UnicodeDecodeError) as error:
        raise CorruptRecordError(f"Cannot read {what} at {path}: {error}") from error
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise CorruptRecordError(f"{what} at {path} is not valid JSON: {error}") from error
    if not isinstance(value, dict):
        raise CorruptRecordError(f"{what} at {path} is not a JSON object")
    return value
