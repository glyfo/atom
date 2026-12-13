"""What the installers ship must include every package that the shipped code imports."""

from __future__ import annotations

import ast
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FormulaTests(unittest.TestCase):
    def test_the_homebrew_formula_installs_every_runtime_package_that_is_imported(self) -> None:
        formula = (ROOT / "Formula" / "atom.rb").read_text(encoding="utf-8")
        installed = {name for group in re.findall(r"libexec\.install %w\[(.*?)\]", formula, re.S) for name in group.split()}
        packages = {path.name for path in ROOT.iterdir() if path.is_dir() and (path / "__init__.py").is_file() and path.name.startswith("factory_")}
        self.assertTrue({"factory_adapters", "factory_core"} <= packages)
        self.assertEqual(packages - installed, set(), "a package the runtime imports is not installed by the formula")

    def test_the_runtime_packages_import_only_what_the_formula_ships(self) -> None:
        formula = (ROOT / "Formula" / "atom.rb").read_text(encoding="utf-8")
        shipped = {name for group in re.findall(r"libexec\.install %w\[(.*?)\]", formula, re.S) for name in group.split()}
        shipped_modules = {Path(name).stem for name in shipped}
        for package in ("factory_adapters", "factory_core"):
            for path in (ROOT / package).rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module and node.module.split(".")[0].startswith(("factory_", "media_", "atom_")):
                        top = node.module.split(".")[0]
                        self.assertIn(top, shipped_modules, f"{path.relative_to(ROOT)} imports {top}, which the formula does not ship")

    def test_the_formula_ships_the_definitions_and_the_profile_catalog_that_a_production_reads(self) -> None:
        formula = (ROOT / "Formula" / "atom.rb").read_text(encoding="utf-8")
        shipped = {name for group in re.findall(r"libexec\.install %w\[(.*?)\]", formula, re.S) for name in group.split()}
        for name in ("definitions", "definitions-short-video", "media_profiles", "factories", "skills", "artifacts"):
            self.assertIn(name, shipped)
        for old in ("factory_runtime", "factory_bindings"):
            self.assertNotIn(old, shipped)


if __name__ == "__main__":
    unittest.main()
