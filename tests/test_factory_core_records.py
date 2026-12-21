"""The schema validator and the append-only record store of factory_core."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from factory_core.records import AttemptExistsError, AttemptRecord, InvalidRecordError, RecordStore, RevisionConflictError, RunRecord, StageExecutionRecord
from factory_core.safety import CorruptRecordError, InvalidIdentifierError
from factory_core.schema import SCHEMA_DIRECTORY, load_schema, unsupported_keywords, validate


def run_record(status: str = "requested", **extra: object) -> RunRecord:
    record: dict[str, object] = {
        "id": "run-1", "factory": "example", "factory_version": "1.0.0", "line": "line-a", "line_version": "1.0.0",
        "status": status, "definition_digest": "a" * 64, "inputs": ["brief-1"], "started_at": "2026-12-12T10:00:00Z",
    }
    record.update(extra)
    return record  # type: ignore[return-value]


def attempt_record(number: int = 1) -> AttemptRecord:
    return {  # type: ignore[return-value]
        "run": "run-1", "stage": "plan.design", "number": number, "outcome": "accepted", "inputs": ["brief-1"], "outputs": ["plan-1"],
        "started_at": "2026-12-12T10:01:00Z", "executors": [{"executor": "logic", "result": "plan written"}],
    }


class SchemaValidatorTests(unittest.TestCase):
    def test_every_core_schema_uses_only_keywords_the_validator_evaluates(self) -> None:
        for path in sorted(SCHEMA_DIRECTORY.glob("*.schema.json")):
            self.assertEqual(unsupported_keywords(json.loads(path.read_text(encoding="utf-8"))), set(), path.name)

    def test_the_validator_evaluates_the_keywords_of_the_subset(self) -> None:
        cases = [
            ({"type": "integer", "minimum": 1}, [1, 5], [0, True, "1", 1.5]),
            ({"type": "number", "maximum": 1}, [0.5, 1], [1.5, "x"]),
            ({"type": "string", "pattern": "^a+$", "maxLength": 3}, ["aa"], ["b", "aaaa", 1]),
            ({"enum": ["a", "b"]}, ["a"], ["c"]),
            ({"const": 1}, [1], [True, 2]),
            ({"type": "array", "minItems": 1, "uniqueItems": True, "items": {"type": "string"}}, [["a"]], [[], ["a", "a"], [1]]),
            ({"oneOf": [{"type": "string"}, {"type": "integer"}]}, ["a", 1], [None, 1.5]),
            ({"anyOf": [{"type": "string"}, {"type": "integer"}]}, ["a"], [None]),
            ({"allOf": [{"type": "string"}, {"minLength": 2}]}, ["ab"], ["a"]),
            ({"not": {"type": "string"}}, [1], ["a"]),
            ({"type": "object", "required": ["a"], "properties": {"a": {"type": "string"}}, "additionalProperties": False}, [{"a": "x"}], [{}, {"a": 1}, {"a": "x", "b": 1}]),
        ]
        for schema, good, bad in cases:
            for value in good:
                self.assertEqual(validate(value, schema), [], (schema, value))
            for value in bad:
                self.assertTrue(validate(value, schema), (schema, value))

    def test_an_unsupported_keyword_is_reported(self) -> None:
        self.assertEqual(unsupported_keywords({"type": "object", "properties": {"a": {"if": {}}}}), {"if"})

    def test_a_record_that_the_core_schemas_reject_is_rejected_here_too(self) -> None:
        self.assertEqual(validate(run_record(), load_schema("run")), [])
        self.assertTrue(validate(run_record(status="awaiting_approval"), load_schema("run")))


class RecordStoreTests(unittest.TestCase):
    def test_a_change_of_state_is_a_new_revision_and_the_earlier_ones_are_untouched(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            self.assertEqual(store.append_run(run_record("requested")), 1)
            first = (Path(temporary) / "run-1/records/run/000001.json").read_bytes()
            self.assertEqual(store.append_run(run_record("running", wait_reason="plan_approval")), 2)
            self.assertEqual(store.append_run(run_record("done", ended_at="2026-12-12T10:05:00Z")), 3)
            self.assertEqual([record["status"] for record in store.run_history("run-1")], ["requested", "running", "done"])
            self.assertEqual(store.latest_run("run-1")["status"], "done")
            self.assertEqual((Path(temporary) / "run-1/records/run/000001.json").read_bytes(), first)

    def test_an_invalid_record_is_refused_and_nothing_is_written(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            with self.assertRaises(InvalidRecordError) as raised:
                store.append_run(run_record(status="waiting"))
            self.assertTrue(raised.exception.problems)
            self.assertEqual(list(Path(temporary).iterdir()), [])

    def test_stage_executions_and_attempts_are_kept_apart_and_attempts_are_written_once(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            stage: StageExecutionRecord = {"run": "run-1", "stage": "plan.design", "stage_version": "1.0.0", "status": "running", "attempts": 1}
            store.append_stage_execution(stage)
            store.append_stage_execution({**stage, "status": "done"})  # type: ignore[typeddict-item]
            self.assertEqual(store.latest_stage_execution("run-1", "plan.design")["status"], "done")  # type: ignore[index]
            self.assertIsNone(store.latest_stage_execution("run-1", "other.stage"))
            store.write_attempt(attempt_record(1))
            store.write_attempt(attempt_record(2))
            with self.assertRaises(AttemptExistsError):
                store.write_attempt(attempt_record(1))
            self.assertEqual([record["number"] for record in store.attempts("run-1", "plan.design")], [1, 2])

    def test_concurrent_writers_never_lose_or_overwrite_a_revision(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            results: list[object] = []

            def write(index: int) -> None:
                try:
                    results.append(store.append_run(run_record("running", inputs=[f"in-{index}"])))
                except RevisionConflictError as error:
                    results.append(error)

            threads = [Thread(target=write, args=(index,)) for index in range(16)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            revisions = [value for value in results if isinstance(value, int)]
            self.assertEqual(len(revisions), len(set(revisions)))
            history = store.run_history("run-1")
            self.assertEqual(len(history), len(revisions))
            self.assertTrue(revisions)

    def test_a_damaged_or_non_conforming_revision_is_an_error_and_never_empty(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            store.append_run(run_record())
            path = Path(temporary) / "run-1/records/run/000001.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                store.latest_run("run-1")
            path.write_text(json.dumps({"id": "run-1"}), encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                store.latest_run("run-1")

    def test_an_unknown_run_is_not_found_and_unsafe_ids_are_refused(self) -> None:
        with TemporaryDirectory() as temporary:
            store = RecordStore(Path(temporary))
            with self.assertRaises(FileNotFoundError):
                store.latest_run("run-9")
            with self.assertRaises(InvalidIdentifierError):
                store.run_history("../x")
            with self.assertRaises(InvalidIdentifierError):
                store.attempts("run-1", "../x")


if __name__ == "__main__":
    unittest.main()
