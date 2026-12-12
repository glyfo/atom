"""Failure paths of the Factory runtime: corrupt records, unsafe ids, torn writes, hung and noisy commands."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from factory_runtime.atom_executor import AtomCommandError, AtomExecutor
from factory_runtime.contracts import Run, StageAttempt
from factory_runtime.run_store import RunStore
from factory_runtime.safety import CorruptRecordError, InvalidIdentifierError, validate_identifier, write_text_atomic

from factory_runtime.runner import LocalRunner
from tests.test_factory_runtime import make_runner, write_inputs


def make_store(root: Path) -> tuple[RunStore, Run]:
    store = RunStore(root / "runs")
    run = store.create(Run.create("media", "newsletter-to-video", "1.0.0"))
    return store, run


class CorruptRecordTests(unittest.TestCase):
    def test_a_corrupt_run_record_raises_a_typed_error_and_a_missing_one_does_not(self) -> None:
        with TemporaryDirectory() as temporary:
            store, run = make_store(Path(temporary))
            (store.runtime_dir(run.id) / "run.json").write_text("{not json", encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                store.load(run.id)
            (store.runtime_dir(run.id) / "run.json").unlink()
            with self.assertRaises(FileNotFoundError):
                store.load(run.id)

    def test_a_record_that_is_not_an_object_is_corrupt(self) -> None:
        with TemporaryDirectory() as temporary:
            store, run = make_store(Path(temporary))
            (store.runtime_dir(run.id) / "run.json").write_text("[1, 2]", encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                store.load(run.id)

    def test_a_corrupt_attempt_record_stops_resume_and_is_never_read_as_empty(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            runner = make_runner(root)
            run = runner.start(inputs=write_inputs(root))
            attempts = sorted((runner.store.runtime_dir(run.id) / "attempts").glob("*.json"))
            self.assertTrue(attempts)
            attempts[0].write_text("{truncated", encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                runner.resume(run.id)

    def test_superseding_a_corrupt_attempt_record_raises(self) -> None:
        with TemporaryDirectory() as temporary:
            store, run = make_store(Path(temporary))
            attempt = StageAttempt.pending(run.id, "content.extract")
            path = store.write_attempt(attempt, {})
            path.write_text("garbage", encoding="utf-8")
            with self.assertRaises(CorruptRecordError):
                store.supersede_stage_attempt(run.id, "content.extract", "test")


class IdentifierTests(unittest.TestCase):
    def test_identifiers_that_become_paths_are_validated(self) -> None:
        for good in ("run-1234", "content.extract", "scene.component.build", "a_b-c"):
            self.assertEqual(validate_identifier(good, "id"), good)
        for bad in ("", "..", "../x", "a/b", "a\\b", "/abs", ".hidden", "x" * 200, "a b", "a\x00b", "a..b"):
            with self.subTest(bad=bad), self.assertRaises(InvalidIdentifierError):
                validate_identifier(bad, "id")

    def test_the_store_and_the_runner_refuse_an_unsafe_id_before_touching_the_disk(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            store, run = make_store(root)
            with self.assertRaises(InvalidIdentifierError):
                store.run_dir("../escape")
            with self.assertRaises(InvalidIdentifierError):
                store.write_attempt(StageAttempt.pending(run.id, "../x"), {})
            with self.assertRaises(InvalidIdentifierError):
                store.supersede_stage_attempt(run.id, "../*", "x")
            runner = make_runner(root)
            with self.assertRaises(InvalidIdentifierError):
                runner.retry_stage("../x", "content.extract", "x")
            with self.assertRaises(InvalidIdentifierError):
                runner.retry_stage(run.id, "../x", "x")
            self.assertEqual([path.name for path in root.iterdir()], ["runs"])


class AtomicWriteTests(unittest.TestCase):
    def test_concurrent_writers_leave_one_complete_record_and_no_temporary_file(self) -> None:
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "record.json"
            payloads = [json.dumps({"writer": index, "padding": "x" * 20000}) for index in range(12)]
            threads = [Thread(target=write_text_atomic, args=(target, payload)) for payload in payloads]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertIn(target.read_text(encoding="utf-8"), payloads)
            self.assertEqual([path.name for path in Path(temporary).iterdir()], ["record.json"])

    def test_a_failed_write_leaves_the_previous_record_and_no_temporary_file(self) -> None:
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "record.json"
            write_text_atomic(target, "old")
            with self.assertRaises(UnicodeEncodeError):
                write_text_atomic(target, "\ud800")
            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertEqual([path.name for path in Path(temporary).iterdir()], ["record.json"])

    def test_the_run_store_writes_through_the_atomic_writer(self) -> None:
        with TemporaryDirectory() as temporary:
            store, run = make_store(Path(temporary))
            store.set_status(run.id, "running")
            leftovers = [path for path in store.run_dir(run.id).rglob("*") if path.name.endswith(".tmp") or ".tmp" in path.suffixes]
            self.assertEqual(leftovers, [])
            self.assertEqual(store.load(run.id)["status"], "running")


class CommandLimitTests(unittest.TestCase):
    def executor(self, root: Path, body: str, **limits: int) -> AtomExecutor:
        script = root / "client.py"
        script.write_text(body, encoding="utf-8")
        return AtomExecutor(sys.executable, script, **limits)

    def test_a_command_that_exceeds_its_time_limit_fails_with_a_typed_error(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            executor = self.executor(root, "import time\ntime.sleep(30)\n", timeout_seconds=1)
            with self.assertRaises(AtomCommandError) as raised:
                executor.run(["slow"], cwd=root)
            self.assertIn("timed out", str(raised.exception))
            self.assertIsNotNone(raised.exception.result)

    def test_captured_output_is_bounded_and_says_it_was_cut(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            executor = self.executor(root, "import sys\nsys.stdout.write('a' * 3_000_000)\nsys.stderr.write('b' * 3_000_000)\n", max_output_bytes=1000)
            result = executor.run(["noisy"], cwd=root)
            self.assertLess(len(result.stdout), 2000)
            self.assertLess(len(result.stderr), 2000)
            self.assertIn("truncated", result.stdout)

    def test_a_quiet_command_still_returns_its_whole_output(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            result = self.executor(root, "print('ok')\n").run(["quiet"], cwd=root)
            self.assertEqual(result.stdout.strip(), "ok")
            self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()


class ProcessGroupAndPermissionTests(unittest.TestCase):
    def test_a_timeout_stops_the_processes_the_command_started(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "grandchild-ran"
            script = root / "client.py"
            script.write_text(
                "import subprocess, sys, time\n"
                f"subprocess.Popen([sys.executable, '-c', \"import time; time.sleep(4); open({str(marker)!r}, 'w').write('x')\"])\n"
                "time.sleep(60)\n", encoding="utf-8")
            executor = AtomExecutor(sys.executable, script, timeout_seconds=1)
            with self.assertRaises(AtomCommandError):
                executor.run(["go"], cwd=root)
            import time
            time.sleep(5)
            self.assertFalse(marker.exists(), "a process started by the command kept running after the timeout")

    def test_a_very_noisy_command_is_handled_and_its_output_is_bounded(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = root / "client.py"
            script.write_text("import sys\nfor _ in range(200):\n    sys.stdout.write('y' * 100000)\n    sys.stderr.write('z' * 100000)\n", encoding="utf-8")
            result = AtomExecutor(sys.executable, script, max_output_bytes=2000).run(["noisy"], cwd=root)
            self.assertLess(len(result.stdout), 4000)
            self.assertIn("truncated", result.stdout)
            self.assertIn("truncated", result.stderr)

    def test_written_records_get_the_permissions_the_umask_allows(self) -> None:
        import os
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "record.json"
            previous = os.umask(0o022)
            try:
                write_text_atomic(target, "{}")
            finally:
                os.umask(previous)
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)

    def test_a_damaged_record_inside_a_stage_is_raised_and_not_reported_as_a_stage_failure(self) -> None:
        class Damaged(LocalRunner):
            def _run_stage(self, run: Run, stage_id: str) -> None:
                raise CorruptRecordError("a record is damaged")

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            base = make_runner(root)
            runner = Damaged(base.definitions, base.line, base.binding, base.store, base.artifacts, base.atom)
            with self.assertRaises(CorruptRecordError):
                runner.start(inputs=write_inputs(root))
            self.assertEqual(list((base.store.root).rglob("attempts/*-content.extract.json")) and [path for path in base.store.root.rglob("attempts/*.json") if json.loads(path.read_text(encoding="utf-8"))["attempt"]["status"] == "failed"], [])
