from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_runtime.bindings import AtomLocalBinding, BindingError
from factory_runtime.definitions import DefinitionRepository


ROOT = Path(__file__).resolve().parents[1]
BINDING = ROOT / "factory_bindings/atom-local/newsletter-to-video.json"


class FactorySkillBindingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.repository = DefinitionRepository(ROOT)
        self.line = self.repository.load_line("newsletter-to-video")
        self.binding = AtomLocalBinding.load(BINDING)

    def test_every_active_factory_skill_has_an_explicit_atom_implementation(self) -> None:
        for stage_id in self.line.stages:
            stage = self.repository.stage(stage_id)
            implementations = self.binding.implementations_for_stage(stage_id, stage)
            self.assertTrue(implementations)
            self.assertEqual(set(stage["skills"]), {item.factory_skill for item in implementations})

    def test_rejects_missing_factory_skill_coverage(self) -> None:
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "binding.json"
            data = json.loads(BINDING.read_text(encoding="utf-8"))
            data["stages"]["video.render"]["skill_implementations"] = []
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(BindingError):
                AtomLocalBinding.load(path)


if __name__ == "__main__":
    unittest.main()
