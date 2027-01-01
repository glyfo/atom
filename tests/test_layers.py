"""The layers of the `atom` repository, from the bottom: factory_core, atom_capabilities, atom_skill, atom_media, factory_adapters, atom_cli.

Each layer imports itself and the layers below it, and nothing above. The Skills of the definitions are programs of their own and import
the layers up to atom_media, the media Factories their own code. atom_skill sits below the media code: a Factory
that has nothing to do with media must not carry it. (`atom_skill.media` forwards to `atom_media.skill` by name until the media Factory brings it.) The server files import none of them but `media_motion`, which both sides share until the server leaves.
"""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ["factory_core", "atom_capabilities", "atom_skill", "atom_media", "factory_adapters", "atom_cli"]
ROOT_MODULES = {path.stem for path in ROOT.glob("*.py")}


def imported_tops(path: Path) -> set[str]:
    tops: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            tops.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            tops.add(node.module.split(".")[0])
    return tops


class LayerTests(unittest.TestCase):
    def test_each_layer_imports_only_the_layers_below_it(self) -> None:
        problems = []
        for index, layer in enumerate(LAYERS):
            above = set(LAYERS[index + 1:])
            for path in sorted((ROOT / layer).rglob("*.py")):
                for top in imported_tops(path) & above:
                    problems.append(f"{path.relative_to(ROOT)} imports {top}, which is above {layer}")
        self.assertEqual([], problems)

    def test_a_skill_imports_the_protocol_and_the_libraries_and_not_the_runtime_or_the_command_line(self) -> None:
        problems = []
        for path in sorted(ROOT.glob("definitions/*/skills/*/*/run.py")):
            for top in imported_tops(path) & {"factory_adapters", "atom_cli", "factory_core", "atom_client"}:
                problems.append(f"{path.relative_to(ROOT)} imports {top}")
        self.assertEqual([], problems)

    def test_the_command_line_is_a_package_and_atom_client_is_only_its_entry_point(self) -> None:
        text = (ROOT / "atom_client.py").read_text(encoding="utf-8")
        self.assertLess(len(text.splitlines()), 20)
        self.assertIn("from atom_cli.main import main", text)


if __name__ == "__main__":
    unittest.main()
