"""The kits a set of definitions uses: code kept outside both the set and Atom, named with its version in `requires.json`."""

from __future__ import annotations

import json
import os
from pathlib import Path

from factory_core.definitions import validate_identifier


class KitError(ValueError):
    """A kit a set of definitions asks for is not there, or is not the version it asks for."""


def required_kits(definitions: Path) -> tuple[Path, ...]:
    """The folders of the kits, each found next to the set of definitions or in `ATOM_KITS`."""
    file = definitions / "requires.json"
    if not file.is_file():
        return ()
    asked = json.loads(file.read_text(encoding="utf-8")).get("kits", {})
    home = Path(os.environ.get("ATOM_KITS") or definitions.resolve().parent)
    found = []
    for name, version in sorted(asked.items()):
        folder = (home / validate_identifier(name, "Kit name")).resolve()
        if not (folder / "VERSION").is_file():
            raise KitError(f"The kit '{name}' {version} is not in {home}")
        installed = (folder / "VERSION").read_text(encoding="utf-8").strip()
        if installed != version:
            raise KitError(f"The kit '{name}' in {home} is {installed}, and these definitions ask for {version}")
        found.append(folder)
    return tuple(found)
