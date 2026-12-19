"""The voice takes time to read a figure, and the director counted only words."""

import unittest

from atom_media.spoken_length import estimate

# Measured on the voice of a real production: (narration, seconds that the scene lasted)
MEASURED = [
    ("The demo impresses. Then it goes into daily operation and things slip.", 4.58),
    ("MIT's NANDA initiative found only 5% of custom enterprise AI tools reach production.", 6.64),
    ("An AI model has no memory by design, so every answer starts from zero.", 4.94),
    ("A line splits a quote request into five stages, and only two use AI.", 4.75),
    ("By 2027, 40% of enterprises will demote or decommission autonomous agents, Gartner predicts.", 7.77),
]


class SpokenLengthTest(unittest.TestCase):
    def test_the_estimate_is_close_to_what_the_voice_took_and_never_far_under(self) -> None:
        for text, real in MEASURED:
            guess = estimate(text)
            self.assertGreaterEqual(guess, real - 0.5, text)  # a scene that is too long must not pass
            self.assertLessEqual(guess, real + 1.2, text)

    def test_a_sentence_with_two_figures_is_refused_where_one_without_is_not(self) -> None:
        self.assertGreater(estimate(MEASURED[4][0]), 6.5)
        self.assertLessEqual(estimate(MEASURED[0][0]), 6.5)


if __name__ == "__main__":
    unittest.main()
