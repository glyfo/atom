from __future__ import annotations

from pathlib import Path
import unittest

from atom_skill_registry import AtomSkillRegistry, AtomSkillRegistryError, SkillRequest, SkillResult
import atom_cli.registry


class AtomSkillRegistryTests(unittest.TestCase):
    def test_invokes_the_registered_skill_with_a_structured_request(self) -> None:
        registry = AtomSkillRegistry()
        registry.register(
            "example",
            lambda request: SkillResult("succeeded", (Path("output.json"),), {"request": request.value("input")}, {"status": "succeeded"}),
        )
        result = registry.invoke("example", SkillRequest({"input": "newsletter"}))
        self.assertEqual("succeeded", result.status)
        self.assertEqual((Path("output.json"),), result.outputs)
        self.assertEqual("newsletter", result.evidence["request"])

    def test_rejects_unknown_and_duplicate_skill_names(self) -> None:
        registry = AtomSkillRegistry()
        with self.assertRaises(AtomSkillRegistryError):
            registry.invoke("missing", SkillRequest({}))
        registry.register("example", lambda request: SkillResult("succeeded", (), {}, {}))
        with self.assertRaises(AtomSkillRegistryError):
            registry.register("example", lambda request: SkillResult("succeeded", (), {}, {}))

    def test_atom_registers_factory_media_skill_implementations(self) -> None:
        names = atom_cli.registry.atom_skill_registry().names
        for name in ("scene-compose", "scene-assets", "scene-effects", "scene-review", "scene-render", "video-package", "script-to-captions"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
