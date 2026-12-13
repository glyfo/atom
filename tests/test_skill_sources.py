"""Static checks of the code of the Skills and their libraries: a name that is used and not defined, and a local that hides a name of the module.

Both were mistakes that a rename made and that only a run found. Neither needs ffmpeg or a model to be seen.
"""

from __future__ import annotations

import ast
import builtins
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = sorted([*(ROOT / "atom_media").glob("*.py"), *(ROOT / "atom_skill").glob("*.py"), *ROOT.glob("definitions/skills/*/*/run.py"), *ROOT.glob("definitions-short-video/skills/*/*/run.py")])
BUILTINS = set(dir(builtins)) | {"__file__", "__name__"}


def defined_anywhere(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.Import):
            names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.asname or alias.name for alias in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


class SkillSourceTests(unittest.TestCase):
    def test_there_are_skills_to_check(self) -> None:
        self.assertGreaterEqual(len(SOURCES), 50)

    def test_every_name_that_is_used_is_defined_or_imported(self) -> None:
        problems = []
        for path in SOURCES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            known = defined_anywhere(tree) | BUILTINS
            problems += [f"{path.relative_to(ROOT)}:{node.lineno} uses '{node.id}'" for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in known]
        self.assertEqual([], problems)

    def test_no_local_variable_hides_a_name_that_the_module_defines_or_imports(self) -> None:
        problems = []
        for path in SOURCES:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            module_names: set[str] = set()
            for node in tree.body:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    module_names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
                elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                    module_names.add(node.name)
            for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)):
                stored = {node.id for node in ast.walk(function) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
                parameters = {arg.arg for arg in function.args.args + function.args.kwonlyargs}
                for node in ast.walk(function):
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in (stored - parameters) and node.id in module_names:
                        problems.append(f"{path.relative_to(ROOT)}:{node.lineno} '{node.id}' is a local of {function.name} and a name of the module")
        self.assertEqual([], problems)


if __name__ == "__main__":
    unittest.main()
