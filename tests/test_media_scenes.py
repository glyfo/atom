"""The composed project of a video, its components and a still of every scene, made locally."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_adapters.media import scenes
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, Pipeline, request


class SceneAssemblyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._directory = TemporaryDirectory()
        cls.pipeline = Pipeline(Path(cls._directory.name)).up_to_assets()
        cls.built = cls.pipeline.run(scenes.scene_composition, "components", {name: cls.pipeline.files[name] for name in ("approved-asset-set", "scene-plan", "video-blueprint", "resolved-media-profile")})

    @classmethod
    def tearDownClass(cls) -> None:
        cls._directory.cleanup()

    def test_the_project_is_composed_with_a_component_for_every_planned_scene(self) -> None:
        self.assertTrue(all(item["passed"] for item in self.built["verdicts"].values()), self.built)
        folder = self.pipeline.files["scene-components"]
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "media", "scene-assembly").artifacts["scene-components"], folder))
        self.assertEqual(5, len(json.loads((folder / "scene-components" / "manifest.json").read_text())["components"]))

    def test_a_still_of_every_scene_is_made_from_a_local_render(self) -> None:
        work = self.pipeline.root / "previews"
        work.mkdir()
        result = scenes.video_composition(request(work, {"resolved-media-profile": self.pipeline.files["resolved-media-profile"]}, {"scene-components": self.pipeline.files["scene-components"]}), work)
        self.assertTrue(result["verdicts"]["every-scene-built"]["passed"], result)
        folder = work / "previews"
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "media", "scene-assembly").artifacts["scene-previews"], folder))
        self.assertEqual(5, len(list(folder.glob("scene-*.png"))))
        self.assertTrue((self.pipeline.files["scene-components"] / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
