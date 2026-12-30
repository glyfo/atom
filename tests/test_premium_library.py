import json
import unittest
from pathlib import Path

from atom_media import cards

LIBRARY = json.loads((Path(__file__).resolve().parents[1] / "media-blocks/premium/catalog.json").read_text(encoding="utf-8"))


class PremiumLibraryTests(unittest.TestCase):
    def test_every_entry_of_the_catalog_can_be_drawn(self) -> None:
        known = {"action": set(cards.VERBS), "camera": set(cards.CAMERAS), "backdrop": set(cards.BACKDROPS)}
        listed: dict[str, set[str]] = {kind: set() for kind in known}
        for category in LIBRARY["categories"]:
            for entry in category["entries"]:
                listed[entry["kind"]].add(entry["name"])
        self.assertEqual(known, listed)

    def test_every_template_holds(self) -> None:
        for template in LIBRARY["templates"]:
            self.assertEqual([], cards.problems(template["cards"], "no figures"), template["name"])

    def test_the_agent_is_told_every_action(self) -> None:
        skill = (Path(__file__).resolve().parents[1] / "definitions/newsletter-video/skills/media/cards.writing/SKILL.md").read_text(encoding="utf-8")
        for verb in cards.VERBS:
            self.assertIn(f"| `{verb}` |", skill)


if __name__ == "__main__":
    unittest.main()
