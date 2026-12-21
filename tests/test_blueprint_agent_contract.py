"""The agent that writes the video blueprint is told every rule that the deterministic storyboard check enforces on it.

A rule that only the check knows stops a production after the agent was paid and a person approved the treatment (see the failed
production of 2026-12-17: a `data_graphic` scene without a `metric`)."""

import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "definitions" / "newsletter-video" / "skills" / "media" / "visual.storytelling" / "SKILL.md"


class BlueprintAgentContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = SKILL.read_text(encoding="utf-8")

    def test_data_graphic_scene_is_told_to_carry_a_metric(self) -> None:
        for word in ("`metric`", "`value`", "`source_quote`", "written in digits", "word for word"):
            self.assertIn(word, self.text)

    def test_the_agent_is_asked_for_the_bookend_pictures_and_told_not_to_compare_them(self) -> None:
        for word in ("bookend_assets", "ONE photograph", "never mentions another picture", "one over the other"):
            self.assertIn(word, self.text)

    def test_the_director_is_told_how_long_a_scene_may_be_and_when_to_use_the_3d_process_scene(self) -> None:
        for word in ("4 to 6 scenes", "10 to 15 words", "7 seconds", "3D line of stations", "clearly visible, in focus and well lit"):
            self.assertIn(word, self.text)
        self.assertNotIn("15 minutes", self.text)

    def test_the_director_follows_one_arc_and_must_draw_the_process_when_the_text_names_one(self) -> None:
        for word in ("The arc of the video", "**must** be the `process-flow` scene", "same arc", "never reuse its words"):
            self.assertIn(word, self.text)

    def test_the_director_writes_a_draft_and_knows_the_preflight_that_will_check_it(self) -> None:
        for word in ("`video-blueprint-draft`", "checked by a program right after you write", "`processes`", "10 to 15 words each", "standalone `image_prompt`"):
            self.assertIn(word, self.text)

    def test_each_picture_stands_for_the_idea_of_its_scene(self) -> None:
        for word in ("Each picture must stand for the idea of ITS scene", "what should a viewer understand or feel at this sentence?", "Never choose an object that has no relation to the sentence"):
            self.assertIn(word, self.text)

    def test_the_look_of_the_pictures_comes_from_the_style_profile_and_the_scenario_from_the_director(self) -> None:
        for word in ("## Scenario first", "`imagery.visual_style`", "`scenario`", "`visual_anchor`", "`approaches`", "Nothing in the profile is a fixed list of subjects", "different in every scene"):
            self.assertIn(word, self.text)
        self.assertNotIn("a signed document under a lamp", self.text)  # no subject is fixed in the instructions: the profile says what kind of image tells a kind of sentence

    def test_count_in_words_is_not_a_data_graphic(self) -> None:
        self.assertIn("A count written in words", self.text)


if __name__ == "__main__":
    unittest.main()
