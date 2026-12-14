#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 GLYFO LABS LLC
"""The command `atom`. The code is in `atom_cli`; this file is the entry point that the installers call."""
from __future__ import annotations

from atom_cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
