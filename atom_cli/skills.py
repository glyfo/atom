"""`atom skill list | run | new | check`: the Skills of the definitions, where they are developed."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

from factory_adapters.produce import DEFINITION_SETS, REPOSITORY, definitions_root
from factory_core import yamlsubset
from factory_core.definitions import DefinitionError, load_definitions

KINDS = ("executable", "instructional")
HANDLER = '''"""{title}: {summary}"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

from atom_skill import AtomSkillError, input_path, local, serve, verdict


def handle(request: Mapping[str, object], workspace: Path) -> dict[str, object]:
    raise AtomSkillError("{skill_id} is not implemented yet")


if __name__ == "__main__":
    raise SystemExit(serve(local(handle)))
'''
INSTRUCTIONS = "# {title}\n\n{summary}\n\n## What you receive\n\nName each Artifact that the Stage gives you, in backticks.\n\n## What you produce\n\nSay what the output is and what makes it right.\n"
TEST = '''from __future__ import annotations

import unittest

from tests.skills import skill


class {cls}Tests(unittest.TestCase):
    def test_the_skill_loads_and_has_a_handler(self) -> None:
        self.assertTrue(callable(skill("{skill_id}").handle))


if __name__ == "__main__":
    unittest.main()
'''


def skill_folders() -> list[tuple[str, Path]]:
    found = []
    for name, root in sorted(DEFINITION_SETS.items()):
        found += [(name, path.parent) for path in sorted((root / "skills").glob("*/*/skill.yaml"))]
    return found


def _use() -> dict[tuple[str, str], list[str]]:
    """Which Stages use each Skill: {(definitions, skill id): ["factory/line:stage", ...]}."""
    used: dict[tuple[str, str], list[str]] = {}
    for name, root in sorted(DEFINITION_SETS.items()):
        for factory in sorted(path for path in (root / "factories").iterdir() if path.is_dir()):
            for line in sorted((factory / "lines").glob("*.yaml")):
                snapshot = load_definitions(root, factory.name, line.stem)
                for stage in snapshot.stages.values():
                    for skill_id in stage.skills:
                        entry = used.setdefault((name, skill_id), [])
                        label = f"{factory.name}/{line.stem}:{stage.id}"
                        if label not in entry:
                            entry.append(label)
    return used


def list_skills() -> dict[str, object]:
    used = _use()
    skills = []
    for name, folder in skill_folders():
        raw = yamlsubset.parse((folder / "skill.yaml").read_text(encoding="utf-8"))
        implementation = raw.get("implementation") or {}
        skills.append({"id": raw["id"], "definitions": name, "group": folder.parent.name, "kind": implementation.get("type"), "stages": used.get((name, str(raw["id"])), []), "path": str(folder.relative_to(REPOSITORY))})
    return {"skills": skills}


def find_skill(skill_id: str) -> tuple[str, Path]:
    for name, folder in skill_folders():
        if folder.name == skill_id:
            return name, folder
    raise ValueError(f"no Skill '{skill_id}'; `atom skill list` shows them")


def run_skill(skill_id: str, inputs: Mapping[str, str], produced: Mapping[str, str], params: Mapping[str, Any] | None = None, workspace: Path | None = None, timeout: int = 1800) -> dict[str, object]:
    """Run one executable Skill alone, as the executor does: a JSON request on standard input, a JSON result on standard output."""
    _, folder = find_skill(skill_id)
    raw = yamlsubset.parse((folder / "skill.yaml").read_text(encoding="utf-8"))
    implementation = raw.get("implementation") or {}
    if implementation.get("type") not in ("executable", "hybrid"):
        raise ValueError(f"'{skill_id}' is instructional: an agent runs it inside a Stage, so there is nothing to run alone")
    entry = folder / str(implementation["entrypoint"])
    for kind, path in {**inputs, **produced}.items():
        if not Path(path).expanduser().exists():
            raise ValueError(f"the file for '{kind}' does not exist: {path}")
    work = workspace or Path(tempfile.mkdtemp(prefix=f"skill-{skill_id}-"))
    work.mkdir(parents=True, exist_ok=True)
    request = {"run": "manual", "stage": "manual", "attempt": 1, "skill": skill_id,
               "inputs": [{"type": kind, "id": kind, "sha256": "", "path": str(Path(path).expanduser().resolve())} for kind, path in inputs.items()],
               "outputs": [], "criteria": {}, "params": dict(params or {}), "produced": {kind: str(Path(path).expanduser().resolve()) for kind, path in produced.items()}, "workspace": str(work.resolve())}
    done = subprocess.run([sys.executable, str(entry)], input=json.dumps(request), capture_output=True, text=True, cwd=work, timeout=timeout, env={**__import__("os").environ, "PYTHONPATH": str(REPOSITORY)})
    if done.returncode != 0:
        raise ValueError(f"'{skill_id}' failed ({done.returncode}): {(done.stderr.strip() or done.stdout.strip())[:2000]}")
    try:
        result = json.loads(done.stdout)
    except json.JSONDecodeError as error:
        raise ValueError(f"'{skill_id}' did not print a JSON result: {done.stdout[:300]}") from error
    return {"skill": skill_id, "workspace": str(work), "outputs": result.get("outputs", {}), "verdicts": result.get("verdicts", {}), "cost": result.get("cost"), "tokens": result.get("tokens")}


def new_skill(path: str, kind: str, definitions: str = "short-video") -> dict[str, object]:
    group, _, skill_id = path.partition("/")
    if kind not in KINDS or not group or not skill_id or "/" in skill_id or not re.fullmatch(r"[a-z][a-z0-9.-]*", skill_id) or not re.fullmatch(r"[a-z][a-z0-9-]*", group):
        raise ValueError("use `atom skill new <group>/<id> --kind executable|instructional`; ids are lowercase words joined by . or -")
    root = definitions_root(definitions)
    if any(folder.name == skill_id for _, folder in skill_folders()):
        raise ValueError(f"the Skill '{skill_id}' already exists")
    folder = root / "skills" / group / skill_id
    title = skill_id.replace(".", " ").replace("-", " ").capitalize()
    summary = "Say in one sentence what this Skill does."
    entry = "run.py" if kind == "executable" else "SKILL.md"
    folder.mkdir(parents=True)
    (folder / "skill.yaml").write_text(f"id: {skill_id}\nversion: 0.1.0\nname: {title}\ndescription: {summary}\nimplementation:\n  type: {kind}\n  entrypoint: {entry}\n", encoding="utf-8")
    (folder / entry).write_text((HANDLER if kind == "executable" else INSTRUCTIONS).format(title=title, summary=summary, skill_id=skill_id), encoding="utf-8")
    created = [str(folder.relative_to(REPOSITORY))]
    if kind == "executable":
        test = REPOSITORY / "tests" / f"test_skill_{skill_id.replace('.', '_').replace('-', '_')}.py"
        test.write_text(TEST.format(cls="".join(part.capitalize() for part in re.split(r"[.-]", skill_id)), skill_id=skill_id), encoding="utf-8")
        created.append(str(test.relative_to(REPOSITORY)))
    return {"created": created, "next": f"Name '{skill_id}' in a Stage of a Line, then `atom skill check`."}


def check_skills() -> dict[str, object]:
    problems: list[str] = []
    for name, root in sorted(DEFINITION_SETS.items()):
        stage_ids = {path.stem for path in (root / "factories").glob("*/stages/*.yaml")}
        for factory in sorted(path for path in (root / "factories").iterdir() if path.is_dir()):
            for line in sorted((factory / "lines").glob("*.yaml")):
                try:
                    snapshot = load_definitions(root, factory.name, line.stem)
                except DefinitionError as error:
                    problems += [f"{name}/{factory.name}/{line.stem}: {problem}" for problem in getattr(error, "problems", [str(error)])]
                    continue
                for stage in snapshot.stages.values():
                    for skill_id in stage.skills:
                        skill = snapshot.skills[skill_id]
                        if skill.kind == "instructional":
                            named = set(re.findall(r"`([a-z][a-z0-9-]*)`", skill.instructions)) & set(snapshot.artifacts)
                            missing = sorted(named - set(stage.inputs) - set(stage.outputs))
                            if missing:
                                problems.append(f"{name}: the instructions of '{skill_id}' name {', '.join(missing)}, which Stage '{stage.id}' does not give the agent")
        for folder_name, folder in [(n, f) for n, f in skill_folders() if n == name]:
            raw = yamlsubset.parse((folder / "skill.yaml").read_text(encoding="utf-8"))
            if raw["id"] != folder.name:
                problems.append(f"{folder}: the id '{raw['id']}' is not the name of its folder")
            if raw["id"] in stage_ids:
                problems.append(f"{name}: the Skill '{raw['id']}' has the id of a Stage")
            entry = folder / str((raw.get("implementation") or {}).get("entrypoint", ""))
            if not entry.is_file():
                problems.append(f"{name}: the entrypoint of '{raw['id']}' is not a file next to skill.yaml")
            elif entry.suffix == ".py" and not re.search(r"^(def handle\(|handle\s*=)|sys\.stdin", entry.read_text(encoding="utf-8"), re.M):
                problems.append(f"{name}: {entry.relative_to(REPOSITORY)} neither defines handle(request, workspace) nor reads the request from standard input")
    return {"result": "passed" if not problems else "failed", "skills": len(skill_folders()), "problems": problems}


# The old commands that a Skill replaced. They still run for one release and say what to use instead.
REPLACED = {
    "scene-compose": "scene.composition", "scene-plan": "scene.planning", "scene-components": "scene.composition", "scene-assets": "image.generation",
    "scene-effects": "timeline.composition", "scene-render": "video.rendering", "scene-review": "video.evaluation", "video-package": "delivery.packaging",
    "voice-generate": "voice.synthesis", "audio-transcribe": "speech.transcription", "audio-mix": "audio.mixing", "audio-evaluate": "mix.evaluation",
    "video-validate": "video.validation", "captions-verify": "captions.verification", "thumbnail-generate": "thumbnail.capture",
    "content-extract": "source.extract", "content-adapt": "content.adapt", "motion-evaluate": "motion.evaluation", "release-record": "the Stage video.approve",
}


def deprecation(command: str) -> str | None:
    skill = REPLACED.get(command)
    return f"atom skill {command} is replaced and will be removed: use `atom skill run {skill}` or `atom factory produce`." if skill else None
