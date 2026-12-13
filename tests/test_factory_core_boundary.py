"""The rules that keep factory_core a domain-independent core."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "factory_core"
# A content type such as video/mp4 names a format that a package can hold, and is not a domain.
DOMAIN_WORDS = re.compile(r"\b(media|newsletter|brand|video(?!/)|hyperframes|linkedin|storyboard|scene|atom)\b", re.I)


def core_sources() -> list[Path]:
    return sorted(path for path in CORE.rglob("*.py") if "__pycache__" not in path.parts)


class BoundaryTests(unittest.TestCase):
    def test_the_core_imports_only_the_standard_library_and_itself(self) -> None:
        allowed = set(sys.stdlib_module_names) | {"factory_core", "__future__"}
        for path in core_sources():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    modules = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules = [node.module.split(".")[0]]
                for module in modules:
                    self.assertIn(module, allowed, f"{path.relative_to(ROOT)} imports {module}")

    def test_the_core_names_no_domain(self) -> None:
        for path in core_sources():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(DOMAIN_WORDS.search(line), f"{path.relative_to(ROOT)}:{number} names a domain: {line.strip()}")

    def test_the_pinned_core_schemas_match_their_lock(self) -> None:
        lock = json.loads((CORE / "schemas" / "core.lock.json").read_text(encoding="utf-8"))
        files = sorted(path.name for path in (CORE / "schemas").glob("*.schema.json"))
        self.assertEqual(files, sorted(lock["files"]))
        for name, digest in lock["files"].items():
            self.assertEqual(hashlib.sha256((CORE / "schemas" / name).read_bytes()).hexdigest(), digest, name)
        self.assertRegex(lock["core_commit"], r"^[0-9a-f]{40}$")
        if lock["published"]:
            self.assertRegex(lock["core_tag"], r"^v\d+\.\d+\.\d+$")
        else:
            self.assertIsNone(lock["core_tag"])

    def test_the_lock_points_to_a_published_tag_before_this_merges_to_main(self) -> None:
        lock = json.loads((CORE / "schemas" / "core.lock.json").read_text(encoding="utf-8"))
        if not lock["published"]:
            self.skipTest("draft lock: publish the Core release and set core_tag and published before merging to main")
        self.assertRegex(lock["core_tag"], r"^v\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
