"""The runtime of Core is the same for every Factory. What Atom adds to a production (events of a Skill, findings of a person, revisions, transcripts, cost by agent) is in
`factory_adapters`, and a feature of one capability (media, voice, GPU) is in `atom_media` and in the definitions: none of it is in `factory_core`."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_IN_CORE = ("trace-events", "findings", "decided_at", "revise(", "run_of", "on_transcript", "skill_events", "keep_skill_events", "GPU_GRAPHICS", "premium", "ATOM_")


class CoreStaysGenericTest(unittest.TestCase):
    def test_nothing_that_atom_adds_to_a_production_is_in_the_core(self) -> None:
        found = {}
        for path in sorted((ROOT / "factory_core").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            hits = [word for word in FORBIDDEN_IN_CORE if word in text]
            if hits:
                found[str(path.relative_to(ROOT))] = hits
        self.assertEqual({}, found)

    def test_the_core_does_not_import_the_adapters_or_the_media(self) -> None:
        for path in sorted((ROOT / "factory_core").rglob("*.py")):
            for line in path.read_text(encoding="utf-8").splitlines():
                self.assertFalse(re.match(r"\s*(from|import)\s+(factory_adapters|atom_media|atom_cli|atom_capabilities)\b", line), f"{path.name}: {line}")

    def test_the_adapter_that_runs_every_factory_names_no_capability(self) -> None:
        text = (ROOT / "factory_adapters" / "produce.py").read_text(encoding="utf-8")
        for word in ("ATOM_RENDER_PROVIDER", "ATOM_IMAGE_REVIEW", "remote.gpu", "hyperframes", "atom_media", "premium"):  # the names of the sets are a registry, not a capability
            self.assertNotIn(word, text, word)

    def test_the_adapters_that_add_them_exist(self) -> None:
        for name in ("tracing", "gates", "observing", "revising"):
            self.assertTrue((ROOT / "factory_adapters" / f"{name}.py").is_file(), name)


if __name__ == "__main__":
    unittest.main()


class DefinitionsAreVersionedTest(unittest.TestCase):
    def test_a_file_of_a_set_of_definitions_is_never_ignored_by_git(self) -> None:
        """A pattern of .gitignore meant for the output folder hid environment.json of the media definitions, and it did not reach the install."""
        import shutil
        import subprocess
        if not shutil.which("git") or not (ROOT / ".git").exists():
            self.skipTest("not a git checkout")
        for path in sorted((ROOT / "definitions").rglob("*.json")) + sorted((ROOT / "definitions").rglob("*.yaml")):
            ignored = subprocess.run(["git", "check-ignore", "-q", str(path.relative_to(ROOT))], cwd=ROOT).returncode == 0
            self.assertFalse(ignored, f"{path.relative_to(ROOT)} is ignored by git")


class ExamplesMatchTheCatalogTest(unittest.TestCase):
    def test_the_example_profiles_are_the_profiles_of_the_catalog(self) -> None:
        """A change of a profile (the sizes of the type, the policy of quality) did not reach the productions that were started with the profile of the examples folder."""
        import json
        for example, catalog in (("composition-profile.json", "compositions/editorial.json"), ("quality-profile.json", "quality/premium.json"), ("format-profile.json", "formats/linkedin-vertical.json")):
            self.assertEqual(json.loads((ROOT / "media_profiles" / catalog).read_text(encoding="utf-8")),
                             json.loads((ROOT / "definitions" / "newsletter-video" / "examples" / example).read_text(encoding="utf-8")), example)
