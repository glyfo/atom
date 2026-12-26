"""Each set of definitions works from a copy outside this repository, as a Factory of another repository would.

Every Line and recipe loads, every Skill with code imports, and the Brand Factory, which needs no model and no GPU, produces. It does not show that the video Factories produce from outside.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from factory_adapters.produce import Workbench
from factory_core.definitions import load_definitions
from factory_core.recipe import load_recipe

ROOT = Path(__file__).resolve().parents[1]
SETS = sorted(path.name for path in (ROOT / "definitions").iterdir() if (path / "factories").is_dir())
IMPORT = "import importlib.util, sys; spec = importlib.util.spec_from_file_location('skill', sys.argv[1]); spec.loader.exec_module(importlib.util.module_from_spec(spec))"


class DefinitionsOutsideTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name).resolve()

    def copy(self, name: str) -> Path:
        return Path(shutil.copytree(ROOT / "definitions" / name, self.folder / name, ignore=shutil.ignore_patterns("__pycache__")))

    def test_every_line_and_recipe_loads_from_a_copy(self) -> None:
        for name in SETS:
            with self.subTest(set=name):
                copy = self.copy(name)
                self.assertEqual([], [str(path) for path in copy.rglob("*") if path.is_symlink()], "a link would not travel with the set")
                lines = sorted(copy.glob("factories/*/lines/*.yaml"))
                self.assertTrue(lines)
                for line in lines:
                    snapshot = load_definitions(copy, line.parts[-3], line.stem)
                    self.assertTrue(all(skill.directory.resolve().is_relative_to(copy) for skill in snapshot.skills.values()))
                for recipe in copy.glob("factories/*/recipes/*.yaml"):
                    load_recipe(recipe)

    def test_every_skill_with_code_imports_from_a_copy(self) -> None:
        # the copy is the working directory, and Atom is found only as an installed package is: through PYTHONPATH
        environment = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
        for name in SETS:
            for code in sorted(self.copy(name).glob("skills/*/*/run.py")):
                with self.subTest(set=name, skill=code.parent.name):
                    result = subprocess.run([sys.executable, "-c", IMPORT, str(code)], cwd=self.folder, env=environment, capture_output=True, text=True, timeout=120)
                    self.assertEqual(0, result.returncode, result.stderr[-800:])

    def test_the_brand_factory_produces_from_a_copy(self) -> None:
        source = self.folder / "source"
        source.mkdir()
        (source / "logo.svg").write_text('<svg><rect fill="#10131E"/><path stroke="#F7F0E4"/><circle fill="#FF7757"/></svg>', encoding="utf-8")
        (source / "Sans.ttf").write_bytes(b"not a real font")
        (source / "Sans.ttf.license").write_text("SIL Open Font License", encoding="utf-8")
        brief = {"brand": {"id": "sample", "name": "Sample"}, "typography": {"sans": {"file": "Sans.ttf"}}, "voice": {"tone": "clear and calm"}}
        (source / "brand-brief.json").write_text(json.dumps(brief), encoding="utf-8")
        state = Workbench(self.folder / "productions", "outside").produce(str(self.copy("brand")), "brand", {"brand-source": source}, {})
        self.assertEqual("done", state["status"])


if __name__ == "__main__":
    unittest.main()
