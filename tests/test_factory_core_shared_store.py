"""The store that all the Runs share: content kept once, results carried forward by reference, and Runs that start from other Runs."""

from __future__ import annotations

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest

from factory_core.artifacts import FileArtifactStore
from factory_core.coordinator import RunStateError
from factory_core.ports import ArtifactRef

from tests.test_factory_core_scenarios import rig_in

ORIGIN = {"kind": "imported", "source": "test"}


def objects(root: Path) -> list[Path]:
    return sorted(path for path in (root / "objects").iterdir() if not path.name.startswith("."))


class SharedStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.store = FileArtifactStore(self.root / "store")

    def file(self, name: str, text: str = "content") -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_same_bytes_are_kept_once_whatever_the_type_the_name_or_the_run(self) -> None:
        first = self.store.put("run-1", "video", "1.0.0", self.file("a/video.mp4", "bytes"), ORIGIN, "passed")
        second = self.store.put("run-2", "approved-video", "1.0.0", self.file("b/final cut.mp4", "bytes"), {"kind": "direct", "producer": "a person"}, "passed")
        self.assertNotEqual(first.artifact_id, second.artifact_id)
        self.assertEqual(len(objects(self.root / "store")), 1)
        one, two = self.store.resolve(first), self.store.resolve(second)
        self.assertEqual((one.name, two.name), ("video.mp4", "final cut.mp4"))
        self.assertEqual(one.stat().st_ino, two.stat().st_ino)
        self.assertEqual(one.stat().st_ino, objects(self.root / "store")[0].stat().st_ino)

    def test_a_directory_shares_the_files_it_has_in_common_with_other_content(self) -> None:
        video = self.store.put("run-1", "video", "1.0.0", self.file("v/video.mp4", "big video"), ORIGIN, "passed")
        package = self.root / "package"
        self.file("package/video.mp4", "big video")
        self.file("package/subtitles.srt", "text")
        before = len(objects(self.root / "store"))
        ref = self.store.put("run-1", "video-package", "1.0.0", package, ORIGIN, "passed")
        self.assertEqual(len(objects(self.root / "store")) - before, 1)
        self.assertEqual((self.store.resolve(ref) / "video.mp4").stat().st_ino, self.store.resolve(video).stat().st_ino)
        self.assertTrue(self.store.verify(ref))

    def test_a_derived_instance_is_a_record_over_the_same_content_and_copies_nothing(self) -> None:
        video = self.store.put("run-1", "video", "1.0.0", self.file("v/video.mp4", "big video"), ORIGIN, "passed")
        before = objects(self.root / "store")
        approved = self.store.derive(video, "approved-video", "1.0.0", {"kind": "direct", "producer": "a person"}, "passed")
        self.assertEqual(objects(self.root / "store"), before)
        self.assertEqual(self.store.resolve(approved).stat().st_ino, self.store.resolve(video).stat().st_ino)
        self.assertEqual((approved.type, approved.sha256, self.store.resolve(approved).name), ("approved-video", video.sha256, "video.mp4"))
        self.assertTrue(self.store.verify(approved))

    def test_a_derived_directory_shares_every_file(self) -> None:
        folder = self.root / "folder"
        self.file("folder/a.txt", "one")
        self.file("folder/sub/b.txt", "two")
        ref = self.store.put("run-1", "review", "1.0.0", folder, ORIGIN, "passed")
        derived = self.store.derive(ref, "approved-review", "1.0.0", {"kind": "direct", "producer": "a person"}, "passed")
        self.assertEqual(len(objects(self.root / "store")), 2)
        self.assertEqual(derived.sha256, ref.sha256)
        self.assertEqual((self.store.resolve(derived) / "sub" / "b.txt").stat().st_ino, (self.store.resolve(ref) / "sub" / "b.txt").stat().st_ino)
        self.assertTrue(self.store.verify(derived))

    def test_the_same_content_with_the_same_origin_is_one_instance_for_every_run(self) -> None:
        source = self.file("a.json", "{}")
        first = self.store.put("run-1", "outline", "1.0.0", source, ORIGIN, "passed")
        second = self.store.put("run-2", "outline", "1.0.0", source, ORIGIN, "passed")
        self.assertEqual((first.artifact_id, first.sha256, first.location), (second.artifact_id, second.sha256, second.location))
        self.assertEqual(len(list((self.root / "store" / "instances").iterdir())), 1)

    def test_the_stored_content_is_read_only_and_a_disk_that_cannot_link_gets_a_read_only_copy(self) -> None:
        ref = self.store.put("run-1", "video", "1.0.0", self.file("v.mp4", "bytes"), ORIGIN, "passed")
        self.assertEqual(self.store.resolve(ref).stat().st_mode & 0o777, 0o444)
        original = os.link

        def refuse(*arguments: object, **keywords: object) -> None:
            raise OSError(18, "Invalid cross-device link")

        os.link = refuse  # type: ignore[assignment]
        try:
            copied = self.store.put("run-1", "thumbnail", "1.0.0", self.file("w.png", "other"), ORIGIN, "passed")
        finally:
            os.link = original
        self.assertEqual(self.store.resolve(copied).read_text(encoding="utf-8"), "other")
        self.assertEqual(self.store.resolve(copied).stat().st_mode & 0o777, 0o444)
        self.assertTrue(self.store.verify(copied))

    def test_remembered_checking_skips_the_hash_of_a_file_that_did_not_change_and_notices_a_change(self) -> None:
        ref = self.store.put("run-1", "outline", "1.0.0", self.file("a.json", "aaaa"), ORIGIN, "passed")
        path = self.store.resolve(ref)
        stat = path.stat()
        os.chmod(path, 0o644)
        path.write_text("bbbb", encoding="utf-8")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertTrue(self.store.verify(ref), "a change that keeps size, time and inode is the case that remembering trusts")
        self.assertFalse(FileArtifactStore(self.root / "store").verify(ref), "a store that has not seen the file hashes it")
        strict = FileArtifactStore(self.root / "store", verification="always")
        self.assertFalse(strict.verify(ref))
        path.write_text("longer than before", encoding="utf-8")
        self.assertFalse(self.store.verify(ref), "a change of size is always noticed")

    def test_always_checking_hashes_every_time(self) -> None:
        strict = FileArtifactStore(self.root / "store", verification="always")
        ref = strict.put("run-1", "outline", "1.0.0", self.file("a.json", "aaaa"), ORIGIN, "passed")
        path = strict.resolve(ref)
        stat = path.stat()
        os.chmod(path, 0o644)
        path.write_text("bbbb", encoding="utf-8")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertFalse(strict.verify(ref))
        with self.assertRaises(ValueError):
            FileArtifactStore(self.root / "other", verification="sometimes")

    def test_many_writers_of_the_same_directory_make_one_instance_and_leave_no_staging(self) -> None:
        self.file("folder/a.txt", "one")
        self.file("folder/b.txt", "two")
        results: list[object] = []

        def put() -> None:
            try:
                results.append(self.store.put("run-1", "review", "1.0.0", self.root / "folder", ORIGIN, "passed").artifact_id)
            except Exception as error:  # noqa: BLE001 - the test reports whatever a writer raised
                results.append(error)

        threads = [Thread(target=put) for _ in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual({item for item in results if isinstance(item, str)}, {results[0]})
        self.assertEqual([item for item in results if not isinstance(item, str)], [])
        self.assertEqual([path.name for path in (self.root / "store" / "instances").iterdir()], [results[0]])
        self.assertEqual(len(objects(self.root / "store")), 2)
        self.assertEqual([path for path in (self.root / "store" / "objects").iterdir() if path.name.startswith(".")], [])

    def test_the_producer_of_an_instance_is_the_run_in_its_origin(self) -> None:
        ref = self.store.put("run-1", "outline", "1.0.0", self.file("a.json", "{}"), {"factory_version": "1.0.0", "line": "l", "stage": "s", "run": "run-7"}, "passed")
        self.assertEqual(self.store.get("run-9", ref.artifact_id).run_id, "run-7")
        self.assertEqual(self.store.record(ref.artifact_id)["produced_by"]["run"], "run-7")
        with self.assertRaises(FileNotFoundError):
            self.store.record("outline-unknown")


class SharedAcrossRunsTests(unittest.TestCase):
    def test_a_run_can_start_from_an_instance_that_another_run_made_and_keeps_its_origin(self) -> None:
        rig = rig_in(self)
        rig.approve()
        first = rig.start()
        rig.coordinator.advance(first)
        outline = rig.artifacts.get(first, rig.records.attempts(first, "outline.make")[0]["outputs"][0])
        brief = rig.artifacts.get(first, rig.records.latest_run(first)["inputs"][0])
        second = rig.coordinator.start({"brief": brief}, run_id="run-2")
        self.assertEqual(rig.records.latest_run(second)["inputs"], [brief.artifact_id])
        self.assertEqual(len(list((rig.root / "store" / "instances").glob("brief-*"))), 1)
        self.assertEqual(rig.coordinator.advance(second)["status"], "done")
        self.assertEqual(rig.artifacts.record(outline.artifact_id)["produced_by"]["run"], first)

    def test_a_reference_that_cannot_be_used_is_refused_before_the_run_exists(self) -> None:
        rig = rig_in(self)
        rig.approve()
        first = rig.start()
        rig.coordinator.advance(first)
        brief = rig.artifacts.get(first, rig.records.latest_run(first)["inputs"][0])
        outline = rig.artifacts.get(first, rig.records.attempts(first, "outline.make")[0]["outputs"][0])
        bad = {
            "wrong type": outline,
            "older major": ArtifactRef(brief.run_id, brief.artifact_id, brief.type, "0.9.0", brief.location, brief.sha256, brief.validation),
            "failed validation": ArtifactRef(brief.run_id, brief.artifact_id, brief.type, brief.type_version, brief.location, brief.sha256, "failed"),
            "other digest": ArtifactRef(brief.run_id, brief.artifact_id, brief.type, brief.type_version, brief.location, "0" * 64, brief.validation),
        }
        for name, ref in bad.items():
            with self.subTest(name), self.assertRaises(RunStateError):
                rig.coordinator.start({"brief": ref}, run_id=f"run-{name.replace(' ', '-')}")
            with self.assertRaises(FileNotFoundError):
                rig.records.latest_run(f"run-{name.replace(' ', '-')}")

    def test_an_approval_costs_no_new_content_in_a_whole_run(self) -> None:
        rig = rig_in(self)
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        draft = rig.artifacts.get(run_id, rig.records.attempts(run_id, "draft.write")[0]["outputs"][0])
        approved = rig.artifacts.get(run_id, rig.records.attempts(run_id, "draft.review")[0]["outputs"][0])
        self.assertEqual((approved.type, approved.sha256), ("approved-draft", draft.sha256))
        self.assertEqual(rig.artifacts.resolve(approved).stat().st_ino, rig.artifacts.resolve(draft).stat().st_ino)
        digests = {rig.artifacts.get(run_id, path.name).sha256 for path in (rig.root / "store" / "instances").iterdir()}
        self.assertEqual(len(objects(rig.root / "store")), len(digests))

    def test_a_carried_forward_result_is_not_read_again(self) -> None:
        rig = rig_in(self)
        reads: list[str] = []
        original = rig.artifacts._ingest_file

        def counting(source: Path) -> str:
            reads.append(source.name)
            return original(source)

        rig.artifacts._ingest_file = counting  # type: ignore[method-assign]
        rig.approve()
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.records.latest_run(run_id)["status"], "done")
        self.assertEqual(sorted(reads), ["brief.json", "draft.json", "outline.json", "package.json"])

    def test_the_workspace_of_an_accepted_attempt_can_be_removed_and_the_one_of_a_failed_attempt_is_kept(self) -> None:
        from factory_core.coordinator import Coordinator, Executors, RecoveryPolicy
        from factory_core.ports import CriterionVerdict, SkillResult

        rig = rig_in(self, policy=RecoveryPolicy(max_attempts=1))
        rig.approve()
        rig.coordinator = Coordinator(rig.snapshot, rig.records, rig.artifacts, Executors(logic=rig, agent=rig, human=rig), rig.clock, rig.root / "work", rig.policy, keep_workspaces=False)  # type: ignore[arg-type]
        run_id = rig.start()
        rig.coordinator.advance(run_id)
        self.assertEqual(rig.records.latest_run(run_id)["status"], "done")
        self.assertEqual([path for path in (rig.root / "work" / run_id).rglob("*") if path.is_file()], [])
        failing = rig_in(self)
        failing.logic_behaviour["outline.structure"] = lambda request: SkillResult({"outline": failing.write(request, "outline", {"sections": []})}, [CriterionVerdict("outline-has-sections", False)])
        failing.coordinator = Coordinator(failing.snapshot, failing.records, failing.artifacts, Executors(logic=failing, agent=failing, human=failing), failing.clock, failing.root / "work", failing.policy, keep_workspaces=False)  # type: ignore[arg-type]
        failed = failing.start()
        failing.coordinator.advance(failed)
        self.assertTrue(any(path.is_file() for path in (failing.root / "work" / failed).rglob("*")))

    def test_two_runs_on_the_same_input_share_everything_they_have_in_common(self) -> None:
        rig = rig_in(self)
        rig.approve()
        for run in ("run-a", "run-b"):
            rig.coordinator.start({"brief": rig.brief}, run_id=run)
            rig.coordinator.advance(run)
        self.assertEqual(rig.records.latest_run("run-a")["status"], "done")
        self.assertEqual(rig.records.latest_run("run-b")["status"], "done")
        content = sorted(path.name for path in (rig.root / "store" / "objects").iterdir())
        self.assertEqual(len(content), len(set(content)))
        self.assertEqual(len(content), 4)


if __name__ == "__main__":
    unittest.main()
