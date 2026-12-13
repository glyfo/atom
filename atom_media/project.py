"""A scratch project directory for the legacy media commands, which read and write one shared directory of files.

A Skill builds the project in its own workspace from the Artifacts it received, runs the commands, and returns the files it
made. Nothing outlives the workspace and nothing is shared between Skills except through Artifacts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
from typing import Mapping


def link_or_copy(source: str | Path, target: str | Path) -> str:
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)
    return str(target)


class Scratch:
    def __init__(self, workspace: Path, name: str = "project") -> None:
        self.root = workspace / name
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, relative: str) -> Path:
        return self.root / relative

    def write_json(self, relative: str, value: object) -> Path:
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return target

    def write_text(self, relative: str, text: str) -> Path:
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def copy_file(self, relative: str, source: Path) -> Path:
        """A writable copy: the command may change it."""
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return target

    def bring_tree(self, relative: str, source: Path, *, writable: bool = False) -> Path:
        """Bring a directory in, with a read-only link for each file unless the commands will change them."""
        target = self.path(relative)
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, copy_function=shutil.copyfile if writable else link_or_copy)
        return target


def read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def put_profile(scratch: Scratch, profile: Mapping[str, object]) -> None:
    """The resolved profile and the style the renderer reads, in the names the commands expect."""
    document = dict(profile)
    style = document.pop("render_style", None)
    scratch.write_json("resolved-media-profile.json", document)
    if isinstance(style, dict):
        scratch.write_json("render-style.json", style)


def put_brief(scratch: Scratch, brief: Mapping[str, object]) -> None:
    """The content brief, and the newsletter it was made from, which the brief carries."""
    document = {key: value for key, value in brief.items() if key != "source_text"}
    scratch.write_json("content-brief.json", document)
    scratch.write_text("source.md", str(brief["source_text"]))


def bring_project(source: Path, target: Path, *, small: int = 1_000_000) -> Path:
    """A working copy of a project: big files are linked and read only, small ones are copied because a command may rewrite them."""
    def copy(source_file: str | Path, target_file: str | Path) -> str:
        if Path(source_file).stat().st_size > small:
            return link_or_copy(source_file, target_file)
        shutil.copyfile(source_file, target_file)
        return str(target_file)

    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target, copy_function=copy)
    return target
