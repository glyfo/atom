# Artifact-Only Agents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent agent Stages from accessing host files except through their declared Artifact contracts, while preserving existing multimedia workflows.

**Architecture:** Agent routing keeps selecting only CLI and model. The Stage contract supplies readable inputs and writable outputs; tool-free text/JSON stages use the sealed executor, which inlines inputs and has no filesystem tools. Future tool-using agents use an Atom-owned broker that accepts Artifact IDs rather than paths.

**Tech Stack:** Python 3.11+, Atom Factory Core, Claude Code CLI, unittest, YAML definitions.

## Global Constraints

- Never expose direct filesystem paths, shell, network, MCP, or personal settings to a sealed attempt.
- Inputs and outputs are limited to the Stage contract.
- Text/JSON sealing must reject binary and directory inputs.
- Multimedia Stages remain on the existing workspace executor until an Artifact-ID tool exists.
- Track the work in GitHub issue #17 and keep release documentation public after a fixed version is available.

---

### Task 1: Sealed agent executor

**Files:**
- Create: `factory_adapters/sealed.py`
- Modify: `factory_adapters/agents.py`
- Test: `tests/test_sealed_agent.py`

**Interfaces:**
- Produces `SealedAgentExecutor` and `SealedClaudeCli`.
- Consumes `SkillRequest.inputs`, `SkillRequest.outputs`, and `ArtifactStore.resolve()`.

- [x] Write tests proving the launched Claude command has an empty tool list, no added directory, no MCP/settings source, and no unlisted output path.
- [x] Reject directory, binary, and over-limit inputs before launching the CLI.
- [x] Inline named text/JSON inputs, parse structured output, and let Atom write only declared outputs.
- [x] Run `python -m unittest tests.test_sealed_agent`.
- [x] Commit `feat: add sealed text agent executor`.

### Task 2: Route compatible newsletter Stages

**Files:**
- Modify: `definitions/newsletter-video/agents.yaml`
- Modify: `factory_adapters/agents.py`
- Test: `tests/test_sealed_agent.py`

**Interfaces:**
- Uses `Route.files == "none"` internally only until the general broker replaces it.
- Enables sealing for `source.extract`, `treatment.design`, `finishing.plan`, and `content.adapt`.

- [x] Add explicit sealed routes for the four text/JSON newsletter Stages and two text/JSON short-video Stages.
- [x] Keep `short-video.storyboard.design` and every other multimedia Stage on the workspace executor.
- [x] Test route inheritance and that Codex cannot select sealed mode yet.
- [x] Run the Factory executor suite.
- [x] Commit `feat: seal newsletter text agent stages` and `feat: seal short video text agent stages`.

### Task 3: Artifact-only policy documentation and broker boundary

**Files:**
- Create: `docs/agent-artifact-policy.md`
- Modify: `docs/architecture-boundaries.md`
- Test: `tests/test_atom_holds_no_prompts.py`

**Interfaces:**
- Defines `Stage contract -> artifacts`, `Skill -> requested tool IDs`, and `agents.yaml -> CLI/model`.
- Reserves an Atom-owned Artifact-ID broker for tool-using agents; it is not implemented by granting a workspace.

- [x] Document the no-filesystem invariant and the migration matrix.
- [x] Document that a future tool must take Artifact IDs, never a host path.
- [x] Link the implementation and remaining broker work to issue #17.
- [x] Run documentation and policy tests.
- [x] Commit `docs: define artifact-only agent policy`.

### Task 4: Release and verification

**Files:**
- Modify: `README.md`
- Modify: release/version metadata required by Atom packaging
- Test: complete repository suite

- [ ] Add a security note naming sealed newsletter Stages and exclusions.
- [ ] Run `python -m unittest discover -s tests -p 'test_*.py'`.
- [ ] Run packaging checks and inspect the generated CLI command for a sealed Stage.
- [ ] Create a release and publish the issue/PR links with the release notes.

## Self-review

- The plan keeps direct filesystem removal scoped to agent Stages; server, GPU, and deterministic Skills do not change.
- It preserves multimedia behavior while proving text/JSON isolation.
- The Artifact-ID broker is explicitly a follow-up in issue #17, not a false claim that generic external tools are already mediated.
