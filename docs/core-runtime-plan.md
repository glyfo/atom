# Core runtime plan

Status: plan. This document says how Atom becomes an implementation of AI Factory Core 0.7.17, with a domain-independent runtime core and one adapter per Factory. Nothing here is implemented yet.

## Goal

A new Factory is added by writing definitions, Skills and, only when it needs one, an adapter. The runtime core is never edited for a Factory. Media, Brand, Web and every later Factory sit on the same core.

Acceptance test of the whole plan: a Factory that has nothing to do with media runs end to end on the core, with no change to the core.

## Architecture

```text
atom (CLI, server)                composition root: wires ports to implementations
  |
  +-- factory_core/               generic runtime, standard library only, no domain names
  |     definitions/              load, validate against the pinned Core schemas, hash a snapshot
  |     records/                  Run, Stage execution, Attempt, Artifact instance, Evidence; append-only store
  |     scheduler/                ready Stages from the Artifacts they need; gates; recovery policy
  |     skills/                   resolve a Skill from skill.yaml; run it through an executor port
  |     acceptance/               what a consumer checks before it takes an instance (OPS-009)
  |     ports.py                  Protocols: SkillExecutor, AgentExecutor, HumanGate, ArtifactStore, Clock
  |
  +-- factories/<id>/             definitions only, in the Core format
  +-- factory_adapters/<id>/      everything specific to one Factory: input preparation, Skill handlers
```

Dependency rules, enforced by a test that reads the imports:

1. `factory_core` imports nothing from `factory_adapters`, `factories`, `media_*`, `atom_client` or any domain module.
2. An adapter imports `factory_core.ports` and nothing else of the core.
3. Only the composition root imports both.

Presentation fields that Core does not define (`display_name`, `folder_name`, `owner`, `production_phase`) leave the definitions and live in `factories/<id>/presentation.yaml`, read only by the adapter and by the views.

### Skill execution protocol

This is an Atom decision, not a Core one. A Skill of type `executable` or `hybrid` has an entrypoint that Atom runs as a subprocess, with a timeout, a request on standard input and a result on standard output.

```text
request   {run, stage, attempt, inputs: [instance reference], params, workspace}
result    {outputs: {<artifact id>: <path>}, verdicts: {<criterion id>: pass | fail, reason}, notes}
```

The Stage names its output Artifacts, so the core collects them by id and no per-Stage collector is needed. Today's Python handlers become entrypoints, or are registered by an adapter as in-process executors behind the same port. An `instructional` Skill is handed to the `AgentExecutor` port with its `SKILL.md`. With no agent configured, the core refuses the Stage with a recorded reason and does not pretend to run it.

### Records

The core writes each record as a document validated against the Core schema at the moment it is written. History is append-only: a new Attempt, a new instance and a new evidence record are new files, and a status change is a new revision of the record. A Run stores the hash of the Line and Stage definitions it started with. A Run is `running` with a `wait_reason` while it waits for a person.

## Delivery

Strangler approach: `factory_core` is built next to `factory_runtime`, the Factories move over one at a time, and `factory_runtime` is deleted when the last one has moved. Atom keeps working at every step.

| Phase | Content | Exit criteria |
| --- | --- | --- |
| 0. Baseline | Isolated worktree from `origin/main`. Run the Factory tests. Record the result. | The baseline is written down. (Done: 41 tests pass on `origin/main`.) |
| 1. Make the current runtime safe | Fix the exception boundary of `resume`, typed errors for corrupt records, validation of run and stage ids, one atomic writer, a timeout for the subprocess. Small, reversible, with a test for each. | Each failure path has a test, and nothing else changes. |
| 2. Core skeleton | Ports, record types, the pinned Core schemas, the append-only store, the definition snapshot, the scheduler, acceptance. Proven with a small deterministic toy Factory kept as a test fixture. | The toy Factory runs end to end. The import-boundary test passes. |
| 3. Skills | Skill resolver from `skill.yaml`, subprocess executor with timeout and bounded output, agent port with explicit refusal, `executor` and `mode` honoured. | Executable, hybrid and instructional Skills each have a test. |
| 4. Gates and recovery | `wait_reason`, one `approve(run, gate)` bound to the artifact digest, a recovery policy with automatic attempts, review loops as a gate result. | The lifecycle tests of the toy Factory cover waiting, retry, failure and stale input. |
| 5. Brand | Definitions to the Core format. Brand adapter. | The Core validator passes on Brand. The Brand tests pass on the new core. |
| 6. Media | Definitions to the Core format. Media adapter takes over the argument tables, collectors, profile resolution and review invalidation of `runner.py`. | The Core validator passes on Media. A golden run with the fake Atom produces the same Artifacts as before. |
| 7. Second domain | A Web Factory definition from the Core reference, and one more Factory, run with fake Skills. Artifacts move between Factories by instance reference. | They run with no change to `factory_core`. This is the acceptance test. |
| 8. Retire the old runtime | Delete `factory_runtime`, the legacy run-store migration and the media defaults. Update the documents. | One runtime remains. |
| 9. Findings | A list of what Core does not cover or covers badly, with a proposal for each. Each approved item is a 0.7.x release of Core. | The list is delivered. |

## Quality bar

Applies to every change:

- Tests first. A behaviour has a test that fails without it.
- Records are typed (dataclasses or `TypedDict`) and validated against a schema when written.
- No bare or silent `except`. A corrupt record raises a typed error and is never read as empty.
- Every write goes through one atomic writer. Every subprocess has a timeout and bounded output.
- Ids that become paths are validated.
- Functions stay short enough to read at once, and a function over 60 lines needs a reason.
- The import-boundary test is part of the suite and never skipped.
- The Core definition validator runs on every Factory in the suite.

## Known gaps in the current runtime

Found by reading, with the evidence in the review:

- Six `awaiting_*` statuses instead of `running` with `wait_reason`.
- A status `blocked` that Core does not define.
- Records are rewritten in place.
- The Line and the Stages are re-read from disk during a Run.
- Acceptance checks only that a validated instance exists.
- Only the Factory form of origin exists, and the digest is a bare `sha256`.
- `executor` is not read and `mode` is a label.
- `SKILL.md` is never used to run a Skill.
