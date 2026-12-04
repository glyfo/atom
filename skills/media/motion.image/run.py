#!/usr/bin/env python3
"""Run a configured motion-image adapter without leaking it into AI Factory Definition."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a motion-image adapter.")
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--motion-specification", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--command",
        default=os.environ.get("AI_FACTORY_MOTION_IMAGE_COMMAND"),
        help="Adapter command. It receives image, motion specification, and output paths in that order.",
    )
    arguments = parser.parse_args()
    if not arguments.command:
        parser.error("set --command or AI_FACTORY_MOTION_IMAGE_COMMAND to select a motion-image adapter")
    if not arguments.image.is_file() or not arguments.motion_specification.is_file():
        parser.error("--image and --motion-specification must identify existing files")
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [*shlex.split(arguments.command), str(arguments.image), str(arguments.motion_specification), str(arguments.output)],
        check=False,
    )
    if completed.returncode == 0 and not arguments.output.is_file():
        print("The motion-image adapter exited successfully without creating --output.", file=sys.stderr)
        return 1
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
