"""The check of written deliverables against the content brief."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_adapters.media import content
from factory_adapters.media.atom_skill import AtomSkillError
from factory_core.artifacts import contract_problems
from factory_core.definitions import load_definitions

from tests.media_support import DEFINITIONS, request, sample_brief, sample_treatment

ASKED = {"schema": "atom.deliverable-request/v1", "items": [{"id": "linkedin-post", "type": "social-post", "destination": "LinkedIn", "audience": "growers", "objective": "inform", "editorial_angle": "result", "call_to_action": "Read the report"}]}
GOOD = {"id": "linkedin-post", "caption": "A six-month vineyard test used soil sensors to schedule irrigation. The pilot report recorded 18% less water use than the previous season.", "hashtags": ["irrigation"], "call_to_action": "Read the report", "source_refs": ["C1", "C2"]}


class ContentVerificationTests(unittest.TestCase):
    def verify(self, drafts: list[dict], asked: dict = ASKED) -> tuple[dict, Path]:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        files = {}
        for name, value in (("brief", sample_brief()), ("treatment", sample_treatment()), ("request", asked), ("draft", {"deliverables": drafts})):
            files[name] = root / f"{name}.json"
            files[name].write_text(json.dumps(value), encoding="utf-8")
        work = root / "w"
        work.mkdir()
        inputs = {"content-brief": files["brief"], "approved-treatment": files["treatment"], "deliverable-request": files["request"], "content-deliverables-draft": files["draft"]}
        self.root = root
        return content.content_verification(request(work, inputs), work), work

    def test_a_deliverable_that_follows_the_brief_is_rendered_as_a_file_with_a_manifest(self) -> None:
        result, work = self.verify([GOOD])
        self.assertTrue(result["verdicts"]["source-grounded"]["passed"])
        folder = work / result["outputs"]["content-deliverables"]
        self.assertTrue((folder / "linkedin-post.md").is_file())
        self.assertEqual([], contract_problems(load_definitions(DEFINITIONS, "media", "content-adaptation").artifacts["content-deliverables"], folder))

    def test_a_number_that_the_source_does_not_state_or_an_unknown_claim_is_refused(self) -> None:
        for bad in ({**GOOD, "caption": "Water use fell 40% in the pilot."}, {**GOOD, "source_refs": ["C99"]}, {**GOOD, "caption": " "}):
            with self.subTest(bad), self.assertRaises(AtomSkillError):
                self.verify([bad])

    def test_a_missing_draft_is_refused(self) -> None:
        with self.assertRaises(AtomSkillError):
            self.verify([])

    def test_nothing_asked_and_nothing_written_makes_an_empty_set(self) -> None:
        result, work = self.verify([], {"schema": "atom.deliverable-request/v1", "items": []})
        self.assertTrue((work / result["outputs"]["content-deliverables"] / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
