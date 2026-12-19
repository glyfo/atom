"""Take a still of a video."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.packaging import MediaPackageError
from atom_media.packaging import generate_thumbnail


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    try:
        result = generate_thumbnail(input_path(request, "captioned-video"), workspace / "thumbnail.png", timestamp_seconds=1.0)
    except MediaPackageError as error:
        raise AtomSkillError(str(error)) from error
    png = (workspace / "thumbnail.png").read_bytes()
    return {"outputs": {"thumbnail": "thumbnail.png"}, "verdicts": {"still-exists": verdict(png[:8] == b"\x89PNG\r\n\x1a\n" and int(result.get("bytes", 0)) > 0, f"{result.get('bytes')} bytes")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
