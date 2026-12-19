"""The verification of a content brief draft against the newsletter."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, request
from tests.skills import skill

SOURCE = "A six-month test in a Chilean vineyard used soil sensors. The pilot report recorded 18% less water use and no reduction in grape yield."
DRAFT = {
    "topic": "Soil sensors cut water use",
    "claims": [{"id": "C1", "text": "Sensors scheduled irrigation.", "evidence_excerpt": "used soil sensors"}, {"id": "C2", "text": "Yield held.", "evidence_excerpt": "no reduction in grape yield"}],
    "metrics": [{"id": "M1", "value": "18%", "label": "less water use", "evidence_excerpt": "18% less water use"}],
    "entities": ["Chilean vineyard"],
}


class BriefVerificationTests(unittest.TestCase):
    def verify(self, draft: dict, source: str = SOURCE) -> tuple[dict, Path]:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "newsletter.md").write_text(source, encoding="utf-8")
        (root / "draft.json").write_text(json.dumps(draft), encoding="utf-8")
        work = root / "w"
        work.mkdir()
        return skill("brief.verification").handle(request(work, {"newsletter": root / "newsletter.md", "content-brief-draft": root / "draft.json"}), work), work

    def test_a_draft_whose_every_excerpt_quotes_the_newsletter_becomes_the_content_brief(self) -> None:
        result, work = self.verify(DRAFT)
        self.assertTrue(result["verdicts"]["brief-is-grounded"]["passed"])
        brief = json.loads((work / "content-brief.json").read_text())
        self.assertEqual(SOURCE, brief["source_text"])
        self.assertEqual(["Sensors scheduled irrigation.", "Yield held."], brief["key_points"])
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "newsletter-video", "newsletter-intake").artifacts["content-brief"], work / "content-brief.json"))

    def test_a_claim_that_does_not_quote_the_newsletter_is_refused(self) -> None:
        for bad in ({"id": "C3", "text": "x", "evidence_excerpt": "sensors saved a fortune"}, {"id": "C3", "text": "", "evidence_excerpt": "used soil sensors"}, {"id": "C1", "text": "dup", "evidence_excerpt": "used soil sensors"}):
            with self.subTest(bad), self.assertRaises(AtomSkillError):
                self.verify({**DRAFT, "claims": [*DRAFT["claims"], bad]})

    def test_a_number_that_is_not_a_complete_measurement_is_dropped_and_reported(self) -> None:
        metrics = [*DRAFT["metrics"], {"id": "M2", "value": "40%", "label": "x", "evidence_excerpt": "18% less water use"}, {"id": "M3", "value": "", "label": "x", "evidence_excerpt": "18% less water use"}, {"id": "M4", "value": "5", "label": "x", "evidence_excerpt": "not in the source"}]
        _result, work = self.verify({**DRAFT, "metrics": metrics})
        brief = json.loads((work / "content-brief.json").read_text())
        self.assertEqual(["M1"], [item["id"] for item in brief["metrics"]])
        self.assertEqual(3, len(brief["extraction"]["discarded_incomplete_metrics"]))

    def test_a_process_whose_steps_quote_the_newsletter_is_kept_and_the_others_are_dropped_and_reported(self) -> None:
        source = "Stage | Done by\nRead the request | AI\nCheck stock | Code\nSend | Code\n" + SOURCE
        good = {"name": "Quote", "steps": ["Read the request", "Check stock", "Send"]}
        processes = [good, {"name": "Made up", "steps": ["Read the request", "Invent a price"]}, {"name": "One", "steps": ["Send"]}, {"name": "", "steps": ["Send", "Check stock"]}]
        _result, work = self.verify({**DRAFT, "processes": processes}, source)
        brief = json.loads((work / "content-brief.json").read_text())
        self.assertEqual([good], brief["processes"])
        self.assertEqual(3, len(brief["extraction"]["discarded_processes"]))
        _result, work = self.verify(DRAFT)
        self.assertEqual([], json.loads((work / "content-brief.json").read_text())["processes"])

    def test_a_draft_without_a_topic_or_claims_or_a_source_is_refused(self) -> None:
        for draft in ({**DRAFT, "topic": " "}, {**DRAFT, "claims": []}, {"topic": "x"}):
            with self.subTest(draft), self.assertRaises(AtomSkillError):
                self.verify(draft)
        with self.assertRaises(AtomSkillError):
            self.verify(DRAFT, source="  ")


if __name__ == "__main__":
    unittest.main()
