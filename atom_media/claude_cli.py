"""One way to call `claude -p` from a Skill: lean, answered in JSON, and accounted for.

By default `claude -p` sends the whole of Claude Code with every call: its own system prompt, twenty tools, skills, settings and slash commands (about 24 k tokens for a one-word
question, USD 0.048). A Skill that judges a picture needs one tool and its own instructions. Measured on the same questions: a word costs 575 tokens and USD 0.0047 lean,
and the judge of a picture 6.9 k tokens and USD 0.046 instead of 55 k and 0.070."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Sequence

LEAN_FLAGS = ("--strict-mcp-config", "--disable-slash-commands", "--setting-sources", "")
SYSTEM = "You are a precise reviewer inside an automated production line. Follow the instructions of the user message and answer only in the format that it asks for."


def available() -> bool:
    return shutil.which("claude") is not None


def command(prompt: str, *, tools: Sequence[str] = (), system: str = SYSTEM) -> list[str]:
    """The command of a lean call. `tools` are the only tools the model may use ("Read" to look at a picture)."""
    argv = ["claude", "-p", prompt, "--output-format", "json", *LEAN_FLAGS, "--tools", ",".join(tools), "--system-prompt", system]
    if tools:
        argv += ["--allowedTools", *tools]
    if os.environ.get("ATOM_IMAGE_REVIEW_MODEL"):
        argv += ["--model", os.environ["ATOM_IMAGE_REVIEW_MODEL"]]
    return argv


def accounting(document: dict[str, Any], started: float) -> dict[str, Any]:
    """What one call spent, as the CLI says it: cost, tokens (the cache apart), model and seconds."""
    usage = document.get("usage") or {}
    detail = {"input": int(usage.get("input_tokens", 0)), "cache_creation": int(usage.get("cache_creation_input_tokens", 0)), "cache_read": int(usage.get("cache_read_input_tokens", 0)), "output": int(usage.get("output_tokens", 0))}
    return {"cost_usd": float(document.get("total_cost_usd") or 0.0), "tokens": {"input": detail["input"] + detail["cache_creation"] + detail["cache_read"], "output": detail["output"]},
            "token_detail": detail, "model": ", ".join(sorted(document.get("modelUsage") or {})) or "default", "seconds": round(time.monotonic() - started, 1)}


def run_json(argv: list[str], cwd: Path, timeout: float) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The accounting of the call and the JSON object that the model answered (None when it could not be read: the call still cost money)."""
    started = time.monotonic()
    try:
        process = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd, check=False)
    except (subprocess.TimeoutExpired, OSError) as error:
        return {"unavailable": f"{type(error).__name__}: {error}", "seconds": round(time.monotonic() - started, 1)}, None
    spent: dict[str, Any] = {}
    try:
        document = json.loads(process.stdout)
        spent = accounting(document, started)
        return spent, json.loads(re.search(r"\{.*\}", str(document["result"]), re.DOTALL).group(0))  # type: ignore[union-attr]
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        return {**spent, "unavailable": f"{type(error).__name__}: {error}"}, None
