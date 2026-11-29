# Remote logs and workspace migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let Mac users retrieve Windows diagnostic logs with `atom logs`, and store Atom only in `%LOCALAPPDATA%\Atom`.

**Architecture:** The Windows server publishes an authenticated, bounded `/logs` response. The macOS client saves a successful pairing before waiting for bootstrap readiness, so `atom logs` can work after a failed preparation. The installer migrates the legacy workspace only when the new location does not exist, preserving all installed models and state.

**Tech Stack:** Python standard library, PowerShell, `unittest`.

## Global Constraints

- The Windows workspace is `%LOCALAPPDATA%\Atom`.
- Never merge or overwrite an existing `%LOCALAPPDATA%\Atom` directory with a legacy directory.
- `/logs` requires an Atom bearer token and returns at most the final 120 lines of each known log.
- `atom logs` works after a paired server fails to bootstrap.

### Task 1: Migrate the Windows workspace safely

**Files:**
- Modify: `atom.py`
- Modify: `install.ps1`
- Modify: `tests/test_atom.py`

- [ ] Set `default_workspace()` to `%LOCALAPPDATA%\Atom`.
- [ ] In `install.ps1`, stop a legacy installation, move `%LOCALAPPDATA%\GlyfoLabs\Atom` only when the new workspace is absent, remove the legacy PATH entry, and add the new path.
- [ ] Test the default path and static installer migration guards.

### Task 2: Expose authenticated diagnostic logs

**Files:**
- Modify: `atom.py`
- Modify: `atom_client.py`
- Modify: `tests/test_atom.py`

- [ ] Add `GET /logs` that returns the final 120 lines from `bootstrap.log`, `llama-server.log`, `stable-diffusion.log`, and `atom.log`.
- [ ] Add `atom logs [--name NAME]` to fetch and print that JSON.
- [ ] Save a successful pairing before waiting for readiness, then instruct the user to run `atom logs` when preparation fails.
- [ ] Test authorization, log bounds, the command, and failed-bootstrap connection persistence.

### Task 3: Document and publish packages

**Files:**
- Modify: `README.md`
- Modify: `Formula/atom.rb` in `glyfo/homebrew-atom`

- [ ] Document `atom logs` as the primary troubleshooting command.
- [ ] Publish `server-v0.4.6` and `cli-v0.5.1` independently.
- [ ] Update the Homebrew formula to the CLI release and verify its checksum.
