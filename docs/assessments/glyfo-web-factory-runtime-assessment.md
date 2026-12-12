# Glyfo Web Factory Runtime: readiness assessment

Date: 2026-12-12

## Decision

Build one small, reusable AI Factory Runtime that implements the universal Operations contract, then run Web, Media, GTM, Sales, and other Factories on that runtime. Do not build one runtime per Factory. Keep AI Factory Core as the specification and conformance source; the runtime is a separate implementation package. Factory-specific code should be a thin adapter for domain tools, not another coordinator, Run store, Artifact registry, or execution model.

The current Atom `factory_runtime.LocalRunner` is not that shared runtime yet. It has reusable persistence and Artifact patterns, but its execution path is coupled to Media stages, review states, profiles, and Atom Skill bindings. The migration target is to extract the universal Operations mechanisms behind stable interfaces and then keep Media-specific behavior in a Media adapter.

The supplied requirements are a viable target, but they are not an executable configuration of the current Web Factory. The highest-risk gap is the mismatch between the requested external Artifact types and the inputs declared by the existing Web Line. The current `.aifact` files are neutral examples; none is approved Glyfo business input. A complete Glyfo-branded release cannot be truthfully produced until those inputs are supplied or their contracts and the Web definition are deliberately reconciled.

## Repository facts

| Area | Observed state | Consequence |
|---|---|---|
| AI Factory baseline | Tag `v0.7.16` exists. The checked out sibling repository is `v0.7.17`. | Pin implementation compatibility to the `v0.7.16` tag and record the actual definition versions loaded. Do not silently develop against the moving checkout. |
| Core boundary | Core defines Factory, Line, Stage, Skill, and Artifact, plus Operations requirements. It explicitly defines no runtime, engine, model adapter, storage, or orchestration implementation. | Put the runtime in Atom, not in AI Factory Core. Keep `ExecutionTask` private to the runtime. |
| Web definition | Web Factory is version `2.0.0`: seven Lines, 38 Stages, 47 Artifact contracts, seven human gates, and 22 example scenarios. The reference doc says definition conformance is validated for representability; it explicitly says no Operations implementation exists there. | “Web Factory validated” means its definitions pass checks. It does not mean it can execute or produce a site. |
| Initial web production | `presence-development` `1.0.0` consumes `positioning-statement`, `capability-profile`, and `brand-profile`; it outputs `release-candidate` and `claim-register`. `presence-publication` is a separate Line with approval and publication stages. | The proposed four-package input set cannot directly start the existing production Line. |
| Current Atom runtime | `factory_runtime` contains `DefinitionRepository`, filesystem `RunStore`, `ArtifactRegistry`, `StageView`, and `LocalRunner`. `LocalRunner` resolves Atom-bundled definitions and invokes Atom CLI Skills through `AtomExecutor`; its behavior and statuses include newsletter-specific assumptions and gates. | Reuse only proven low-level filesystem ideas. Do not widen the media runner into the Web engine or change its semantics to fit Web. |
| Existing interfaces | Atom commands are `atom factory run <factory> <line>` and related media/brand operations. The current runner executes configured Atom commands, not arbitrary AI Factory stages. | Add a separate Web runtime interface or explicit Web subcommands. Avoid changing existing Media Factory behavior. |
| AIFact packages | AI Factory includes seven real ZIP `.aifact` fixtures and their working directories, including `business-strategy`, `positioning-statement`, `design-system`, and `static-site`. Its docs explicitly call the fixtures neutral/invented. | They prove the package format and are useful conformance fixtures, but must never be treated as Glyfo-approved inputs. No `brand-strategy` or `experience-strategy` Artifact contract/package is present. |
| Package tooling | Core `v0.7.17` states that package reading, validation, packing, unpacking, and acceptance belong to an implementation, not Core. `v0.7.16` contains a historical reference tool; it is not a runtime contract. | Atom needs its own safe AIFact reader/validator. Do not make production depend on importing a script from a sibling checkout. |
| Codex | Local CLI is `codex-cli 0.175.0`. `codex exec` supports non-interactive stdin prompts, JSONL output, last-message output, `--cd`, and sandbox selection including `workspace-write`. | A Codex executor can use documented CLI behavior. Keep sandboxing enabled and give it only an isolated task workspace. |
| Astro/site | Node `v22.20.0` is available. No `astro` executable, Astro project, or approved Glyfo Web input packages were found in the inspected workspace. | The website runtime can prepare and validate an Astro project, but must install/pin dependencies and must not claim a completed production without running the real build and independent checks. |
| Existing Glyfo identity | `../agent-logo` documents a LinkedIn identity with the line “Nothing is reliable alone. Factories are.” and a different tagline. The request supplies a newer business direction: “Business made easier,” “Focus on your business,” etc. | These are different identity systems. Do not combine the older logo/copy with the supplied direction until the business selects an authoritative brand Artifact. |

## Definition-to-runtime mapping

The existing Web Line already expresses a reasonable first-site production sequence:

```text
positioning-statement + capability-profile + brand-profile
  → claims.register
  → presence.plan
  → presence.write
  → presence.design
  → presence.build (Astro is a possible implementation choice)
  → presence.test
  → presence.review (human gate)
  → candidate.assemble
  → release-candidate
```

The existing publication Line is separate by design:

```text
release-candidate + publication-target
  → release.approve (human gate)
  → release.publish
  → release.verify
  → release.record
  → presence-release
```

For the requested first local MVP, execute `presence-development` through `release-candidate`; do not run `presence-publication` against production. The website can be built locally and previewed. A deployable Astro build is an output candidate, not evidence of business approval or a production release.

### Input-contract discrepancy

Requested inputs:

```text
business-strategy
brand-strategy
design-system
experience-strategy
optional website brief
```

Existing Web contracts instead require `positioning-statement`, `capability-profile`, and `brand-profile`. Existing Web definitions also produce `design-system` in `presence.design` and derive the experience structure as `presence-plan`; neither `brand-strategy` nor `experience-strategy` exists as an Artifact type.

These are not aliases that the resolver should silently equate. Before executing the Line, make one explicit contract decision:

1. **Preferred minimal compatibility:** have the external producer provide the existing Web input contracts (`positioning-statement`, `capability-profile`, `brand-profile`), plus optional `design-system` and brief as additional context; or
2. **Definition evolution:** add the requested external Artifact contracts in the Web reference factory and version the affected Line/Stages so the inputs are consumed explicitly, with no hidden adapter that invents a Factory Run.

Choose option 1 for the first runtime demonstration if ChatGPT can produce those existing contracts. Choose option 2 only if `brand-strategy` and `experience-strategy` are intentional stable business products that should be consumed by more than this one run. Do not coerce `experience-strategy` into `presence-plan`: the former is strategic input, while the latter is a Web Factory output.

The business direction in the task is approved initial context, but it is not enough by itself to truthfully construct every required input. In particular, no authoritative capability facts, proof points, approved color/type tokens for the website, or explicit site architecture were found. Unsupported claims must remain gaps, as the Web definition requires.

## Runtime gap analysis

### The intended shared runtime boundary

```text
AI Factory Core (specification + schemas + conformance)
                    │ defines contracts
                    ▼
AI Factory Runtime (one small shared Operations implementation)
  ├─ Definition loader and version resolver
  ├─ Artifact/package resolver and immutable references
  ├─ Dependency-based Stage coordinator and bounded recovery
  ├─ Executor interface: agent, human, deterministic logic
  ├─ Independent acceptance/contract validation
  ├─ Run/Stage/Attempt/Evidence recording and resume
  └─ Local filesystem backend first
                    │ extension interfaces
          ┌─────────┴──────────┐
          ▼                    ▼
  Factory definitions     Domain adapters
  Lines/Stages/Skills/    Web: Codex + Astro + web checks
  Artifact contracts      Media: Atom skills + HyperFrames
                           GTM: research/brand tools
```

The Runtime is generic about production mechanics, not about business meaning. It knows how to load a Stage, resolve its declared Artifact references, invoke an executor, validate outputs, record evidence, and continue or stop. It does not know what a newsletter, website, brand, sale, or customer means. Those semantics stay in the Factory definitions, Artifact contracts, Skills, and optional domain adapters.

Keep the first shared runtime deliberately small: one process, local filesystem, sequentially schedule ready Stages, bounded retries, no database, no distributed queue, no global service registry, and no new Core entity. Add a provider interface only at real extension seams: executor, artifact store, and validators. Start with filesystem storage and Codex/command/human execution adapters. Do not make every operation a plugin.

### Reusable from Atom

- Human-readable Run directory organization and append-only stage attempts.
- Atomic JSON persistence patterns and SHA-256 artifact identity.
- Artifact-by-reference storage and immutable content copies.
- Stage input/output/evidence views and a single run trace.
- Existing skill inventory and validated deterministic commands.

### Must be generalized once for all Factories

- A generic definition loader that reads the pinned Core/repository format, validates Factory/Line/Stage/Skill/Artifact references, and preserves definition versions.
- AIFact package ingestion: archive path/size/ratio limits, safe extraction, first `mimetype` entry, manifest schema, complete inventory and hashes, embedded contract comparison, entrypoint checks, required-field/schema validation, provenance, exact contract version, and compatibility/acceptance results.
- A Stage DAG resolver based on Artifact producers and consumers, not a fixed list of media stages or binding JSON.
- A bounded executor interface with (a) Codex using `codex exec` in a dedicated workspace and (b) a deterministic command executor with explicit allowlisted commands, timeout, environment, and output paths.
- Per-task workspace/context builder. Inputs are copied or mounted read-only; Codex only writes `outputs/`; business Artifacts and Factory definitions stay outside the writable area.
- Candidate validation before registration, bounded repair on the failed Stage only, and stop-on-unaccepted-dependency behavior.
- Run/Stage execution/Attempt/evidence records that meet Operations semantics: four Run statuses (`requested`, `running`, `done`, `failed`), human waiting represented as `running` plus `wait_reason`, append-only attempts, Artifact references and versions, and truthful cost/token availability.
- Safe resume from accepted immutable Artifact instances. Cache keys must include input digests, contract versions, Stage/Skill definition digests, executor settings, and tool versions.

### Thin Web adapter, after the shared runtime exists

- Astro build command and web-specific output validator.
- Web-specific semantic checks for claims, information architecture, copy, accessibility requirements, and brand alignment.
- A mapping from the Web Line's declared Skills and Stages to generic executor requests.
- No Web-specific Run store, coordinator, package loader, retry model, or trace format.

### Not needed for the MVP

Database, distributed queue, cloud provider, global registry, model router, multi-agent framework, automatic deployment, Media Factory changes, or a new Core entity. A local filesystem Run store and one sequential/dependency-aware worker are sufficient.

## Smallest implementation path

### Phase 0 — Freeze the contracts

1. Pin the Web definition snapshot and Core conformance tooling to AI Factory `v0.7.16`; record checksums/versions in the implementation manifest.
2. Resolve the input discrepancy above. The simplest run needs valid external `positioning-statement`, `capability-profile`, and `brand-profile` packages. Optionally add `design-system` and a website brief only after their contracts are settled.
3. Produce real Glyfo inputs directly in ChatGPT with `produced_by.kind: direct` (or `imported` when appropriate). Do not use the reference package’s example Run provenance.
4. Keep neutral Core packages only under test fixtures and label them as such.

### Phase 1 — Shared runtime skeleton

Add a reusable runtime package inside Atom initially (with a package boundary that can later be published independently), not a Web-specific engine and not a Core extension. Keep existing media commands operational through an adapter while extracting shared operations. Start with:

```text
factory_runtime/
  definitions.py       shared Core definition loading and version resolution
  aifact.py            shared safe package inspect/validate/resolution
  context.py           minimum Stage-specific context and read-only inputs
  task.py              private ExecutionTask representation
  executors/           shared Codex, deterministic command, and human adapters
  operations.py        shared Run, Stage, Attempt, Artifact and evidence records
  coordinator.py       shared dependency graph, retries, stop/resume
  validators.py        shared schema/package validation and acceptance interface
  cli.py               validate / inputs validate / plan / run / status / resume / outputs
  adapters/
    media.py           bridge current Atom Media Skills and review operations
    web.py             Astro commands and web-specific checks
```

Use `~/agents/atom-run/<factory>/<line>/<run-uuid>/` for execution data, separate from source and definitions. Within each run retain a short README, `run.json`, `trace.json`, Stage directories in definition order, attempts, evidence and accepted output references. The same Operations layout and trace semantics apply to Web and Media. Do not copy a second final website into a separate package tree; make the accepted `release-candidate` point to the single built site artifact.

### Phase 2 — Prove the shared runtime with Web

Use only the existing eight Stages of `presence-development`. Codex handles the reasoning/generation work declared by a Stage's Skills. Deterministic tools run Astro build, schema checks, accessibility/performance/link checks, candidate assembly, and output packaging. `presence.review` is an explicit human gate; no runtime flag may auto-approve it. Preserve approval decision as a record and only then allow `candidate.assemble`.

If the user's desired initial production is intentionally approval-free, evolve the Web Factory definition through a new version instead of bypassing its gate in runtime. The supplied request says distinguish technical acceptance, brand acceptance and business approval, so retaining the gate is the consistent choice.

### Phase 3 — Astro site and independent validation

Use an isolated Astro source workspace as the `presence-build` payload. The deterministic build should emit a static distribution directory plus source revision and command evidence. Verify build, type checking, broken internal links, responsive browser viewports, accessibility, SEO metadata, and interactions independently. Semantic reviewers inspect source fidelity, brand alignment and unsupported claims. The runtime records unavailable token/cost fields as unavailable, never zero.

Generate only content supported by accepted claims and the supplied Glyfo direction. Do not invent customers, metrics, proof, pricing, guarantees, partnerships, or services. Existing LinkedIn logo/copy must not be imported automatically because it conflicts with this brief.

### Phase 4 — Prove cross-Factory reuse and conformance evidence

Change one direct input Artifact and demonstrate that only dependent Stages rerun. Then run a small Media Line through the same core runtime behind the Media adapter, proving the coordinator, Operations records, Artifact references, resume, and trace semantics are shared. Preserve old accepted Artifact instances. Add tests for malformed and hostile AIFact archives, digest mismatches, invalid contract versions, dependency blocking, attempt retry, interrupted Codex execution, path traversal, timeout, stale cache invalidation, and preservation of the previous accepted output after a failed candidate.

## Acceptance matrix

| Requirement | Current result | Completion evidence needed |
|---|---|---|
| AI Factory definitions validated | Reference claim exists, Core tool validates definitions; this turn did not run conformance | Run pinned v0.7.16 conformance checks on the exact definition snapshot |
| Requested external inputs exist | No Glyfo input packages found; only neutral fixtures exist | Four valid, exact-version, integrity-checked Glyfo packages plus optional brief |
| AIFact package handling | Not present in Atom's Web runtime; Core 0.7.17 intentionally has no package implementation | Atom validator covers PKG requirements and hostile archive cases |
| Generic Web execution | Not implemented; Atom runner is media-specific | Executable Web Lines with real Run/Stage/Attempt records |
| Codex executor | CLI installed; Atom runtime adapter absent | Real `codex exec` task in isolated workspace, result captured, sandbox preserved |
| Deterministic executor | Subprocess pattern exists for Atom Skills only | Allowlisted build/test executor with timeout and environment policy |
| Astro website | No Astro project found | Actual built static site tied to accepted Artifacts |
| Technical validation | Current Web definition specifies acceptance; runtime does not perform it | Independent build, accessibility, performance, links, responsive and functional evidence |
| Business / brand acceptance | Not present for this Web runtime; existing Line includes a human review Stage | Review record with explicit reviewer role, decision and referenced candidate |
| Resume / incremental work | Media Run resume exists but is media-bound | Web Run resumes only affected unaccepted Stages; unchanged outputs reused by full dependency key |
| Production release | Not authorized by supplied spec | Keep publication out of scope; local candidate/preview only |

## Commands and implementation report requirements

Codex CLI inspection was local and read-only. The installed CLI reports `codex-cli 0.175.0`; `codex exec --help` documents `--cd`, `--sandbox`, `--json`, stdin prompt support, and `--output-last-message`. The runtime should pin/record the CLI version and use `--sandbox workspace-write`; it must not use `--dangerously-bypass-approvals-and-sandbox`.

The next implementation increment should deliver Phase 0 and the shared-runtime core of Phase 1, then migrate one existing Media Line through a compatibility adapter and execute Web `presence-development` with approved inputs. That sequence proves the runtime is shared before adding domain integrations. Test package ingestion and graph loading before invoking Codex against business inputs. Report each deliverable as implemented/tested, implemented/not tested, unavailable, or blocked. Do not claim the end-to-end website is complete until the actual Astro output and evidence exist.

## Work performed for this assessment

- Inspected the Atom runtime modules, its media/brand Factory catalog, CLI commands, and local Codex CLI help.
- Inspected the AI Factory `v0.7.16` tag, the checked out `v0.7.17` spec, Web use case, `presence-development`/`presence-publication` Lines, relevant Stages, Artifact contracts and package fixtures.
- Ran the full conformance command from an archived, temporary copy of the exact `v0.7.16` tag at `/tmp/ai-factory-v0.7.16.L95UcL`: definition validation passed for all Factories; 73 specification, 13 Factory and 12 scenario-representability tests passed. Runtime integration and business outcome evaluation each report 0 executed, as expected because Core does not include a runtime.
- No Atom runtime implementation, Factory definition, business Artifact, website source, or existing Run was changed or generated by this assessment. The only repository change is this assessment document.
- No Atom runtime tests or website build were run.
