"""The conventions that every set of definitions follows, so that a new Factory or Skill looks like the others."""

from __future__ import annotations

import unittest
from pathlib import Path

from factory_core import yamlsubset

ROOT = Path(__file__).resolve().parents[1] / "definitions"
SETS = sorted(path for path in ROOT.iterdir() if path.is_dir())


def read(path: Path) -> dict:
    return yamlsubset.parse(path.read_text(encoding="utf-8"))


class DefinitionsStandardTests(unittest.TestCase):
    def test_a_set_has_one_factory_with_the_name_of_the_set_and_a_recipe_with_the_same_name(self) -> None:
        for root in SETS:
            factories = sorted(path.name for path in (root / "factories").iterdir() if path.is_dir())
            self.assertEqual([root.name], factories, root.name)
            self.assertEqual(root.name, read(root / "factories" / root.name / "factory.yaml")["id"])
            self.assertTrue((root / "factories" / root.name / "recipes" / f"{root.name}.yaml").is_file(), f"{root.name} has no recipe of its own name")

    def test_a_set_has_the_same_folders(self) -> None:
        for root in SETS:
            self.assertTrue({"artifacts", "factories", "skills"} <= {path.name for path in root.iterdir()}, root.name)
            self.assertEqual({"README.md", "VERSION"} & {path.name for path in root.iterdir()}, set(), f"{root.name}: the validator of Core reads these as the files of its own repository")

    def test_a_skill_is_a_folder_with_a_definition_and_one_entry_point_named_for_its_kind(self) -> None:
        for root in SETS:
            for folder in sorted((root / "skills").glob("*/*")):
                names = sorted(path.name for path in folder.iterdir() if path.name != "__pycache__")
                kind = read(folder / "skill.yaml")["implementation"]["type"]
                if kind == "executable":
                    names = [name for name in names if name != "design"]  # the files that a Skill draws with: the look of the Factory, kept with the Skill that uses it
                self.assertEqual(["run.py", "skill.yaml"] if kind == "executable" else ["SKILL.md", "skill.yaml"], names, str(folder.relative_to(ROOT)))

    def test_skills_and_artifacts_are_not_defined_twice_in_different_ways(self) -> None:
        for kind, pattern, name in (("Skill", "skills/*/*", "skill.yaml"), ("Artifact", "artifacts/*", "artifact.yaml")):
            seen: dict[str, str] = {}
            for root in SETS:
                for folder in sorted(root.glob(pattern)):
                    text = (folder / name).read_text(encoding="utf-8")
                    if folder.name in seen:
                        self.assertEqual(seen[folder.name], text, f"{kind} '{folder.name}' is defined in two sets with different contents")
                    seen[folder.name] = text


if __name__ == "__main__":
    unittest.main()
