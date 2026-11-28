# Managed start and stop cycle implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `atom stop`, `atom status`, and `atom start` the complete Windows operating cycle without requiring a foreground `atom serve` session.

**Architecture:** `atom start` launches the private Atom HTTP process, waits for it, then starts or reuses the default local llama runtime when its model is installed. `atom status` reads the Atom health probe and the local llama port, health, and model probes. The installer updates files but leaves lifecycle control to these commands.

**Tech Stack:** Python 3 standard library, PowerShell, unittest.

## Global Constraints

- `atom start` must not require a Mac pairing code or foreground console.
- `atom stop` must stop only Atom-managed processes.
- `atom status` must report Atom and llama-server independently.
- Do not print bearer tokens, pairing codes, prompts, or request bodies.

---

### Task 1: Implement managed startup and service status

**Files:**
- Modify: `atom.py`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Consumes: `start_managed_runtime(workspace, config, model)` and `runtime_probe(config)`.
- Produces: `cli_start(workspace) -> int` and `cli_status(workspace) -> int` with Atom and llama service states.

- [ ] **Step 1: Add failing tests**

Assert that status includes Atom server state and a local llama probe. Assert that start launches the server and calls runtime startup when the default model is installed.

- [ ] **Step 2: Implement start and status**

Start the private server process, wait for Atom health, start the default model when installed, then print the structured service status. Do not expose `serve` as a user command.

- [ ] **Step 3: Update installer and documentation**

Make the installer update-only. Document `atom stop`, `atom status`, and `atom start` as the Windows lifecycle.

- [ ] **Step 4: Validate**

Run: `python3 -m unittest discover -s tests -v`

Expected: PASS.
