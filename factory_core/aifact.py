"""Read, validate, pack and unpack AIFact packages (.aifact), and decide whether a consumer accepts one (PKG-001 to PKG-014).

A package is a ZIP archive that represents one Artifact: its contract, its content and optional evidence. This module uses
only the standard library, never executes package content and needs no Factory, Line, Stage or Run. Validation is reported in
separate layers, and what a package cannot prove (acceptance, operations, business) is reported as not evaluated.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any
import zipfile

from . import yamlsubset
from .schema import load_schema, unsupported_keywords, validate

MEDIA_TYPE = "application/vnd.ai-factory.artifact+zip"
PACKAGE_VERSIONS = ("1.0",)
MIB = 1024 * 1024
LIMITS = {"entries": 1000, "file_size": 100 * MIB, "total_size": 512 * MIB, "ratio": 100}
LAYOUT_FILES = ("mimetype", "manifest.json", "contract/artifact.yaml")
LAYOUT_ROOTS = ("contract/", "content/", "evidence/")
OPTIONAL_CONTRACT_FILES = ("contract/schema.json", "contract/CONTRACT.md")
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
LAYERS = ("package", "integrity", "definition", "content", "provenance")
NOT_EVALUATED = (
    ("acceptance", "needs the semantic and quality requirements of a consumer"),
    ("operational", "needs a Factory Execution, and a package does not prove one"),
    ("business", "needs observed results"),
)
TEXT_MEDIA = {"application/json", "text/markdown", "text/plain", "text/csv", "application/yaml", "application/xml", "text/html", "image/svg+xml"}


class Report:
    def __init__(self) -> None:
        self.errors: dict[str, list[str]] = {layer: [] for layer in LAYERS}
        self.notes: dict[str, list[str]] = {layer: [] for layer in LAYERS}
        self.skipped: list[str] = []

    def fail(self, layer: str, message: str) -> None:
        self.errors[layer].append(message)

    def passed(self, layer: str) -> bool:
        return not self.errors[layer]

    def ok(self, *layers: str) -> bool:
        return all(self.passed(layer) for layer in layers)

    def lines(self) -> list[str]:
        out = []
        for layer in LAYERS:
            if layer in self.skipped:
                out.append(f"not evaluated  {layer}: an earlier layer failed")
            elif self.errors[layer]:
                out.append(f"FAILED  {layer}")
                out.extend(f"  - {message}" for message in self.errors[layer])
            else:
                out.append(f"passed  {layer}")
            out.extend(f"  ({message})" for message in self.notes[layer])
        out.extend(f"not evaluated  {name}: {reason}" for name, reason in NOT_EVALUATED)
        return out


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_digest(manifest: dict[str, Any]) -> str:
    """The digest of the content of an Artifact: the sha256 of the sorted lines `<sha256>  <path>` of content/."""
    rows = sorted((entry["path"], entry["sha256"]) for entry in manifest.get("files", []) if str(entry.get("path", "")).startswith("content/"))
    return sha256("".join(f"{digest}  {path}\n" for path, digest in rows).encode("utf-8"))


def unsafe_name(name: str) -> str | None:
    """Return why an entry name is unsafe, or None."""
    if not name or "\x00" in name:
        return "empty or NUL name"
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return "absolute path"
    if "\\" in name:
        return "backslash in path"
    parts = name.rstrip("/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        return "path traversal or empty segment"
    return None


def in_layout(name: str) -> bool:
    return name in LAYOUT_FILES or name in OPTIONAL_CONTRACT_FILES or any(name.startswith(root) and len(name) > len(root) for root in LAYOUT_ROOTS)


class Entries:
    """The files of a package, from a directory or from a ZIP archive, after the safety checks."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.order: list[str] = []


def load_directory(path: Path, report: Report) -> Entries:
    entries = Entries()
    total = 0
    for base, directories, names in os.walk(path, followlinks=False):
        for name in sorted(directories):
            if (Path(base) / name).is_symlink():
                report.fail("package", f"symbolic link: {(Path(base) / name).relative_to(path).as_posix()}")
        for name in sorted(names):
            full = Path(base) / name
            relative = full.relative_to(path).as_posix()
            if full.is_symlink() or not stat.S_ISREG(full.lstat().st_mode):
                report.fail("package", f"symbolic link or special file: {relative}")
                continue
            size = full.stat().st_size
            total += size
            if size > LIMITS["file_size"]:
                report.fail("package", f"file too large: {relative}")
                continue
            entries.files[relative] = full.read_bytes()
            entries.order.append(relative)
    if len(entries.files) > LIMITS["entries"] or total > LIMITS["total_size"]:
        report.fail("package", "too many entries or too much content")
    entries.files.setdefault("mimetype", MEDIA_TYPE.encode("ascii"))
    return entries


def load_archive(path: Path, report: Report) -> Entries:
    entries = Entries()
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        report.fail("package", f"not a readable ZIP archive: {error}")
        return entries
    with archive:
        infos = archive.infolist()
        if len(infos) > LIMITS["entries"]:
            report.fail("package", f"more than {LIMITS['entries']} entries")
            return entries
        seen: set[str] = set()
        total = 0
        for info in infos:
            name = info.filename
            reason = unsafe_name(name)
            if reason:
                report.fail("package", f"unsafe entry name '{name}': {reason}")
                continue
            if name.endswith("/"):
                continue
            folded = name.casefold()
            if folded in seen:
                report.fail("package", f"duplicate entry: {name}")
                continue
            seen.add(folded)
            mode = info.external_attr >> 16
            if mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                report.fail("package", f"symbolic link or special file: {name}")
                continue
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                report.fail("package", f"unsupported compression method in {name}")
                continue
            if info.flag_bits & 0x1:
                report.fail("package", f"encrypted entry: {name}")
                continue
            total += info.file_size
            if info.file_size > LIMITS["file_size"] or total > LIMITS["total_size"]:
                report.fail("package", f"entry or archive too large: {name}")
                continue
            if info.compress_size and info.file_size / info.compress_size > LIMITS["ratio"]:
                report.fail("package", f"compression ratio above {LIMITS['ratio']}: {name}")
                continue
            data = bytearray()
            try:
                with archive.open(info) as handle:
                    while True:
                        chunk = handle.read(64 * 1024)
                        if not chunk:
                            break
                        data.extend(chunk)
                        if len(data) > min(info.file_size, LIMITS["file_size"]):
                            raise zipfile.BadZipFile("more data than declared")
            except (zipfile.BadZipFile, OSError, EOFError, RuntimeError, NotImplementedError) as error:
                report.fail("package", f"cannot read {name}: {error}")
                continue
            entries.files[name] = bytes(data)
            entries.order.append(name)
        if infos and (infos[0].filename != "mimetype" or infos[0].header_offset != 0 or infos[0].compress_type != zipfile.ZIP_STORED):
            report.fail("package", "the first entry must be 'mimetype', stored, at the start of the archive")
    return entries


def load(path: Path, report: Report) -> Entries:
    if path.is_dir():
        return load_directory(path, report)
    if path.is_file():
        return load_archive(path, report)
    report.fail("package", f"not found: {path}")
    return Entries()


def read_json(entries: Entries, name: str, report: Report, layer: str) -> Any:
    try:
        return json.loads(entries.files[name].decode("utf-8"))
    except KeyError:
        report.fail(layer, f"missing {name}")
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        report.fail(layer, f"{name} is not valid JSON: {error}")
    return None


def check_package(entries: Entries, report: Report) -> dict[str, Any] | None:
    files = entries.files
    if files.get("mimetype") != MEDIA_TYPE.encode("ascii"):
        report.fail("package", f"mimetype must contain exactly '{MEDIA_TYPE}'")
    for name in files:
        if not in_layout(name):
            report.fail("package", f"entry outside the package layout: {name}")
    for name in ("manifest.json", "contract/artifact.yaml"):
        if name not in files:
            report.fail("package", f"missing required entry: {name}")
    if not any(name.startswith("content/") for name in files):
        report.fail("package", "content/ must hold at least one file")
    manifest = read_json(entries, "manifest.json", report, "package")
    if not isinstance(manifest, dict):
        return None
    version = manifest.get("package_version")
    if isinstance(version, str) and version not in PACKAGE_VERSIONS:
        report.fail("package", f"unsupported package version '{version}'")
        return None
    errors = validate(manifest, load_schema("aifact-manifest"), "manifest.json")
    for error in errors:
        report.fail("package", error)
    return manifest if not errors else None


def check_integrity(entries: Entries, manifest: dict[str, Any], report: Report) -> None:
    listed: dict[str, dict[str, Any]] = {}
    for entry in manifest["files"]:
        path = entry["path"]
        if path in listed:
            report.fail("integrity", f"listed twice: {path}")
        listed[path] = entry
        reason = unsafe_name(path)
        if reason or path in ("mimetype", "manifest.json") or not in_layout(path):
            report.fail("integrity", f"not a valid inventory path: {path}")
            continue
        if path not in entries.files:
            report.fail("integrity", f"listed but missing: {path}")
            continue
        data = entries.files[path]
        if len(data) != entry["size"]:
            report.fail("integrity", f"size differs from the inventory: {path}")
        if sha256(data) != entry["sha256"]:
            report.fail("integrity", f"digest differs from the inventory: {path}")
    for name in entries.files:
        if name not in ("mimetype", "manifest.json") and name not in listed:
            report.fail("integrity", f"present but not listed: {name}")
    if manifest["entrypoint"] not in listed:
        report.fail("integrity", "the entrypoint is not in the inventory")
    if "contract/artifact.yaml" not in listed:
        report.fail("integrity", "the contract is not in the inventory")


def check_definition(entries: Entries, manifest: dict[str, Any], report: Report) -> dict[str, object] | None:
    try:
        definition = yamlsubset.parse(entries.files["contract/artifact.yaml"].decode("utf-8"))
    except (UnicodeDecodeError, ValueError, KeyError) as error:
        report.fail("definition", f"contract/artifact.yaml cannot be read: {error}")
        return None
    errors = validate(definition, load_schema("artifact"), "contract/artifact.yaml")
    for error in errors:
        report.fail("definition", error)
    artifact = manifest["artifact"]
    if definition.get("id") != artifact["id"] or definition.get("version") != artifact["version"]:
        report.fail("definition", "the contract in the package is not the version the manifest names")
    return definition


def check_content(entries: Entries, manifest: dict[str, Any], definition: dict[str, object] | None, report: Report) -> None:
    inventory = {entry["path"]: entry for entry in manifest["files"]}
    entry = inventory.get(manifest["entrypoint"])
    if entry is None or manifest["entrypoint"] not in entries.files:
        report.fail("content", "the entrypoint is missing")
        return
    data = entries.files[manifest["entrypoint"]]
    content_type = entry["media_type"]
    declared = definition.get("format") if definition else None
    shorthand = {"json": "application/json", "markdown": "text/markdown", "text": "text/plain"}
    if isinstance(declared, str) and shorthand.get(declared, declared) != content_type:
        report.fail("content", f"the contract expects format '{declared}' and the entrypoint is '{content_type}'")
    if content_type in TEXT_MEDIA or content_type.startswith("text/"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            report.fail("content", "a text entrypoint must be UTF-8")
    if content_type == "application/json":
        try:
            document = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            report.fail("content", f"the entrypoint is not valid JSON: {error}")
            return
        contract = definition.get("contract") if definition else None
        required = contract.get("required_fields") if isinstance(contract, dict) else None
        if isinstance(required, list) and isinstance(document, dict):
            for field in required:
                if field not in document:
                    report.fail("content", f"missing required field '{field}'")
        if "contract/schema.json" in entries.files:
            try:
                schema = json.loads(entries.files["contract/schema.json"].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                report.fail("content", f"contract/schema.json is not valid JSON: {error}")
                return
            for error in validate(document, schema, "content"):
                report.fail("content", error)
            keywords = unsupported_keywords(schema)
            if keywords:
                report.notes["content"].append("keywords not evaluated by this tool: " + ", ".join(sorted(keywords)))
    else:
        report.notes["content"].append(f"no structural check for {content_type}: format only")


def check_provenance(manifest: dict[str, Any], entries: Entries, report: Report) -> str:
    instance = manifest.get("instance")
    kind = "unknown"
    if instance is None:
        report.notes["provenance"].append("no instance record: provenance is unknown")
    else:
        origin_schema = load_schema("artifact-instance")["properties"]["produced_by"]
        for error in validate(instance["produced_by"], origin_schema, "instance.produced_by"):
            report.fail("provenance", error)
        produced = instance["produced_by"]
        kind = produced.get("kind", "factory") if isinstance(produced, dict) else "unknown"
        report.notes["provenance"].append(f"declared origin: {kind}, not verified by this tool")
    evidence = sorted(name for name in entries.files if name.startswith("evidence/"))
    if evidence:
        report.notes["provenance"].append("evidence present and not trusted: " + ", ".join(evidence))
    return kind


def analyse(path: Path) -> tuple[Report, Entries, dict[str, Any] | None, dict[str, object] | None, str]:
    report = Report()
    entries = load(path, report)
    manifest = check_package(entries, report) if entries.files else None
    definition = None
    kind = "unknown"
    if manifest is None or not report.passed("package"):
        report.skipped = ["integrity", "definition", "content", "provenance"]
        return report, entries, None, None, kind
    check_integrity(entries, manifest, report)
    if report.passed("integrity"):
        definition = check_definition(entries, manifest, report)
        check_content(entries, manifest, definition, report)
    else:
        report.skipped = ["definition", "content"]
    kind = check_provenance(manifest, entries, report)
    return report, entries, manifest, definition, kind


def seal(directory: Path) -> list[str]:
    """Write the inventory of a working directory into its manifest."""
    report = Report()
    entries = load_directory(directory, report)
    if not report.passed("package"):
        return report.errors["package"]
    manifest = read_json(entries, "manifest.json", report, "package")
    if not isinstance(manifest, dict):
        return report.errors["package"]
    files = []
    for name in sorted(entries.files, key=lambda item: item.encode("utf-8")):
        if name in ("mimetype", "manifest.json"):
            continue
        content_type = guess_media_type(name)
        previous = next((e for e in manifest.get("files", []) if isinstance(e, dict) and e.get("path") == name), None)
        files.append({"path": name, "media_type": previous["media_type"] if previous and "media_type" in previous else content_type, "sha256": sha256(entries.files[name]), "size": len(entries.files[name])})
    manifest["files"] = files
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return []


MEDIA_BY_SUFFIX = {".json": "application/json", ".md": "text/markdown", ".txt": "text/plain", ".csv": "text/csv", ".yaml": "application/yaml", ".yml": "application/yaml", ".xml": "application/xml", ".html": "text/html", ".svg": "image/svg+xml", ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".mp4": "video/mp4"}


def guess_media_type(name: str) -> str:
    return MEDIA_BY_SUFFIX.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")


def pack(directory: Path, target: Path) -> list[str]:
    report, entries, manifest, _definition, _kind = analyse(directory)
    failures = [message for layer in ("package", "integrity", "definition") for message in report.errors[layer]]
    if failures or manifest is None:
        return failures or ["the working directory is not a valid package"]
    names = ["mimetype", "manifest.json"] + sorted((name for name in entries.files if name not in ("mimetype", "manifest.json")), key=lambda item: item.encode("utf-8"))
    with zipfile.ZipFile(target, "w") as archive:
        for name in names:
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_STORED
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, entries.files[name])
    return []


def unpack(source: Path, target: Path) -> list[str]:
    report, entries, manifest, _definition, _kind = analyse(source)
    failures = [message for layer in ("package", "integrity") for message in report.errors[layer]]
    if failures or manifest is None:
        return failures or ["the file is not a valid package"]
    if target.exists() and any(target.iterdir()):
        return [f"{target} already exists and is not empty"]
    for name, data in entries.files.items():
        if name == "mimetype":
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    return []


def parse_version(version: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def accept(path: Path, identifier: str, major: int | None, minimum: str | None, provenance: set[str] | None) -> list[str]:
    """What a consumer checks before it takes a package as an input. Returns the reasons it refuses, or nothing."""
    report, _entries, manifest, definition, kind = analyse(path)
    reasons = [f"{layer}: {message}" for layer in ("package", "integrity", "definition", "content") for message in report.errors[layer]]
    if manifest is None:
        return reasons or ["not a valid package"]
    artifact = manifest["artifact"]
    if artifact["id"] != identifier:
        reasons.append(f"the Artifact is '{artifact['id']}' and the consumer needs '{identifier}'")
    have = parse_version(artifact["version"])
    if major is not None and have[0] != major:
        reasons.append(f"contract major version {have[0]} is not the {major} the consumer supports")
    if minimum is not None and have < parse_version(minimum):
        reasons.append(f"contract version {artifact['version']} is older than the {minimum} the consumer needs")
    if provenance is not None and kind not in provenance:
        reasons.append(f"provenance '{kind}' is not one the consumer accepts")
    return reasons


def create(directory: Path, identifier: str, version: str) -> list[str]:
    if directory.exists() and any(directory.iterdir()):
        return [f"{directory} already exists and is not empty"]
    entry = f"content/{identifier}.md"
    (directory / "contract").mkdir(parents=True, exist_ok=True)
    (directory / "content").mkdir(parents=True, exist_ok=True)
    (directory / "contract" / "artifact.yaml").write_text(
        f"id: {identifier}\nversion: {version}\nname: {identifier.replace('-', ' ').capitalize()}\ndescription: Describe the result this Artifact is expected to be.\nformat: text/markdown\ncontract:\n  required_sections:\n    - Summary\n", encoding="utf-8")
    (directory / entry).write_text("# Summary\n\nWrite the content here.\n", encoding="utf-8")
    manifest = {"package_version": "1.0", "artifact": {"id": identifier, "version": version}, "contract": "contract/artifact.yaml", "entrypoint": entry, "files": []}
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return seal(directory)
