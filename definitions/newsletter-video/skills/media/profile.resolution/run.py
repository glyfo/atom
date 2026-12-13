"""Merge the brand, composition, format and quality profiles into the one profile a production uses."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from atom_media.tools import json_object
from atom_skill import AtomSkillError
from atom_skill import input_path
from atom_skill import local, serve
from atom_skill import verdict
from atom_media.profiles import MediaProfileError
from atom_media.profiles import resolve_media_profile


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    """Check that four profiles fit together and write the one profile that the production follows.

    The resolved profile also carries `render_style`, the effective style that the renderer reads, so that a Skill that needs it
    can rebuild it from this one Artifact.
    """
    brand = input_path(request, "brand-profile")
    paths = {name: input_path(request, f"{name}-profile") for name in ("composition", "format", "quality")}
    ids = {name: str(json_object(path).get("id", "")) for name, path in paths.items()}
    if any(isinstance(item, dict) and item.get("file") for item in (json_object(brand).get("typography", {}) or {}).get("fonts", {}).values()):  # type: ignore[union-attr]
        raise AtomSkillError("a brand profile with font files needs a directory Artifact, which this Skill does not read yet; name installed font families instead")
    output = workspace / "profile"
    try:
        _resolved, style = resolve_media_profile(brand, ids["composition"], ids["format"], ids["quality"], output, composition_path=paths["composition"], format_path=paths["format"], quality_path=paths["quality"])
    except MediaProfileError as error:
        raise AtomSkillError(str(error)) from error
    document = json.loads((output / "resolved-media-profile.json").read_text(encoding="utf-8"))
    document["render_style"] = style
    (workspace / "resolved-media-profile.json").write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"outputs": {"resolved-media-profile": "resolved-media-profile.json"}, "verdicts": {"profiles-compatible": verdict(True, f"{ids['composition']}, {ids['format']}, {ids['quality']}")}}


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
