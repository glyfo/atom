"""Load the handler of a Skill from its folder, as a module, so that a test can call `handle(request, workspace)`."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
SETS = (ROOT / "definitions", ROOT / "definitions-short-video")
_cache: dict[str, ModuleType] = {}


def skill(skill_id: str) -> ModuleType:
    if skill_id not in _cache:
        for definitions in SETS:
            path = next(iter((definitions / "skills").glob(f"*/{skill_id}/run.py")), None)
            if path is not None:
                spec = importlib.util.spec_from_file_location("skill_" + skill_id.replace(".", "_"), path)
                module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
                spec.loader.exec_module(module)  # type: ignore[union-attr]
                _cache[skill_id] = module
                break
        else:
            raise KeyError(f"no Skill '{skill_id}' in the definitions")
    return _cache[skill_id]
