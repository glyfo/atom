"""What a reviewer is told is the instructions of a Skill of the Factory, and the code only fills in the scene."""

import tempfile
import unittest
from pathlib import Path

from atom_media import image_review, video_critique
from atom_skill.instructions import sections_of

SET = Path(__file__).resolve().parents[1] / "definitions" / "newsletter-video" / "skills" / "media"


class InstructionsTests(unittest.TestCase):
    def test_the_sections_of_the_instructions_of_a_sibling_skill_are_read(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / "skills" / "media"
            (media / "reader").mkdir(parents=True)
            (media / "reader" / "run.py").write_text("")
            (media / "rules").mkdir()
            (media / "rules" / "SKILL.md").write_text("# Title\n\n<!-- a comment -->\n## one\nfirst text\n\n## two\nsecond\ntext\n")
            self.assertEqual({"one": "first text", "two": "second\ntext"}, sections_of(media / "reader" / "run.py", "rules"))
            self.assertEqual({}, sections_of(media / "reader" / "run.py", "missing"))  # the code keeps its default

    def test_the_set_ships_the_instructions_of_its_reviewers_and_they_are_what_the_code_was_written_with(self) -> None:
        judge = sections_of(SET / "image.generation" / "run.py", "image.review")
        self.assertEqual({"technical", "message", "repeat", "system"}, set(judge))
        self.assertEqual(image_review.PROMPT.strip(), judge["technical"].strip())
        self.assertIn("{scene}", judge["message"])
        critic = sections_of(SET / "video.evaluation" / "run.py", "video.critique")
        self.assertEqual({"system", "prompt"}, set(critic))
        self.assertEqual(video_critique.PROMPT.strip(), critic["prompt"].strip())

    def test_an_edited_instruction_is_what_the_reviewer_is_told(self) -> None:
        before = (image_review.PROMPT, image_review.MESSAGE_PROMPT, image_review.REPEAT_PROMPT, image_review.JUDGE_SYSTEM)
        self.addCleanup(lambda: image_review.use_prompts({"technical": before[0], "message": before[1].strip("\n"), "repeat": before[2], "system": before[3]}))
        image_review.use_prompts({"technical": "Judge it. Be kind.", "system": "You are a friend."})
        self.assertEqual("Judge it. Be kind.", image_review.PROMPT)
        self.assertEqual(before[1], image_review.MESSAGE_PROMPT)  # a section that is not given keeps its text


if __name__ == "__main__":
    unittest.main()
