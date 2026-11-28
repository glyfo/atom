# Doctor readiness report implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Atom doctor checklist with explicit server, runtime, and model readiness information.

**Architecture:** `cli_doctor` reads the existing configuration, persisted process and model state, server health probe, and system discovery result. It renders their concrete values and selects one next command from the observed readiness state.

**Tech Stack:** Python 3 standard library and unittest.

## Global Constraints

- Never report a runtime or model as ready without a successful API probe or existing model file.
- Show a useful next command when Atom is not ready.
- Do not print tokens, pairing codes, or token hashes.

---

### Task 1: Render an explicit readiness report

**Files:**
- Modify: `atom.py`
- Modify: `tests/test_atom.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: `discover_system(config, workspace)`, `load_state(workspace)`, and `server_running(config)`.
- Produces: `cli_doctor(workspace) -> int` output that identifies the server, runtime, default model, and next command.

- [ ] **Step 1: Add a failing doctor-output test**

Assert that a mocked ready node prints `Server state: running`, an installed `llama-server` path, a reachable runtime API, an installed default model, and `atom check` as the Mac next step.

- [ ] **Step 2: Implement the report**

Render sections for Server, Runtime, Models, and System. Use `runtime_connected` only for the runtime API status. Verify the default model path before reporting it installed.

- [ ] **Step 3: Document output meaning**

Describe that `atom doctor` reports installation and readiness separately, and that `atom setup` on the Mac installs or starts missing runtime components.

- [ ] **Step 4: Validate**

Run: `python3 -m unittest discover -s tests -v`

Expected: PASS.
