"""The subtitles say what the script says."""

import unittest

from atom_media.captions import align, cues, heard_words, srt

SCRIPT = "Only 5% of custom enterprise AI tools reach production, says MIT's NANDA initiative. An AI model has no memory."


def spoken(text: str, start: float = 0.0, step: float = 0.4) -> list[dict]:
    return [{"word": word, "start": start + index * step, "end": start + (index + 1) * step - 0.05} for index, word in enumerate(text.split())]


class CaptionsTest(unittest.TestCase):
    def test_the_words_of_the_script_win_over_the_words_that_the_recognizer_heard(self) -> None:
        heard = spoken("Only 5% of custom enterprise AI tools reach production, says MIT's NA and DA initiative. An AI model has no memory.")
        timed, report = align(SCRIPT, heard)
        self.assertEqual(SCRIPT.split(), [item["word"] for item in timed])  # NANDA is written as in the script
        self.assertEqual([{"script": "NANDA", "heard": "NA and DA", "at": report["unmatched"][0]["at"]}], report["unmatched"])
        nanda = next(item for item in timed if item["word"] == "NANDA")
        self.assertAlmostEqual(heard[11]["start"], nanda["start"], places=3)  # it takes the time of the three words heard in its place
        self.assertAlmostEqual(heard[13]["end"], nanda["end"], places=3)

    def test_a_script_word_that_was_not_heard_takes_the_time_between_its_neighbours(self) -> None:
        timed, report = align("one two three four", spoken("one two four"))
        by_word = {item["word"]: item for item in timed}
        self.assertLessEqual(by_word["two"]["end"], by_word["three"]["start"] + 1e-9)
        self.assertLessEqual(by_word["three"]["end"], by_word["four"]["start"] + 1e-9)
        self.assertEqual("three", report["unmatched"][0]["script"])

    def test_cues_end_at_a_sentence_and_are_never_long_or_overlapping(self) -> None:
        timed, _ = align(SCRIPT, spoken(SCRIPT))
        found = cues(timed, total_seconds=30.0)
        self.assertTrue(all(len(cue["text"].split()) <= 7 for cue in found), found)
        self.assertEqual(SCRIPT.split(), " ".join(cue["text"] for cue in found).split())
        self.assertTrue(all(first["end"] <= second["start"] + 1e-9 for first, second in zip(found, found[1:])))
        self.assertTrue(any(cue["text"].endswith("initiative.") for cue in found))
        self.assertTrue(srt(found).startswith("1\n00:00:00,000 --> "))

    def test_a_word_or_two_left_alone_after_a_cut_joins_the_cue_before(self) -> None:
        text = "Uber's agent produces about fifteen percent of monthly pull requests while quality holds steady or improves."
        timed, _ = align(text, spoken(text))
        found = cues(timed)
        self.assertTrue(all(len(cue["text"].split()) >= 3 for cue in found), [cue["text"] for cue in found])
        self.assertEqual(text.split(), " ".join(cue["text"] for cue in found).split())

    def test_segments_without_word_times_give_their_words_the_time_of_the_segment(self) -> None:
        words = heard_words([{"start": 2.0, "end": 4.0, "text": "alpha beta"}])
        self.assertEqual([("alpha", 2.0, 3.0), ("beta", 3.0, 4.0)], [(item["word"], item["start"], item["end"]) for item in words])


if __name__ == "__main__":
    unittest.main()


class PronunciationTest(unittest.TestCase):
    def rig(self, hears: dict[str, str]):  # type: ignore[no-untyped-def]
        said: list[str] = []

        def say(text: str) -> None:
            said.append(text)

        def listen() -> list[dict]:
            return [{"start": 0.0, "end": 10.0, "text": hears.get(said[-1], said[-1])}]

        return said, say, listen

    def test_an_acronym_that_the_voice_garbles_is_respelled_until_it_is_heard(self) -> None:
        from atom_media.pronunciation import heal
        script = "MIT's NANDA initiative found it."
        said, say, listen = self.rig({script: "MIT's NA and DA initiative found it.", "MIT's Nanda initiative found it.": "MIT's Nanda initiative found it."})
        text, outcome = heal(script, say, listen)
        self.assertEqual("MIT's Nanda initiative found it.", text)
        self.assertEqual("word", outcome["respelled"])
        self.assertEqual(said[-1], text)  # the audio on disk is the one that was kept
        self.assertLess(outcome["unmatched_after"], outcome["unmatched_before"])

    def test_a_respelling_that_is_not_heard_better_is_not_kept(self) -> None:
        from atom_media.pronunciation import heal
        script = "The NANDA initiative."
        said, say, listen = self.rig({script: "The NA and DA initiative.", "The Nanda initiative.": "The NA and DA initiative.", "The N A N D A initiative.": "The NA and DA initiative."})
        text, outcome = heal(script, say, listen)
        self.assertEqual(script, text)
        self.assertIsNone(outcome["respelled"])
        self.assertEqual(script, said[-1])
        self.assertEqual(["NANDA"], outcome["still_unheard"])

    def test_a_narration_that_is_heard_as_written_is_spoken_once(self) -> None:
        from atom_media.pronunciation import heal
        said, say, listen = self.rig({})
        text, outcome = heal("Nothing odd here.", say, listen)
        self.assertEqual(1, len(said))
        self.assertEqual([], outcome["suspects"])
