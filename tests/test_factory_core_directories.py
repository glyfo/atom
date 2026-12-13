"""Directory Artifacts: a tree digest, a contract that lists files, and an immutable copy."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from factory_core.artifacts import FileArtifactStore, contract_problems, sha256_of, tree_files
from factory_core.definitions import ArtifactDefinition


def tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class DirectoryArtifactTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)

    def test_the_digest_covers_names_and_content_and_not_the_order_of_creation(self) -> None:
        first = tree(self.root / "a", {"x.txt": "1", "sub/y.txt": "2"})
        second = tree(self.root / "b", {"sub/y.txt": "2", "x.txt": "1"})
        self.assertEqual(sha256_of(first), sha256_of(second))
        self.assertNotEqual(sha256_of(first), sha256_of(tree(self.root / "c", {"x.txt": "1", "sub/y.txt": "3"})))
        self.assertNotEqual(sha256_of(first), sha256_of(tree(self.root / "d", {"x.txt": "1", "sub/z.txt": "2"})))

    def test_a_link_is_never_followed_or_counted(self) -> None:
        folder = tree(self.root / "a", {"x.txt": "1"})
        outside = self.root / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        before = sha256_of(folder)
        (folder / "link.txt").symlink_to(outside)
        self.assertEqual(sha256_of(folder), before)
        self.assertEqual([path.name for path in tree_files(folder)], ["x.txt"])

    def test_the_contract_of_a_directory_lists_the_files_it_must_hold(self) -> None:
        definition = ArtifactDefinition("source", "1.0.0", "directory", ("brief.json",), {})
        self.assertEqual(contract_problems(definition, tree(self.root / "ok", {"brief.json": "{}", "other.txt": "x"})), [])
        self.assertEqual(contract_problems(definition, tree(self.root / "no", {"other.txt": "x"})), ["missing required file 'brief.json'"])
        self.assertTrue(contract_problems(definition, self.root / "absent"))
        (self.root / "empty").mkdir()
        self.assertTrue(contract_problems(definition, self.root / "empty"))

    def test_a_stored_directory_is_a_copy_that_does_not_follow_the_source_and_is_verified(self) -> None:
        source = tree(self.root / "source", {"a.txt": "one", "dir/b.txt": "two"})
        store = FileArtifactStore(self.root / "store")
        ref = store.put("run-1", "source", "1.0.0", source, {"kind": "imported", "source": "test"}, "passed")
        (source / "a.txt").write_text("changed after storing", encoding="utf-8")
        self.assertTrue(store.verify(ref))
        self.assertEqual((store.resolve(ref) / "a.txt").read_text(encoding="utf-8"), "one")
        (store.resolve(ref) / "dir" / "b.txt").write_text("tampered", encoding="utf-8")
        self.assertFalse(store.verify(ref))

    def test_storing_the_same_directory_twice_gives_one_instance(self) -> None:
        source = tree(self.root / "source", {"a.txt": "one"})
        store = FileArtifactStore(self.root / "store")
        origin = {"kind": "imported", "source": "test"}
        self.assertEqual(store.put("run-1", "source", "1.0.0", source, origin, "passed"), store.put("run-1", "source", "1.0.0", source, origin, "passed"))


if __name__ == "__main__":
    unittest.main()
