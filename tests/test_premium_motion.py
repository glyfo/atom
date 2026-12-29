import unittest

from atom_media import premium_motion


class PremiumMotionTests(unittest.TestCase):
    def test_each_scene_gets_one_lead_move_from_its_content(self) -> None:
        self.assertEqual("figure", premium_motion.lead_move("evidence-card", has_metric=True, steps=0))
        self.assertEqual("steps", premium_motion.lead_move("process-flow", has_metric=False, steps=5))
        self.assertEqual("settle", premium_motion.lead_move("closing-frame", has_metric=False, steps=0))
        self.assertEqual("headline", premium_motion.lead_move("hero-image", has_metric=False, steps=0))

    def test_the_light_sweep_is_only_on_the_opening_and_never_held_before_its_time(self) -> None:
        first = "".join(premium_motion.moves(0, "headline", 0.0, 3.5))
        self.assertIn(".leak", first)
        self.assertIn("immediateRender:false", first)
        self.assertNotIn(".leak", "".join(premium_motion.moves(2, "headline", 8.0, 5.0)))

    def test_the_opening_line_is_readable_from_the_first_frame(self) -> None:
        self.assertIn("autoAlpha:0.85", "".join(premium_motion.moves(0, "headline", 0.0, 3.5)))

    def test_a_figure_is_revealed_and_not_counted_up(self) -> None:
        self.assertNotIn("textContent", "".join(premium_motion.moves(1, "figure", 3.5, 5.0)))

    def test_words_are_boxed_in_order(self) -> None:
        self.assertEqual('<span class="w">It</span> <span class="w">forgets</span>', premium_motion.words("It forgets"))


if __name__ == "__main__":
    unittest.main()
