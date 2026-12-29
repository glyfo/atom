import unittest

from atom_media import story_thread

GOOD = {"label": "Quote request", "right": "Price in EUR", "wrong": "Price in USD", "states": {"hook": "flawed", "scene-1": "checking", "cta": "approved"}}


class StoryThreadTests(unittest.TestCase):
    def test_a_complete_thread_can_be_drawn(self) -> None:
        self.assertEqual([], story_thread.problems(GOOD, ["hook", "scene-1", "cta"]))

    def test_it_fails_in_the_hook_and_ends_solved(self) -> None:
        found = story_thread.problems({**GOOD, "states": {"hook": "approved", "cta": "flawed"}})
        self.assertEqual(2, len(found))

    def test_every_scene_has_a_state(self) -> None:
        self.assertIn("scene-2", "".join(story_thread.problems(GOOD, ["hook", "scene-1", "scene-2", "cta"])))


if __name__ == "__main__":
    unittest.main()
