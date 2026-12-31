import unittest
from atom_media import score
from pathlib import Path
import wave
import tempfile

from atom_media import cards

SOURCE = "80% of respondents report better individual productivity, but only 37% report a positive effect on EBIT."


def draft(**change: object) -> dict:
    scene = {"verb": "queue", "n": 50, "stations": 5, "big": "One thing.", "say": "Start with one outcome."}
    value = {"note": "Source: a survey", "units": 100, "theme": {"ground": "navy", "shape": "sphere"},
             "scenes": [{"verb": "share", "n": 100, "lit": 80, "count": 80, "suffix": "%", "say": "80 percent got faster."}, dict(scene), dict(scene), dict(scene)]}
    value.update(change)
    return value


class RetryTests(unittest.TestCase):
    def test_a_lost_connection_is_tried_again_and_another_failure_is_not(self) -> None:
        calls: list[int] = []

        def flaky() -> str:
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("Cannot connect to Atom: timed out")
            return "done"

        self.assertEqual("done", cards.patient(flaky, sleep=lambda seconds: None))

        def broken() -> str:
            calls.append(1)
            raise ValueError("the project is wrong")

        calls.clear()
        with self.assertRaises(ValueError):
            cards.patient(broken, sleep=lambda seconds: None)
        self.assertEqual(1, len(calls))


class CardRulesTests(unittest.TestCase):
    def test_cards_that_quote_the_newsletter_hold(self) -> None:
        self.assertEqual([], cards.problems(draft(), SOURCE))

    def test_a_figure_the_newsletter_does_not_state_is_refused(self) -> None:
        wrong = draft()
        wrong["scenes"][0]["count"] = 81
        self.assertIn("81", " ".join(cards.problems(wrong, SOURCE)))
        invented = draft(note="Illustration")
        invented["scenes"][1]["say"] = "The shelf holds 87 boxes."
        self.assertEqual([], cards.problems(invented, SOURCE))

    def test_an_illustration_may_invent_a_quantity_but_not_a_percentage(self) -> None:
        wrong = draft(note="Illustration")
        wrong["scenes"][1]["say"] = "Then 99 percent of them fail."
        self.assertIn("99", " ".join(cards.problems(wrong, SOURCE)))

    def test_the_same_picture_twice_in_a_row_is_refused(self) -> None:
        wrong = draft()
        wrong["scenes"][2] = wrong["scenes"][3] = {"verb": "line", "big": "Flow.", "say": "The work flows on."}
        self.assertIn("both use `line`", " ".join(cards.problems(wrong, SOURCE)))

    def test_a_video_that_says_too_much_is_refused(self) -> None:
        long = draft()
        for scene in long["scenes"]:
            scene["say"] = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen"
        long["scenes"] = long["scenes"] + [dict(long["scenes"][1])]
        self.assertIn("too long", " ".join(cards.problems(long, SOURCE)))

    def test_an_unknown_verb_and_missing_quantities_are_refused(self) -> None:
        wrong = draft()
        wrong["scenes"][1] = {"verb": "explode", "say": "Start with one outcome."}
        wrong["scenes"][2] = {"verb": "gap", "n": 500, "big": "x", "say": "Some are missing here."}
        found = " ".join(cards.problems(wrong, SOURCE))
        self.assertIn("`verb` is one of", found)
        self.assertIn("`have`", found)

    def test_the_time_of_a_scene_is_that_of_its_spoken_line_and_the_colours_are_fixed(self) -> None:
        video, duration = cards.timed(draft(), [2.0, 1.0, 1.0, 1.0])
        self.assertEqual(cards.COLOURS, video["theme"]["colors"])
        self.assertEqual(0, video["scenes"][0]["at"])
        self.assertLess(video["scenes"][1]["at"], video["scenes"][2]["at"])
        self.assertGreater(duration, 5.0)


class ScoreTests(unittest.TestCase):
    def test_the_music_is_written_for_the_scenes_and_resolves_on_the_last(self) -> None:
        video = {"scenes": [{"at": 0.0}, {"at": 3.0}, {"at": 6.0}, {"at": 9.0}]}
        sections = score.plan(video, 12.0)
        self.assertEqual([0.0, 3.0, 6.0, 9.0], [item["start"] for item in sections])
        self.assertEqual([0, 1, 2, 0], [item["level"] for item in sections])
        self.assertEqual(score.HOME, sections[-1]["chord"])
        self.assertAlmostEqual(9.0 - score.HOLD, sections[-2]["end"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "music.wav"
            score.compose(video, 12.0, path)
            with wave.open(str(path)) as audio:
                self.assertEqual((2, 12 * score.RATE), (audio.getnchannels(), audio.getnframes()))
            stretches = score.speech(path)
            self.assertTrue(stretches and stretches[0][0] < 0.5)


if __name__ == "__main__":
    unittest.main()
