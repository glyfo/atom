import json
import tempfile
import unittest
from pathlib import Path

from atom_media import cards
from factory_adapters import agents, chain

STORY = {"protagonist": "A quote", "beats": [{"id": "b1"}, {"id": "b2"}, {"id": "b3"}]}


def told(**change: object) -> dict:
    scenes = [{"beat": "b1", "kicker": "The point", "verb": "statement", "big": "Still waiting.", "say": "The quote is still waiting today."},
              {"beat": "b2", "kicker": "The point", "verb": "queue", "big": "It waits.", "say": "Work waits before every station in the company."},
              {"beat": "b3", "kicker": "The point", "verb": "one", "label": "A quote", "checks": ["A person"], "big": "One.", "say": "Start with one outcome only.", "cta": "Read it"}]
    for index, value in change.items():
        scenes[int(index[1:])].update(value)  # type: ignore[arg-type]
    return {"theme": {"style": "keynote", "why": "quiet", "ground": "black", "shape": "sphere"}, "scenes": scenes}


class StoryRuleTests(unittest.TestCase):
    def test_cards_that_follow_the_story_hold(self) -> None:
        self.assertEqual([], cards.story_problems(told(), STORY))

    def test_the_opening_the_order_and_the_repetition_are_checked(self) -> None:
        found = " ".join(cards.story_problems(told(s0={"verb": "share"}, s1={"beat": "b9", "big": "work waits before every station"}), STORY))
        self.assertIn("opens with", found)
        self.assertIn("for each beat", found)
        self.assertIn("repeats what is spoken", found)

    def test_a_count_that_disagrees_with_its_list_is_found(self) -> None:
        found = cards.story_problems(told(s1={"verb": "stack", "big": "5 stages", "layers": ["a", "b"]}), STORY)
        self.assertIn("says 5 and lists 2", " ".join(found))


    def test_a_closing_or_a_flood_that_says_nothing_is_refused(self) -> None:
        found = " ".join(cards.story_problems(told(s1={"verb": "flood", "tags": None}, s2={"checks": None}), STORY))
        self.assertIn("what piles up", found)
        self.assertIn("what was resolved", found)


class LimitTests(unittest.TestCase):
    def test_a_route_carries_its_limits_to_the_command(self) -> None:
        config = agents.parse_config({"stages": {"s": {"cli": "claude", "effort": "low", "budget_usd": "0.5", "timeout_seconds": "60", "context": "fresh"}}}, "test")
        route = config.route_for("s")
        command = agents.LeanClaudeCodeCli(effort=route.effort, budget_usd=route.budget_usd).command(Path("."), Path(__file__), Path("x"))
        self.assertEqual("low", command[command.index("--effort") + 1])
        self.assertEqual("0.5", command[command.index("--max-budget-usd") + 1])
        self.assertIsNone(agents._notes_under(route.context, lambda request: "Reason: x\nPrevious draft"))

    def test_the_reason_only_context_leaves_the_draft_out(self) -> None:
        notes = agents._notes_under("reason", lambda request: "Reason: too long\nPrevious cards:\n{}")
        self.assertEqual("Reason: too long", notes(None))

    def test_an_unknown_limit_value_is_refused(self) -> None:
        with self.assertRaises(agents.AgentsConfigError):
            agents.parse_config({"stages": {"s": {"cli": "claude", "effort": "extreme"}}}, "test")


class ChainTests(unittest.TestCase):
    def test_a_failed_attempt_shows_its_cost_and_its_reason(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            attempt = folder / "records/p--line/records/attempt/s/000001.json"
            attempt.parent.mkdir(parents=True)
            attempt.write_text(json.dumps({"run": "p--line", "stage": "s", "number": 1, "outcome": "failed", "started_at": "2026-01-01T00:00:00Z", "executors": [{"executor": "agent", "reason": "too long"}]}))
            (folder / "calls.jsonl").write_text(json.dumps({"run": "p--line", "stage": "s", "attempt": 1, "model": "claude-sonnet-5-6", "cost_usd": 0.02, "input_tokens": 10, "output_tokens": 5}) + "\n")
            text = chain.as_text(chain.chain(folder))
            self.assertIn("0.020", text)
            self.assertIn("too long", text)


if __name__ == "__main__":
    unittest.main()
