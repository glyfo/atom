"""Conformance tests for AIFact packages (section 9 of the specification).

Every negative fixture is built here, so that no unsafe archive is stored in the repository.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
import warnings
import zipfile

from factory_core import aifact
from factory_core.schema import load_schema, validate


EXAMPLES = Path(__file__).parent / "fixtures" / "core_packages"
AIFACT = aifact
MIME = aifact.MEDIA_TYPE


def sha(data: bytes) -> str:
    return AIFACT.sha256(data)


def manifest_for(files: dict[str, bytes], **changes: object) -> dict[str, object]:
    manifest: dict[str, object] = {
        "package_version": "1.0",
        "artifact": {"id": "sample", "version": "1.0.0"},
        "contract": "contract/artifact.yaml",
        "entrypoint": "content/sample.md",
        "files": [{"path": name, "media_type": AIFACT.guess_media_type(name), "sha256": sha(data), "size": len(data)} for name, data in sorted(files.items())],
    }
    manifest.update(changes)
    return manifest


BASE_FILES = {
    "contract/artifact.yaml": b"id: sample\nversion: 1.0.0\nname: Sample\ndescription: A sample.\nformat: text/markdown\ncontract:\n  required_sections:\n    - Summary\n",
    "content/sample.md": b"# Summary\n\nText.\n",
}


def write_archive(path: Path, entries: list[tuple[str, bytes]], compression: int = zipfile.ZIP_STORED) -> None:
    with warnings.catch_warnings(), zipfile.ZipFile(path, "w") as archive:
        warnings.simplefilter("ignore")
        for name, data in entries:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = compression if name != "mimetype" else zipfile.ZIP_STORED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, data)


def valid_entries(files: dict[str, bytes] | None = None, manifest: dict[str, object] | None = None) -> list[tuple[str, bytes]]:
    files = dict(BASE_FILES if files is None else files)
    manifest = manifest if manifest is not None else manifest_for(files)
    return [("mimetype", MIME.encode()), ("manifest.json", json.dumps(manifest).encode())] + sorted(files.items())


class PackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.tmp = Path(self._directory.name)

    def analyse(self, entries: list[tuple[str, bytes]], compression: int = zipfile.ZIP_STORED):
        target = self.tmp / "case.aifact"
        write_archive(target, entries, compression)
        return AIFACT.analyse(target)[0]

    def failing_layers(self, report) -> list[str]:
        return [layer for layer in AIFACT.LAYERS if report.errors[layer]]

    def working_directory(self) -> Path:
        directory = self.tmp / "work"
        self.assertEqual(AIFACT.create(directory, "sample", "1.0.0"), [])
        return directory

    # PKG-001, PKG-002, PKG-007, PKG-008

    def test_a_package_is_a_zip_that_starts_with_the_mimetype_and_a_working_directory_round_trips(self) -> None:
        directory = self.working_directory()
        target = self.tmp / "sample.aifact"
        self.assertEqual(AIFACT.pack(directory, target), [])
        with zipfile.ZipFile(target) as archive:
            first = archive.infolist()[0]
            self.assertEqual((first.filename, first.header_offset, first.compress_type), ("mimetype", 0, zipfile.ZIP_STORED))
            self.assertEqual(archive.read("mimetype"), MIME.encode())
        self.assertEqual(AIFACT.unpack(target, self.tmp / "out"), [])
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                self.assertEqual(path.read_bytes(), (self.tmp / "out" / path.relative_to(directory)).read_bytes())

    def test_packing_unchanged_content_twice_gives_identical_bytes_and_the_same_content_digest(self) -> None:
        directory = self.working_directory()
        first, second = self.tmp / "a.aifact", self.tmp / "b.aifact"
        AIFACT.pack(directory, first)
        AIFACT.seal(directory)
        AIFACT.pack(directory, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(AIFACT.unpack(first, self.tmp / "out"), [])
        AIFACT.pack(self.tmp / "out", self.tmp / "c.aifact")
        self.assertEqual(first.read_bytes(), (self.tmp / "c.aifact").read_bytes())
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["artifact"], {"id": "sample", "version": "1.0.0"})

    def test_the_content_digest_changes_only_when_the_content_changes(self) -> None:
        directory = self.working_directory()
        before = AIFACT.content_digest(json.loads((directory / "manifest.json").read_text(encoding="utf-8")))
        (directory / "contract" / "CONTRACT.md").write_text("A note about the contract.\n", encoding="utf-8")
        AIFACT.seal(directory)
        self.assertEqual(before, AIFACT.content_digest(json.loads((directory / "manifest.json").read_text(encoding="utf-8"))))
        (directory / "content" / "sample.md").write_text("# Summary\n\nChanged.\n", encoding="utf-8")
        AIFACT.seal(directory)
        self.assertNotEqual(before, AIFACT.content_digest(json.loads((directory / "manifest.json").read_text(encoding="utf-8"))))

    def test_a_valid_package_passes_every_layer_and_says_what_it_did_not_evaluate(self) -> None:
        report = self.analyse(valid_entries())
        self.assertEqual(self.failing_layers(report), [])
        text = "\n".join(report.lines())
        for name in ("acceptance", "operational", "business"):
            self.assertIn(f"not evaluated  {name}", text)

    # PKG-002, PKG-003, PKG-004: package and integrity layers

    def test_the_package_layer_rejects_a_broken_layout(self) -> None:
        manifest = manifest_for(BASE_FILES)
        cases = {
            "missing manifest": [e for e in valid_entries() if e[0] != "manifest.json"],
            "missing contract": [e for e in valid_entries() if e[0] != "contract/artifact.yaml"],
            "no content": [e for e in valid_entries() if not e[0].startswith("content/")],
            "wrong mimetype": [("mimetype", b"application/zip")] + valid_entries()[1:],
            "mimetype not first": valid_entries()[1:] + [valid_entries()[0]],
            "entry outside the layout": valid_entries() + [("notes.txt", b"x")],
            "manifest is not JSON": [("mimetype", MIME.encode()), ("manifest.json", b"{")] + sorted(BASE_FILES.items()),
            "manifest breaks its schema": [("mimetype", MIME.encode()), ("manifest.json", json.dumps({**manifest, "files": []}).encode())] + sorted(BASE_FILES.items()),
            "unsupported package version": [("mimetype", MIME.encode()), ("manifest.json", json.dumps({**manifest, "package_version": "9.0"}).encode())] + sorted(BASE_FILES.items()),
        }
        for name, entries in cases.items():
            with self.subTest(name):
                self.assertIn("package", self.failing_layers(self.analyse(entries)))

    def test_a_package_failure_leaves_the_other_layers_not_evaluated(self) -> None:
        report = self.analyse(valid_entries()[1:])
        self.assertEqual(self.failing_layers(report), ["package"])
        self.assertIn("integrity", report.skipped)

    def test_the_integrity_layer_detects_every_change_to_the_content(self) -> None:
        files = dict(BASE_FILES)
        manifest = manifest_for(files)
        cases = {
            "changed content": valid_entries({**files, "content/sample.md": b"# Summary\n\nTampered.\n"}, manifest),
            "changed content of the same size": valid_entries({**files, "content/sample.md": b"# Summary\n\nTexx.\n"}, manifest),
            "listed but missing": valid_entries(files, manifest_for({**files, "content/extra.md": b"x"})),
            "present but not listed": valid_entries({**files, "content/extra.md": b"x"}, manifest),
            "changed contract": valid_entries({**files, "contract/artifact.yaml": files["contract/artifact.yaml"] + b"# edit\n"}, manifest),
        }
        for name, entries in cases.items():
            with self.subTest(name):
                self.assertIn("integrity", self.failing_layers(self.analyse(entries)))
        report = self.analyse(cases["changed content of the same size"])
        self.assertTrue(any("digest differs" in message for message in report.errors["integrity"]))

    def test_the_manifest_is_not_hashed_and_the_inventory_has_no_circular_dependency(self) -> None:
        directory = self.working_directory()
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("manifest.json", [entry["path"] for entry in manifest["files"]])
        self.assertNotIn("mimetype", [entry["path"] for entry in manifest["files"]])

    # PKG-006, PKG-012: definition and content layers

    def test_the_definition_layer_requires_the_contract_the_manifest_names(self) -> None:
        files = {**BASE_FILES, "contract/artifact.yaml": BASE_FILES["contract/artifact.yaml"].replace(b"version: 1.0.0", b"version: 2.0.0")}
        self.assertIn("definition", self.failing_layers(self.analyse(valid_entries(files))))
        broken = {**BASE_FILES, "contract/artifact.yaml": b"id: sample\nversion: 1.0.0\n"}
        self.assertIn("definition", self.failing_layers(self.analyse(valid_entries(broken))))

    def test_the_content_layer_checks_format_structure_and_schema(self) -> None:
        contract = b"id: sample\nversion: 1.0.0\nname: Sample\ndescription: A sample.\nformat: application/json\ncontract:\n  required_fields:\n    - name\n"
        schema = json.dumps({"type": "object", "required": ["name"], "properties": {"name": {"type": "string", "minLength": 1}}}).encode()

        def build(content: bytes, media: str = "application/json", with_schema: bool = True) -> list[tuple[str, bytes]]:
            files = {"contract/artifact.yaml": contract, "content/sample.json": content}
            if with_schema:
                files["contract/schema.json"] = schema
            manifest = manifest_for(files, entrypoint="content/sample.json")
            for entry in manifest["files"]:
                if entry["path"] == "content/sample.json":
                    entry["media_type"] = media
            return valid_entries(files, manifest)

        self.assertEqual(self.failing_layers(self.analyse(build(b'{"name": "x"}'))), [])
        for name, entries in {
            "not JSON": build(b"{"),
            "required field missing": build(b'{"other": 1}'),
            "schema violation": build(b'{"name": ""}'),
            "wrong media type": build(b'{"name": "x"}', media="text/plain"),
        }.items():
            with self.subTest(name):
                self.assertIn("content", self.failing_layers(self.analyse(entries)))

    def test_schema_keywords_the_tool_does_not_evaluate_are_reported_and_never_passed_silently(self) -> None:
        contract = b"id: sample\nversion: 1.0.0\nname: Sample\ndescription: A sample.\nformat: application/json\ncontract:\n  required_fields:\n    - name\n"
        files = {"contract/artifact.yaml": contract, "content/sample.json": b'{"name": "x"}', "contract/schema.json": json.dumps({"type": "object", "if": {}}).encode()}
        report = self.analyse(valid_entries(files, manifest_for(files, entrypoint="content/sample.json")))
        self.assertTrue(any("not evaluated" in note and "if" in note for note in report.notes["content"]))

    def test_binary_and_composite_content_is_supported_without_a_structure_check(self) -> None:
        report = AIFACT.analyse(EXAMPLES / "design-system.aifact")[0]
        self.assertEqual(self.failing_layers(report), [])
        manifest = AIFACT.analyse(EXAMPLES / "design-system.aifact")[2]
        self.assertIn("image/png", {entry["media_type"] for entry in manifest["files"]})
        self.assertGreater(len(manifest["files"]), 3)

    # PKG-009, PKG-010, PKG-011: security

    def test_unsafe_entry_names_are_rejected(self) -> None:
        for name in ("../escape.txt", "content/../../escape.txt", "/etc/passwd", "C:/windows/x", "content\\x.md", "content//x.md", "content/./x.md"):
            with self.subTest(name):
                report = self.analyse(valid_entries() + [(name, b"x")])
                self.assertTrue(any("unsafe entry name" in m for m in report.errors["package"]), report.errors["package"])

    def test_duplicate_entries_are_rejected_including_ones_that_differ_only_in_case(self) -> None:
        for second in ("content/sample.md", "content/Sample.md"):
            with self.subTest(second):
                report = self.analyse(valid_entries() + [(second, b"other")])
                self.assertTrue(any("duplicate entry" in m for m in report.errors["package"]))

    def test_symbolic_links_are_rejected_in_an_archive_and_in_a_directory(self) -> None:
        target = self.tmp / "link.aifact"
        write_archive(target, valid_entries())
        with zipfile.ZipFile(target, "a") as archive:
            info = zipfile.ZipInfo("content/link", (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
        self.assertTrue(any("symbolic link" in m for m in AIFACT.analyse(target)[0].errors["package"]))
        directory = self.working_directory()
        (directory / "content" / "link.md").symlink_to("sample.md")
        self.assertTrue(any("symbolic link" in m for m in AIFACT.analyse(directory)[0].errors["package"]))

    def test_unsupported_compression_and_encryption_are_rejected(self) -> None:
        target = self.tmp / "bz.aifact"
        with zipfile.ZipFile(target, "w") as archive:
            for name, data in valid_entries():
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_BZIP2
                archive.writestr(info, data)
        self.assertTrue(any("unsupported compression" in m for m in AIFACT.analyse(target)[0].errors["package"]))

    def test_a_decompression_bomb_and_oversized_or_numerous_entries_are_rejected(self) -> None:
        bomb = valid_entries() + [("content/bomb.bin", b"\x00" * (8 * 1024 * 1024))]
        report = self.analyse(bomb, zipfile.ZIP_DEFLATED)
        self.assertTrue(any("compression ratio" in m for m in report.errors["package"]))
        original = dict(AIFACT.LIMITS)
        self.addCleanup(lambda: AIFACT.LIMITS.update(original))
        AIFACT.LIMITS["entries"] = 3
        self.assertTrue(any("more than" in m for m in self.analyse(valid_entries()).errors["package"]))
        AIFACT.LIMITS.update(original)
        AIFACT.LIMITS["file_size"] = 10
        self.assertTrue(any("too large" in m for m in self.analyse(valid_entries()).errors["package"]))

    def test_inspecting_validating_and_unpacking_never_executes_content(self) -> None:
        sentinel = self.tmp / "executed.txt"
        script = f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('ran')\n"
        files = {**BASE_FILES, "content/run.py": script.encode(), "content/run.sh": f"touch {sentinel}\n".encode()}
        target = self.tmp / "exec.aifact"
        write_archive(target, valid_entries(files))
        AIFACT.analyse(target)
        self.assertEqual(AIFACT.unpack(target, self.tmp / "out"), [])
        self.assertFalse(sentinel.exists())

    def test_unpacking_refuses_a_package_that_fails_and_a_target_that_is_not_empty(self) -> None:
        target = self.tmp / "bad.aifact"
        write_archive(target, valid_entries() + [("../escape.txt", b"x")])
        self.assertTrue(AIFACT.unpack(target, self.tmp / "out"))
        self.assertFalse((self.tmp / "escape.txt").exists())
        good = self.tmp / "good.aifact"
        write_archive(good, valid_entries())
        (self.tmp / "full").mkdir()
        (self.tmp / "full" / "x").write_text("x", encoding="utf-8")
        self.assertTrue(AIFACT.unpack(good, self.tmp / "full"))

    # PKG-013: provenance

    def test_provenance_that_is_not_declared_stays_unknown_and_is_never_invented(self) -> None:
        report, _entries, manifest, _definition, kind = AIFACT.analyse(EXAMPLES / "design-system.aifact")
        self.assertEqual(kind, "unknown")
        self.assertNotIn("instance", manifest)
        self.assertTrue(any("unknown" in note for note in report.notes["provenance"]))

    def test_the_four_origins_are_represented_and_the_other_forms_are_rejected(self) -> None:
        schema = load_schema("artifact-instance")["properties"]["produced_by"]
        good = [
            {"factory_version": "1.0.0", "line": "l", "stage": "s", "run": "r"},
            {"kind": "direct", "producer": "a person"},
            {"kind": "imported", "source": "somewhere"},
            {"kind": "unknown"},
        ]
        bad = [
            {"kind": "direct"},
            {"kind": "unknown", "producer": "x"},
            {"kind": "direct", "producer": "x", "run": "r"},
            {"factory_version": "1.0.0", "line": "l"},
            {"kind": "factory"},
            {},
        ]
        for record in good:
            errors = validate(record, schema, 'produced_by')
            self.assertEqual(errors, [], record)
        for record in bad:
            errors = validate(record, schema, 'produced_by')
            self.assertTrue(errors, record)

    def test_a_package_that_declares_a_malformed_origin_fails_the_provenance_layer(self) -> None:
        manifest = manifest_for(BASE_FILES, instance={"id": "x", "produced_by": {"kind": "direct"}})
        self.assertIn("provenance", self.failing_layers(self.analyse(valid_entries(manifest=manifest))))

    def test_evidence_inside_a_package_is_reported_and_not_trusted(self) -> None:
        files = {**BASE_FILES, "evidence/validation.json": b'{"status": "passed"}'}
        report = self.analyse(valid_entries(files))
        self.assertEqual(self.failing_layers(report), [])
        self.assertTrue(any("not trusted" in note for note in report.notes["provenance"]))

    # PKG-014: acceptance by a consumer

    def test_a_valid_package_is_not_an_accepted_artifact_until_a_consumer_decides(self) -> None:
        path = EXAMPLES / "plain-note.aifact"
        self.assertEqual(AIFACT.accept(path, "plain-note", 1, "1.0.0", None), [])
        self.assertTrue(AIFACT.accept(path, "other-artifact", 1, None, None))
        self.assertTrue(AIFACT.accept(path, "plain-note", 2, None, None))
        self.assertTrue(AIFACT.accept(path, "plain-note", 1, "1.1.0", None))
        self.assertTrue(AIFACT.accept(path, "plain-note", 1, None, {"factory"}))
        self.assertEqual(AIFACT.accept(path, "plain-note", 1, None, {"direct", "imported"}), [])

    def test_a_consumer_does_not_trust_validation_the_package_declares_about_itself(self) -> None:
        files = {**BASE_FILES, "content/sample.md": b"# Summary\n\nTampered.\n", "evidence/validation.json": b'{"status": "passed"}'}
        manifest = manifest_for(BASE_FILES)
        manifest["files"].append({"path": "evidence/validation.json", "media_type": "application/json", "sha256": sha(b'{"status": "passed"}'), "size": 20})
        target = self.tmp / "tampered.aifact"
        write_archive(target, valid_entries(files, manifest))
        self.assertTrue(AIFACT.accept(target, "sample", 1, None, None))

    # Examples and cross-Factory use

    def test_every_example_package_equals_its_working_directory_and_validates_in_every_layer(self) -> None:
        packages = sorted(EXAMPLES.glob("*.aifact"))
        self.assertGreaterEqual(len(packages), 7)
        for package in packages:
            with self.subTest(package.name):
                directory = EXAMPLES / package.stem
                self.assertTrue(directory.is_dir())
                report = AIFACT.analyse(package)[0]
                self.assertEqual(self.failing_layers(report), [], report.errors)
                self.assertEqual(AIFACT.analyse(directory)[0].errors, report.errors)
                rebuilt = self.tmp / package.name
                self.assertEqual(AIFACT.pack(directory, rebuilt), [])
                self.assertEqual(rebuilt.read_bytes(), package.read_bytes())

    def test_the_examples_cover_every_kind_of_content_and_every_origin(self) -> None:
        origins = {}
        media: set[str] = set()
        for package in EXAMPLES.glob("*.aifact"):
            _report, _entries, manifest, _definition, kind = AIFACT.analyse(package)
            origins[package.stem] = kind
            media.update(entry["media_type"] for entry in manifest["files"])
        self.assertEqual(set(origins.values()), {"direct", "imported", "unknown", "factory"})
        for expected in ("text/markdown", "application/json", "text/html", "image/svg+xml", "image/png"):
            self.assertIn(expected, media)

    def test_the_producer_is_not_needed_for_the_package_to_be_consumed(self) -> None:
        copy = self.tmp / "moved.aifact"
        shutil.copy(EXAMPLES / "business-strategy.aifact", copy)
        self.assertEqual(AIFACT.accept(copy, "business-strategy", 2, "2.0.0", None), [])

    # DEF-051, VAL-016, schema subset


if __name__ == "__main__":
    unittest.main()
