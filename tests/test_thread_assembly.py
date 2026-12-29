import json
import tempfile
import unittest
from pathlib import Path

from atom_media.composition import _write_factory_story_artifacts


class ThreadSurvivesAssemblyTests(unittest.TestCase):
    def test_writing_the_story_again_keeps_the_thread_of_the_director(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            (project / "video-blueprint.json").write_text(json.dumps({"thread": {"label": "Quote"}}))
            _write_factory_story_artifacts(project, {"scenes": [{"id": "scene-1", "narration": "One."}]}, "One.", "cinematic-premium-v2", initial=False)
            self.assertEqual({"label": "Quote"}, json.loads((project / "video-blueprint.json").read_text())["thread"])
