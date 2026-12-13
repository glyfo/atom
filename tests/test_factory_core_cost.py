"""What a Skill reports as cost and tokens reaches the Attempt record, and what it does not report stays absent."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace

from factory_core.executors.agent import ClaudeCodeCli, CodexCli
from factory_core.executors.process import ProcessResult
from factory_core.executors.results import ExecutorOutputError, parse_result
from tests.test_factory_core_scenarios import Rig, rig_in

from pathlib import Path
from tempfile import TemporaryDirectory


class CostInTheRecordsTests(unittest.TestCase):
    def test_a_reported_cost_and_tokens_are_recorded_and_an_unreported_one_is_absent(self) -> None:
        rig = rig_in(self)
        rig.approve()
        original_outline, original_draft = rig.logic_behaviour["outline.structure"], rig.agent_behaviour
        rig.logic_behaviour["outline.structure"] = lambda request: replace(original_outline(request), cost={"amount": 0.0, "currency": "USD"})
        rig.agent_behaviour = lambda request: replace(original_draft(request), cost={"amount": 0.0475, "currency": "USD"}, tokens={"input": 120, "output": 30})
        run_id = rig.start()
        self.assertEqual("done", rig.coordinator.advance(run_id)["status"])
        outline = rig.records.attempts(run_id, "outline.make")[0]
        draft = rig.records.attempts(run_id, "draft.write")[0]
        package = rig.records.attempts(run_id, "package.build")[0]
        self.assertEqual({"amount": 0.0, "currency": "USD"}, outline["cost"])
        self.assertNotIn("tokens", outline)
        self.assertEqual(({"amount": 0.0475, "currency": "USD"}, {"input": 120, "output": 30}), (draft["cost"], draft["tokens"]))
        self.assertNotIn("cost", package)
        self.assertNotIn("tokens", package)


class ReportedUsageTests(unittest.TestCase):
    def test_a_command_result_may_carry_a_cost_and_tokens(self) -> None:
        with TemporaryDirectory() as directory:
            result = parse_result({"outputs": {}, "cost": {"amount": 2, "currency": "EUR"}, "tokens": {"input": 3, "output": 4}}, Path(directory))
        self.assertEqual(({"amount": 2.0, "currency": "EUR"}, {"input": 3, "output": 4}), (result.cost, result.tokens))

    def test_a_malformed_cost_or_tokens_is_refused(self) -> None:
        with TemporaryDirectory() as directory:
            for bad in ({"cost": {"amount": -1, "currency": "USD"}}, {"cost": {"amount": 1}}, {"cost": {"amount": True, "currency": "USD"}}, {"cost": 3},
                        {"tokens": {"input": 1}}, {"tokens": {"input": 1.5, "output": 2}}, {"tokens": {"input": -1, "output": 2}}):
                with self.subTest(bad), self.assertRaises(ExecutorOutputError):
                    parse_result({"outputs": {}, **bad}, Path(directory))

    def test_the_claude_cli_reports_what_the_envelope_says_and_codex_reports_nothing(self) -> None:
        envelope = {"total_cost_usd": 0.05, "usage": {"input_tokens": 2, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 10, "output_tokens": 7}}
        process = ProcessResult(0, json.dumps(envelope), "", False)
        self.assertEqual(({"amount": 0.05, "currency": "USD"}, {"input": 112, "output": 7}), ClaudeCodeCli().usage(process))
        self.assertEqual((None, None), ClaudeCodeCli().usage(ProcessResult(0, "not json", "", False)))
        self.assertEqual((None, None), ClaudeCodeCli().usage(ProcessResult(0, json.dumps({"is_error": False}), "", False)))
        self.assertEqual((None, None), CodexCli().usage(process))


if __name__ == "__main__":
    unittest.main()
