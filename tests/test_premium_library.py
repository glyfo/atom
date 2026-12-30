import json
import unittest
from pathlib import Path

from atom_media import cards
from atom_media import library

LIBRARY = json.loads((Path(__file__).resolve().parents[1] / "media-blocks/premium/catalog.json").read_text(encoding="utf-8"))


class PremiumLibraryTests(unittest.TestCase):
    def test_every_entry_of_the_catalog_can_be_drawn(self) -> None:
        known = {"action": set(cards.VERBS), "camera": set(cards.CAMERAS), "backdrop": set(cards.BACKDROPS)}
        listed: dict[str, set[str]] = {kind: set() for kind in known}
        for category in LIBRARY["categories"]:
            for entry in category["entries"]:
                listed[entry["kind"]].add(entry["name"])
        self.assertEqual(known, listed)

    def test_every_action_has_its_block_model(self) -> None:
        for category in LIBRARY["categories"]:
            for entry in category["entries"]:
                if entry["kind"] == "action":
                    self.assertTrue(entry["limits"] and entry["avoid_when"] and entry["composes"], entry["name"])

    def test_every_template_holds(self) -> None:
        for template in LIBRARY["templates"]:
            self.assertEqual([], cards.problems(template["cards"], "no figures"), template["name"])

    def test_the_agent_and_the_documentation_read_the_catalog(self) -> None:
        skill = library.SKILL.read_text(encoding="utf-8")
        self.assertEqual(skill, library.skill_text(skill), "run `python -m atom_media.library`")
        self.assertEqual(library.DOC.read_text(encoding="utf-8"), library.document(), "run `python -m atom_media.library`")

    def test_the_score_rewards_reason_and_takes_away_excess(self) -> None:
        for template in library.load()["templates"]:
            self.assertGreaterEqual(library.score(template["cards"])["score"], library.LEAST_SCORE, (template["name"], library.score(template["cards"])["missing"]))
        flat = {"theme": {}, "scenes": [{"verb": "line"}] * 4}
        self.assertLess(library.score(flat, "80% of teams")["score"], library.LEAST_SCORE)
        heavy = {**library.load()["templates"][0]["cards"]}
        heavy["scenes"] = [{**scene, "chips": ["a"], "camera": "rack"} for scene in heavy["scenes"]]
        self.assertLess(library.score(heavy)["score"], library.score(library.load()["templates"][0]["cards"])["score"])

    def test_a_video_says_which_blocks_it_used(self) -> None:
        for template in library.load()["templates"]:
            used = library.used(template["cards"])
            self.assertTrue(used["action"] and used["backdrop"], template["name"])
            self.assertIn(used["backdrop"][0], library.report(template["cards"]))


if __name__ == "__main__":
    unittest.main()
