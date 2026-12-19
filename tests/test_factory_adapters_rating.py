"""A person says what they think of a video, and the report puts it next to what the production did."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from factory_adapters.rating import CRITERIA, RatingError, rate, ratings, report, summarize

GOOD = {"hook": 4, "clarity": 5, "pacing": 3, "imagery": 2, "brand": 4}


def attribute(key: str, value: object) -> dict:
    kind = "intValue" if isinstance(value, int) else "doubleValue" if isinstance(value, float) else "stringValue"
    return {"key": key, "value": {kind: str(value) if kind == "intValue" else value}}


def trace_of(spans: list[dict]) -> dict:
    return {"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": [{"scope": {"name": "t"}, "spans": spans}]}]}


class RatingTests(unittest.TestCase):
    def test_a_rating_needs_every_criterion_with_a_whole_score_from_one_to_five_and_is_never_replaced(self) -> None:
        with TemporaryDirectory() as directory:
            production = Path(directory)
            with self.assertRaises(RatingError):
                rate(production, {"hook": 4})
            with self.assertRaises(RatingError):
                rate(production, {**GOOD, "hook": 6})
            with self.assertRaises(RatingError):
                rate(production, {**GOOD, "taste": 3})
            rate(production, GOOD, "the hook is the best part")
            saved = ratings(production)
            self.assertEqual(1, len(saved))
            self.assertEqual(3.6, saved[0]["average"])
            self.assertEqual(set(CRITERIA), set(saved[0]["scores"]))

    def test_the_report_adds_up_cost_time_pictures_made_again_what_a_person_found_and_the_rating(self) -> None:
        with TemporaryDirectory() as directory:
            production = Path(directory) / "p1"
            production.mkdir()
            second = 1_000_000_000
            spans = [
                {"name": "attempt 1", "startTimeUnixNano": str(100 * second), "endTimeUnixNano": str(160 * second), "events": [],
                 "attributes": [attribute("aif.attempt.outcome", "accepted"), attribute("aif.cost.amount", 0.3), attribute("aif.tokens.input", 1000), attribute("aif.tokens.output", 100)]},
                {"name": "attempt 1", "startTimeUnixNano": str(160 * second), "endTimeUnixNano": str(700 * second),
                 "events": [{"name": "image.attempt", "attributes": [attribute("skill.attempt", 1), attribute("skill.defects", "text-in-image")]},
                            {"name": "image.attempt", "attributes": [attribute("skill.attempt", 2), attribute("skill.defects", "none")]}],
                 "attributes": [attribute("aif.attempt.outcome", "accepted")]},
                {"name": "attempt 1", "startTimeUnixNano": str(700 * second), "endTimeUnixNano": str(700 * second), "events": [],
                 "attributes": [attribute("aif.attempt.outcome", "rejected"), attribute("aif.human.finding_count", 2), attribute("aif.human.wait_seconds", 45)]},
            ]
            (production / "trace.json").write_text(json.dumps(trace_of(spans)), encoding="utf-8")
            rate(production, GOOD)
            line = summarize(production)
            self.assertEqual(10.0, line["minutes"])
            self.assertEqual(0.3, line["cost_usd"])
            self.assertEqual(1100, line["tokens"])
            self.assertEqual({"accepted": 2, "rejected": 1}, line["attempts"])
            self.assertEqual(1, line["pictures_made_again"])
            self.assertEqual({"text-in-image": 1}, line["picture_defects"])
            self.assertEqual((2, 45), (line["human_findings"], line["human_wait_seconds"]))
            self.assertEqual(3.6, line["rating"]["average"])
            self.assertEqual(["p1"], [item["production"] for item in report(production.parent)])

    def test_a_production_without_a_trace_is_listed_and_not_a_crash(self) -> None:
        with TemporaryDirectory() as directory:
            (Path(directory) / "p0").mkdir()
            self.assertEqual([{"production": "p0", "trace": False}], report(Path(directory)))


if __name__ == "__main__":
    unittest.main()
