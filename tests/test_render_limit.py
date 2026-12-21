"""A render that hangs on the node is failed after the time that the set of definitions allows, not after the four hours that a client waits by default."""

import os
import unittest
from unittest import mock

from atom_media import render


class RenderLimitTests(unittest.TestCase):
    def test_the_limit_of_a_render_is_the_one_that_the_settings_say_for_its_quality(self) -> None:
        with mock.patch.dict(os.environ, {"ATOM_RENDER_MAX_SECONDS_DRAFT": "420", "ATOM_RENDER_MAX_SECONDS_HIGH": "900"}):
            self.assertEqual(420_000, render._render_limit_ms("draft"))
            self.assertEqual(900_000, render._render_limit_ms("high"))
            self.assertIsNone(render._render_limit_ms("standard"))  # nothing said: the default of the client

    def test_a_setting_that_is_not_a_number_is_no_limit(self) -> None:
        with mock.patch.dict(os.environ, {"ATOM_RENDER_MAX_SECONDS_DRAFT": "soon"}):
            self.assertIsNone(render._render_limit_ms("draft"))


    def test_a_render_asked_at_a_few_frames_a_second_sends_that_to_the_node(self) -> None:
        """The previews are one still of each scene: the render of them does not need the 30 frames a second of the video."""
        import tempfile
        from pathlib import Path
        sent: dict = {}

        def fake_remote(project, output, provider, **keywords):  # type: ignore[no-untyped-def]
            sent.update(keywords)
            manifest = Path(output).with_suffix(".manifest.json")
            manifest.write_text("{}")
            return {"manifest": str(manifest), "render_elapsed_ms": 1, "execution": {}}

        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {"ATOM_RENDER_PROVIDER": "remote.gpu", "ATOM_RENDER_MAX_SECONDS_DRAFT": "420"}), \
                mock.patch("atom_capabilities.atom_server.remote_hyperframes_render", side_effect=fake_remote), mock.patch("atom_media.hyperframes.build_hyperframes_project", return_value=Path(directory)):
            info = render.render_project(Path(directory), Path(directory) / "out.mp4", "draft", fps=4)
        self.assertEqual((4, "draft", 420_000), (sent["fps"], sent["quality"], sent["max_render_ms"]))
        self.assertNotIn("workers", sent)  # nothing said: the server uses its own number
        self.assertEqual(4, info["fps"])


    def test_the_workers_of_a_render_are_the_ones_that_the_settings_say(self) -> None:
        with mock.patch.dict(os.environ, {"ATOM_RENDER_WORKERS": "8"}):
            self.assertEqual(8, render._render_workers())
        for value in ("", "1", "0", "many"):
            with mock.patch.dict(os.environ, {"ATOM_RENDER_WORKERS": value}):
                self.assertIsNone(render._render_workers())


if __name__ == "__main__":
    unittest.main()
