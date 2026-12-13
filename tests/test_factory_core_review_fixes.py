"""Defects found by the review of the branches, each with the case that showed it."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest

from factory_core.artifacts import FileArtifactStore, sha256_of
from factory_core.coordinator import DefinitionChangedError, RunStateError
from factory_core.definitions import DefinitionError, load_definitions
from factory_core.executors.process import run_process
from factory_core.safety import create_text_exclusive, write_text_atomic

from tests.test_factory_core_scenarios import FIXTURE, Rig, rig_in


class RunIdentityTests(unittest.TestCase):
    def test_a_run_id_that_exists_cannot_be_started_again(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        before = len(rig.records.run_history(run_id))
        with self.assertRaises(RunStateError):
            rig.coordinator.start({"brief": rig.brief}, run_id=run_id)
        self.assertEqual(len(rig.records.run_history(run_id)), before)
        self.assertEqual(rig.records.latest_run(run_id)["status"], "done")

    def test_polling_a_waiting_run_adds_no_revisions(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        history = len(rig.records.run_history(run_id))
        for _ in range(5):
            rig.coordinator.advance(run_id)
        self.assertEqual(len(rig.records.run_history(run_id)), history)

    def test_a_wait_that_ends_is_cleared_in_the_history_and_a_rerun_checks_the_definition(self) -> None:
        rig = rig_in(self)
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        rig.approve()
        rig.coordinator.advance(run_id)
        statuses = [(record["status"], "wait_reason" in record) for record in rig.records.run_history(run_id)]
        self.assertEqual(statuses, [("requested", False), ("running", False), ("running", True), ("running", False), ("done", False)])
        other = rig_in(self)
        run = other.start()
        other.coordinator.advance(run)
        changed = other.root / "definitions"
        shutil.copytree(FIXTURE, changed)
        stage = changed / "factories/toy/stages/outline.make.yaml"
        stage.write_text(stage.read_text(encoding="utf-8").replace("with sections", "with many sections"), encoding="utf-8")
        with self.assertRaises(DefinitionChangedError):
            other.build(load_definitions(changed, "toy", "brief-to-package")).rerun_stage(run, "outline.make", "x")


class ArtifactStoreTests(unittest.TestCase):
    def test_a_half_written_instance_is_never_seen_and_is_cleaned_when_it_is_old(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.json"
            source.write_text(json.dumps({"a": 1}), encoding="utf-8")
            store = FileArtifactStore(root / "store")
            ref = store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "t"}, "passed")
            leftover = root / "store" / "instances" / ".staging-crashed"
            (leftover / "data").mkdir(parents=True)
            (leftover / "data" / "partial").write_text("half", encoding="utf-8")
            self.assertEqual(sorted(path.name for path in (root / "store" / "instances").iterdir() if not path.name.startswith(".")), [ref.artifact_id])
            old = time.time() - 7200
            os.utime(leftover, (old, old))
            FileArtifactStore(root / "store")
            self.assertFalse(leftover.exists())

    def test_many_writers_of_the_same_content_get_one_instance_and_no_error(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.json"
            source.write_text(json.dumps({"a": 1}), encoding="utf-8")
            store = FileArtifactStore(root / "store")
            results: list[object] = []

            def put() -> None:
                try:
                    results.append(store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "t"}, "passed").artifact_id)
                except Exception as error:  # noqa: BLE001 - the test reports whatever a writer raised
                    results.append(error)

            threads = [Thread(target=put) for _ in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual({item for item in results if isinstance(item, str)}, {results[0]})
            self.assertEqual([item for item in results if not isinstance(item, str)], [])

    def test_stored_content_is_read_only_so_that_a_link_cannot_be_used_to_change_it(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.json"
            source.write_text("{}", encoding="utf-8")
            store = FileArtifactStore(root / "store")
            ref = store.put("run-1", "outline", "1.0.0", source, {"kind": "imported", "source": "t"}, "passed")
            self.assertEqual(store.resolve(ref).stat().st_mode & 0o777, 0o444)
            with self.assertRaises(PermissionError):
                store.resolve(ref).write_text("changed", encoding="utf-8")


class DefinitionPathTests(unittest.TestCase):
    def copy(self, temporary: str) -> Path:
        copy = Path(temporary) / "d"
        shutil.copytree(FIXTURE, copy)
        return copy

    def test_ids_from_a_file_cannot_point_outside_the_definitions(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = self.copy(temporary)
            (Path(temporary) / "x.yaml").write_text("id: x\nversion: 1.0.0\n", encoding="utf-8")
            line = copy / "factories/toy/lines/brief-to-package.yaml"
            line.write_text(line.read_text(encoding="utf-8").replace("  - outline.make\n", "  - ../../../../x\n", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("Invalid Stage id" in problem for problem in raised.exception.problems))

    def test_the_id_inside_a_file_must_be_the_name_it_is_stored_under(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = self.copy(temporary)
            stage = copy / "factories/toy/stages/outline.make.yaml"
            stage.write_text(stage.read_text(encoding="utf-8").replace("id: outline.make", "id: outline.other", 1), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("is not 'outline.make'" in problem for problem in raised.exception.problems))

    def test_a_skill_entrypoint_cannot_leave_its_directory(self) -> None:
        with TemporaryDirectory() as temporary:
            copy = self.copy(temporary)
            (Path(temporary) / "secret.md").write_text("private text", encoding="utf-8")
            skill = copy / "skills/toy/draft.compose/skill.yaml"
            skill.write_text(skill.read_text(encoding="utf-8").replace("entrypoint: SKILL.md", "entrypoint: ../../../../secret.md"), encoding="utf-8")
            with self.assertRaises(DefinitionError) as raised:
                load_definitions(copy, "toy", "brief-to-package")
            self.assertTrue(any("leaves the Skill directory" in problem for problem in raised.exception.problems))


class ProcessAndRecordTests(unittest.TestCase):
    def test_a_timeout_stops_the_processes_the_command_started(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "grandchild-ran"
            code = ("import subprocess, sys, time\n"
                    f"subprocess.Popen([sys.executable, '-c', \"import time; time.sleep(4); open({str(marker)!r}, 'w').write('x')\"])\n"
                    "time.sleep(60)\n")
            self.assertTrue(run_process([sys.executable, "-c", code], cwd=root, timeout_seconds=1).timed_out)
            time.sleep(5)
            self.assertFalse(marker.exists(), "a process started by the command kept running after the timeout")

    def test_a_noisy_command_is_bounded_as_it_runs_and_a_large_input_is_delivered(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            code = "import sys\ndata = sys.stdin.read()\nfor _ in range(100):\n    sys.stdout.write('y' * 100000)\nsys.stdout.write(str(len(data)))\n"
            result = run_process([sys.executable, "-c", code], cwd=root, stdin_text="x" * 3_000_000, max_output_bytes=2000)
            self.assertLess(len(result.stdout), 4000)
            self.assertTrue(result.stdout.endswith("3000000"))
            self.assertIn("truncated", result.stdout)

    def test_a_volume_without_hard_links_still_gets_an_exclusive_create(self) -> None:
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "record.json"
            original = os.link

            def no_links(*arguments: object, **keywords: object) -> None:
                raise OSError(1, "Operation not permitted")

            os.link = no_links  # type: ignore[assignment]
            try:
                create_text_exclusive(target, "first")
                with self.assertRaises(FileExistsError):
                    create_text_exclusive(target, "second")
            finally:
                os.link = original
            self.assertEqual(target.read_text(encoding="utf-8"), "first")
            self.assertEqual([path.name for path in Path(temporary).iterdir()], ["record.json"])

    def test_created_and_written_records_get_the_permissions_the_umask_allows(self) -> None:
        with TemporaryDirectory() as temporary:
            previous = os.umask(0o022)
            try:
                create_text_exclusive(Path(temporary) / "a.json", "{}")
                write_text_atomic(Path(temporary) / "b.json", "{}")
            finally:
                os.umask(previous)
            for name in ("a.json", "b.json"):
                self.assertEqual((Path(temporary) / name).stat().st_mode & 0o777, 0o644, name)


if __name__ == "__main__":
    unittest.main()
