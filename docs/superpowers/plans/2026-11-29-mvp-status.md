# MVP status Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `atom status` show whether the server, services, and user-facing capabilities are ready.

**Architecture:** Replace runtime-oriented status keys with `server`, `services`, `capabilities`, and `bootstrap`. Keep llama.cpp on its loopback endpoint, but do not present that internal address as a user connection target. Derive each capability state from the service, installed model, and bootstrap state.

**Tech Stack:** Python standard library and `unittest`.

## Global Constraints

- The only network address presented to users is the Atom server address on port `9077`.
- Status values are `ready`, `starting`, `stopped`, `blocked`, or `failed`.
- The report covers code, decision, extraction, image, and video.
- A bootstrap failure marks incomplete capabilities as `blocked` and exposes one actionable detail.

### Task 1: Build an MVP status report

**Files:**
- Modify: `atom.py`
- Modify: `tests/test_atom.py`

- [ ] Add a helper that returns `server`, `services`, `capabilities`, and `bootstrap` with the defined status values.
- [ ] Report `text`, `image`, and `video` services without an internal loopback endpoint.
- [ ] Map the five public capabilities to clear states and reasons.
- [ ] Test ready, stopped, and failed-bootstrap reports.
- [ ] Run `python3 -m unittest tests.test_atom -v`.

### Task 2: Document the report

**Files:**
- Modify: `README.md`

- [ ] State that `atom status` reports service and capability readiness, and that the Atom address on port `9077` is the user-facing endpoint.
