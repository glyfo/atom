"""Turn what a command or an agent printed into a SkillResult, treating it as untrusted data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from ..ports import CriterionVerdict, SkillResult


class ExecutorOutputError(RuntimeError):
    """The executor did not return a result in the agreed shape."""


def contained(workspace: Path, relative: object) -> Path:
    """Resolve an output path, a file or a directory, that must stay inside the workspace. Absolute paths and escapes are refused."""
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ExecutorOutputError(f"Output path must be relative to the workspace: {relative!r}")
    root = workspace.resolve()
    target = (root / relative).resolve()
    if root != target and root not in target.parents:
        raise ExecutorOutputError(f"Output path leaves the workspace: {relative!r}")
    if not target.is_file() and not target.is_dir():
        raise ExecutorOutputError(f"Output does not exist: {relative!r}")
    return target


def parse_result(document: object, workspace: Path) -> SkillResult:
    if not isinstance(document, dict):
        raise ExecutorOutputError("The result is not a JSON object")
    not_covered = document.get("not_covered")
    if not_covered is not None and not isinstance(not_covered, str):
        raise ExecutorOutputError("'not_covered' must be a string or null")
    outputs_value = document.get("outputs", {})
    if not isinstance(outputs_value, dict):
        raise ExecutorOutputError("'outputs' must be an object")
    outputs: Mapping[str, Path] = {str(key): contained(workspace, value) for key, value in outputs_value.items()}
    verdicts_value = document.get("verdicts", {})
    if not isinstance(verdicts_value, dict):
        raise ExecutorOutputError("'verdicts' must be an object")
    verdicts = []
    for criterion, item in verdicts_value.items():
        if isinstance(item, bool):
            verdicts.append(CriterionVerdict(str(criterion), item))
        elif isinstance(item, dict) and isinstance(item.get("passed"), bool):
            verdicts.append(CriterionVerdict(str(criterion), item["passed"], str(item.get("reason", ""))))
        else:
            raise ExecutorOutputError(f"Verdict of '{criterion}' must be a boolean or an object with 'passed'")
    return SkillResult(outputs, verdicts, str(document.get("notes", "")), not_covered, _cost(document.get("cost")), _tokens(document.get("tokens")))


def _cost(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or isinstance(value.get("amount"), bool) or not isinstance(value.get("amount"), (int, float)) or value["amount"] < 0 or not isinstance(value.get("currency"), str) or not value["currency"]:
        raise ExecutorOutputError("'cost' must be an object with a non-negative 'amount' and a 'currency'")
    return {"amount": float(value["amount"]), "currency": value["currency"]}


def _tokens(value: object) -> dict[str, int] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or not all(isinstance(value.get(name), int) and not isinstance(value.get(name), bool) and value[name] >= 0 for name in ("input", "output")):
        raise ExecutorOutputError("'tokens' must be an object with integer 'input' and 'output'")
    return {"input": value["input"], "output": value["output"]}


def parse_json_text(text: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ExecutorOutputError(f"The result is not valid JSON: {error}") from error
