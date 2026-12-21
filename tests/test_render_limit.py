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


if __name__ == "__main__":
    unittest.main()
