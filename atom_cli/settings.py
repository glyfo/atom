"""What the command line knows about itself: its version, its default port and where its data and the definitions live."""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_PORT = 9077


DEFAULT_RUNTIME = "llama.cpp"


CLIENT_PACKAGE = "atom-cli"


CLIENT_VERSION = "0.5.110"


def factory_runs_root() -> Path:
    """Return the human-browsable root for isolated Factory Runs."""
    return Path(os.environ.get("ATOM_RUNS_DIR", Path.home() / "agents" / "atom-run")).expanduser().resolve()


def factory_root() -> Path:
    """Return the Factory, Artifact, and Skill definitions shipped with Atom."""
    return Path(__file__).resolve().parents[1]
