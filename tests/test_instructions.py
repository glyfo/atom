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

    def test_the_set_ships_the_instructions_of_its_reviewers_and_atom_holds_none_of_its_own(self) -> None:
        judge = sections_of(SET / "image.generation" / "run.py", "image.review")
        self.assertEqual({"technical", "message", "repeat", "system"}, set(judge))
        self.assertIn("{scene}", judge["message"])
        critic = sections_of(SET / "video.evaluation" / "run.py", "video.critique")
        self.assertEqual({"system", "prompt"}, set(critic))
        before = dict(image_review._INSTRUCTIONS)
        self.addCleanup(lambda: image_review.use_prompts(before))
        image_review.use_prompts({})
        with self.assertRaises(image_review.InstructionsMissing) as caught:
            image_review._instruction("technical")
        self.assertIn("Skill image.review", str(caught.exception))  # it says where to write them

    def test_an_edited_instruction_is_what_the_reviewer_is_told(self) -> None:
        before = dict(image_review._INSTRUCTIONS)
        self.addCleanup(lambda: image_review.use_prompts(before))
        image_review.use_prompts({"technical": "Judge it. Be kind.", "system": "You are a friend."})
        self.assertEqual("Judge it. Be kind.", image_review._instruction("technical"))


if __name__ == "__main__":
    unittest.main()
