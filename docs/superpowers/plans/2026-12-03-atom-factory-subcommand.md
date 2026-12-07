# Atom Factory Subcommand Implementation Plan

> **For agentic workers:** Execute tasks independently with tests after each task.

**Goal:** Make `atom factory` the local Run manager for AI Factory Lines, while preserving `atom skill` as the interface for individual Skills.

**Architecture:** Move the local Operations runtime into Atom as an internal module. `atom factory` reads the external `ai-factory` definitions and an Atom-local binding, persists Runs locally, and invokes existing Atom Skill implementations. No separate user-facing Factory Operations CLI remains.

**Global Constraints:** Keep AI Factory YAML free of Atom command details; do not change existing `atom skill` arguments; operate only on local files; require the same asset and release approvals; update Atom and AI Factory documentation together.

## Tasks

### Task 1: Internalize the runtime

Create `atom/factory_runtime/` containing the Run contracts, local persistence, Artifact registry, definition reader, Atom binding reader, Stage runner, and unit tests. Ship `factories/`, `artifacts/`, `skills/`, and `schemas/` directly in Atom; no user-facing runtime or separate definition checkout is required.

### Task 2: Add `atom factory` commands

Extend `atom_client.py` with these commands while preserving every existing `atom skill` command:

```text
atom factory doctor
atom factory list
atom factory run media/newsletter-to-video --newsletter FILE --brand-profile FILE --profile PROFILE
atom factory status RUN_ID
atom factory approve-assets RUN_ID
atom factory approve-release RUN_ID
atom factory resume RUN_ID
```

`init` writes Atom-local Factory configuration. `doctor` validates the definition, binding, required Atom skills, renderer prerequisites, and Atom text connection before a Run is started.

### Task 3: Bind the one Line to Atom Skills

Store the binding in Atom, not AI Factory. Map each `newsletter-to-video` Stage to its current Atom Skill implementation. `production-profile` selects `cinematic-premium-v2`; it must not create a duplicate Line.

### Task 4: Document the new public workflow

Update Atom README and newsletter-video workflow so `atom factory` is the standard path and `atom skill` is documented as the individual-skill / diagnostic path. Update AI Factory README and Operations documentation to identify Atom as the local Operations implementation without adding Atom-specific details to YAML definitions.

### Task 5: Validate migration

Run Atom unit tests, the new Factory runtime tests, AI Factory definition validation, and `git diff --check`. Verify `atom factory doctor` reports the current real environment state, including a missing Atom text connection or sandboxed Chromium without creating a Run.
