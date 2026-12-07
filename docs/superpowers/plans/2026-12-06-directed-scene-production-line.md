# Director-led scene production line implementation plan

> **For agentic workers:** Implement this plan inline, one task at a time. Preserve the existing Atom Factory, Artifact, Skill, and HyperFrames contracts unless a task below explicitly versions them.

**Goal:** Turn `newsletter-to-video` into a director-led production flow that plans the story, builds reviewable scene components, approves the sequence, and renders the final master only after the scenes work together.

**Architecture:** Extract source facts first. Use the existing blueprint stage to produce a directorial treatment, then create a scene plan that assigns reusable media blocks and GPU requirements to each scene. Build each scene as an independently traceable HyperFrames component, render short previews on the remote GPU, review scenes and sequence before a single final master render, and return all evidence and assets to the local Run.

**Tech Stack:** Atom Factory YAML definitions, versioned Artifact contracts, Atom Skill registry and CLI, Python Run runtime, OpenTelemetry OTLP/JSON, HyperFrames, Three.js/WebGL, FFmpeg, remote Atom Server GPU rendering.

## Global constraints

- Keep the complete Run and its deliverables under the caller's `--output-dir`, normally `/tmp`.
- Use the Atom Server GPU for generated visual assets, Three.js/WebGL scenes, scene previews, and final video rendering when those operations require GPU execution.
- Keep source extraction, story direction, scene planning, approvals, and run orchestration in the existing Atom Factory runtime.
- Send render bundles to the Atom Server as temporary job inputs. Return artifacts to the Run and remove server-side temporary files when the job ends.
- Use HyperFrames as the composition and rendering engine. Do not add Remotion, a second renderer, or a new agent runtime.
- Preserve the existing human approvals for generated assets and final release. Add scene review evidence without treating successful rendering as visual approval.
- Render scene previews for review. Render the final master once after sequence review, except when a failed review requires another iteration.
- Keep image, voice, and source provenance, seeds, content hashes, provider, GPU, and render measurements in the Run evidence where the server supplies them.
- Do not claim that a GPU was used unless the render or generation manifest reports the hardware backend.

## Current implementation map

- The Line is `factories/media/lines/newsletter-to-video.yaml`.
- Stage contracts are in `factories/media/stages/*.yaml`; Artifact contracts are in `artifacts/<artifact-id>/artifact.yaml`.
- Stage-to-command bindings are in `factory_bindings/atom-local/newsletter-to-video.json`.
- The Run executor and typed requests are in `factory_runtime/runner.py`; stage folders and OTLP/JSON traces are in `factory_runtime/stage_view.py`.
- Storyboard and timeline construction live in `atom_client.py`, `newsletter_storyboard.py`, and `media_scene.py`.
- Reusable visual blocks are defined in `media-blocks/catalog.json` and resolved by `media_blocks.py`.
- Asset generation and review live in `scene_assets.py`; HyperFrames bundles and remote rendering live in `media_hyperframes.py` and the existing `scene-render` path.
- Existing tests to extend include `tests/test_factory_definitions.py`, `tests/test_factory_runtime.py`, `tests/test_factory_skill_bindings.py`, `tests/test_scene_assets.py`, `tests/test_media_hyperframes.py`, `tests/test_server_hyperframes.py`, and `tests/test_media_review.py`.

## Target Line

Keep the current stage IDs where they still describe the same job. Add the minimum stages needed to make the production decisions and scene outputs visible as Artifacts:

1. `profile.resolve`
2. `content.extract`
3. `video.blueprint.design` as the director stage
4. `scene.plan`
5. `voice.generate`
6. `assets.produce`
7. `assets.review`
8. `scene.component.build`
9. `scene.preview`
10. `scene.review`
11. `timeline.compose`
12. `motion.design`
13. `sequence.preview`
14. `quality.evaluate`
15. `video.render`
16. Existing audio, subtitle, thumbnail, validation, final review, package, and release stages

`scene.preview` and `sequence.preview` serve different reviews. The first checks each scene component in isolation. The second checks the story's full rhythm and continuity. Neither produces the publishable master.

## Artifact contracts

Create or revise these contracts in `artifacts/`:

- `content-brief`: include `topic`, `claims`, `metrics`, `entities`, `source_sha256`, and `sources`. Every claim and metric must carry one or more exact source excerpts. Keep the original source Artifact as the canonical input.
- `video-blueprint`: include `content_brief`, `resolved_media_profile`, `directorial_treatment`, `narrative`, and `quality_requirements`. It describes the idea and overall direction, not every rendered component.
- `scene-plan`: JSON with `source_artifact`, `profile_versions`, `duration_seconds`, `fps`, and a nonempty `scenes` list. Each scene has `scene_id`, `story_beat`, `purpose`, `narration`, `on_screen_text`, `duration_seconds`, `source_refs`, `layout`, `design_blocks`, `asset_brief`, `render_requirements`, `continuity_in`, `continuity_out`, and `review_checks`.
- `scene-components`: directory containing `manifest.json` and one directory per planned scene. Each scene directory contains the self-contained HyperFrames composition fragment, asset references, `component.json`, and its content hash. Store source assets in the Run Artifact store and link them by hash instead of duplicating them in each scene directory.
- `scene-previews`: directory containing one representative frame or short preview per scene, a labelled contact sheet, and `manifest.json` with scene ID, component hash, dimensions, renderer, and execution provider.
- `scene-review-report`: JSON with a review record for every scene. Each record contains `scene_id`, `decision`, `checks`, `findings`, and `requested_changes`. Decisions are `passed` or `revise`.
- `sequence-preview`: directory containing a low-resolution sequence preview, contact sheet, timing manifest, and continuity review checklist.
- `sequence-review-report`: JSON with pacing, visual continuity, source coverage, title legibility, narration alignment, and a `passed` or `revise` decision.

Do not use `quality-report` for every quality question. Keep it for final quality evaluation. Add distinct Artifact IDs for `scene-review-report` and `sequence-review-report` so consumers resolve the intended review.

## Implementation tasks

### Task 1: Make `content.extract` an actual source extraction Stage

**Files:**

- Modify: `factories/media/stages/content.extract.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `artifacts/content-brief/artifact.yaml`
- Modify: `factory_runtime/runner.py`
- Modify: `atom_client.py`
- Test: `tests/test_factory_runtime.py`
- Test: `tests/test_factory_skill_bindings.py`

**Change:** Stop mapping `text.extract` to `scene-compose`. Have `content.extract` call Atom's existing structured extraction capability with an explicit content brief schema. Validate every claim, metric, and quote against the newsletter before registering `content-brief`.

**Acceptance:** The Stage does not create a storyboard or a video blueprint. Each factual item has exact source evidence. A number absent from the newsletter fails the Stage. The Stage attempt records the input newsletter hash, extraction model, response hash, and elapsed time.

### Task 2: Make `video.blueprint.design` produce the directorial treatment

**Files:**

- Modify: `factories/media/stages/video.blueprint.design.yaml`
- Create: `artifacts/directorial-treatment/artifact.yaml`
- Modify: `artifacts/video-blueprint/artifact.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `atom_client.py`
- Modify: `factory_runtime/runner.py`
- Test: `tests/test_factory_runtime.py`
- Test: `tests/test_storyboard.py`

**Change:** Keep this as the director's decision Stage. Add `directorial-treatment` to its declared outputs. Produce a treatment with the story thesis, opening promise, narrative progression, conclusion, visual motifs, pacing curve, audio intent, and constraints. Link each factual beat to `content-brief` claim IDs. Do not put per-scene animation parameters here.

**Acceptance:** The treatment uses only extracted source claims. It identifies the opening, middle progression, and ending. It explains how visual motifs evolve across the story and remains compatible with the resolved brand and format profiles.

### Task 3: Add `scene.plan` and select reusable blocks before asset generation

**Files:**

- Create: `factories/media/stages/scene.plan.yaml`
- Create: `artifacts/scene-plan/artifact.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `media_blocks.py`
- Modify: `media-blocks/catalog.json`
- Modify: `factory_runtime/runner.py`
- Test: `tests/test_factory_definitions.py`
- Test: `tests/test_factory_runtime.py`
- Test: `tests/test_media_skills.py`

**Change:** Add `scene.plan` after `video.blueprint.design` and before `voice.generate` and `assets.produce`. Resolve approved catalog IDs for narrative role, layout, typography, imagery, graphics, motion, transition, and audio. Copy the resolved stack into each scene-plan entry. Include GPU requirements for generated images and WebGL/Three.js scenes. Keep the scene plan independent of any rendered assets.

**Acceptance:** Every scene has a unique ID, a source-backed story beat, a positive duration, one approved layout, a valid reusable block for each required layer, a text-safe-area rule, an asset requirement, and review checks. Scene durations sum to the Line target. Unknown block IDs fail before GPU work starts. The agent can build a production from the `scene-plan` and catalog without searching the repository for component IDs.

### Task 4: Generate visual assets from the scene plan on the Atom Server GPU

**Files:**

- Modify: `factories/media/stages/assets.produce.yaml`
- Modify: `factories/media/stages/assets.review.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `scene_assets.py`
- Modify: `atom_client.py`
- Modify: `factory_runtime/runner.py`
- Test: `tests/test_scene_assets.py`
- Test: `tests/test_factory_skill_bindings.py`

**Change:** Make `assets.produce` consume `scene-plan` rather than infer asset needs from the storyboard again. Generate each requested image through the paired Atom Server image service. Build Three.js source assets from the approved graphics blocks and render them with remote WebGL during component preview. Store prompt, model, seed, profile, server provider, GPU name, elapsed time, asset SHA-256, and rights/provenance for each generated image when available from the server response.

**Acceptance:** The Stage fails if a required image is missing or the server does not report the requested image service ready. GPU-required assets cannot silently fall back to local CPU generation. The asset review report lists assets by `scene_id` and links each one to the plan entry that requested it.

### Task 5: Build independently reviewable scene components

**Files:**

- Create: `factories/media/stages/scene.component.build.yaml`
- Create: `artifacts/scene-components/artifact.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `media_scene.py`
- Modify: `media_hyperframes.py`
- Modify: `factory_runtime/runner.py`
- Modify: `factory_runtime/artifacts.py`
- Test: `tests/test_media_hyperframes.py`
- Test: `tests/test_factory_runtime.py`

**Change:** Build one HyperFrames component per `scene-plan.scenes[]` entry using the existing catalog blocks. Components share the same profile tokens, fonts, safe areas, motion definitions, and transition rules. Keep text, assets, narration, and animation timing scoped to their scene. Make each component deterministic with a content hash and explicit dependencies.

**Acceptance:** A component can be rebuilt when one scene changes without rebuilding unchanged components. The component manifest records its scene ID, plan hash, assets, block IDs, duration, dependencies, and rendering requirements. No React or Remotion source is generated.

### Task 6: Render and review scene previews before the sequence

**Files:**

- Create: `factories/media/stages/scene.preview.yaml`
- Create: `factories/media/stages/scene.review.yaml`
- Create: `artifacts/scene-previews/artifact.yaml`
- Create: `artifacts/scene-review-report/artifact.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `factory_runtime/runner.py`
- Modify: `factory_runtime/stage_view.py`
- Modify: `factory_runtime/contracts.py`
- Modify: `factory_runtime/run_store.py`
- Modify: `schemas/stage.schema.json`
- Modify: `atom_client.py`
- Modify: `media_hyperframes.py`
- Test: `tests/test_server_hyperframes.py`
- Test: `tests/test_media_review.py`
- Test: `tests/test_factory_runtime.py`

**Change:** First verify the pinned HyperFrames producer can capture a selected scene frame or short scene preview. Use that supported interface to render previews remotely with WebGL on the Atom Server GPU. If it cannot capture a single frame, render a short low-resolution preview clip, extract review frames on the client, then discard the clip from the Run intermediates. Return the preview images, component manifest, and GPU execution manifest to the Run. Produce a labelled contact sheet with one folder per scene.

The scene review report must score source relevance, text clipping, title hierarchy, safe areas, asset presence, missing/blank frames, and 3D/WebGL readiness. Add a `review-submission` gate and `awaiting_scene_review` Run state to the stage schema, runner, and Run store. Accept a JSON review file through `atom factory submit-scene-review RUN_ID --input review.json`. An agent or operator can mark individual scenes `passed` or `revise`, include concrete changes, and identify reviewer/model/version. Resume must rebuild only revised scene IDs, retain each attempt and trace span, and preserve unchanged component hashes.

**Acceptance:** Every planned scene has a preview and review record. A WebGL scene passes only when the remote manifest confirms hardware WebGL on the expected NVIDIA device and the scene reports a rendered frame. A blank or missing WebGL canvas fails the scene. The preview/review folder makes it possible to identify a scene without opening the final video.

### Task 7: Compose and review a sequence preview before the master render

**Files:**

- Create: `factories/media/stages/sequence.preview.yaml`
- Create: `factories/media/stages/sequence.review.yaml`
- Create: `artifacts/sequence-preview/artifact.yaml`
- Create: `artifacts/sequence-review-report/artifact.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `factory_runtime/runner.py`
- Modify: `factory_runtime/contracts.py`
- Modify: `factory_runtime/run_store.py`
- Modify: `schemas/stage.schema.json`
- Modify: `atom_client.py`
- Modify: `media_scene.py`
- Modify: `media_motion.py`
- Test: `tests/test_media_motion.py`
- Test: `tests/test_media_review.py`
- Test: `tests/test_factory_runtime.py`

**Change:** Assemble approved scene components into the existing `timeline` Artifact, including the measured scene durations, narration, transition handles, audio cues, captions, and persistent visual motifs. Produce one low-resolution sequence preview on the remote GPU. Review narrative progression, scene-to-scene continuity, repeated layouts, pacing, voice alignment, source coverage, and the opening and ending before any final-quality render.

**Acceptance:** The sequence preview covers the exact target duration. Scene boundaries and transitions remain inside their scene tracks. Add a `review-submission` gate and `awaiting_sequence_review` Run state. Accept a JSON review file through `atom factory submit-sequence-review RUN_ID --input review.json`. An agent or operator can return `revise` with specific scene IDs and concrete changes; only affected scenes flow back through component build and scene preview before a new sequence preview. Store reviewer/model/version, preview hashes, findings, and trace links. The final render Stage cannot begin while the review report is missing or failed.

### Task 8: Render, validate, package, and trace the approved production

**Files:**

- Modify: `factories/media/stages/quality.evaluate.yaml`
- Modify: `factories/media/stages/video.render.yaml`
- Modify: `factories/media/stages/video.review.yaml`
- Modify: `factories/media/stages/deliverables.package.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `factory_runtime/stage_view.py`
- Modify: `factory_runtime/runner.py`
- Modify: `media_motion.py`
- Modify: `docs/README.md` or the current Media Factory guide
- Test: `tests/test_factory_runtime.py`
- Test: `tests/test_server_hyperframes.py`
- Test: `tests/test_media_review.py`

**Change:** Render the final 1080×1920, 30 fps H.264 master once on `remote.gpu` after sequence approval. Add `sequence-review-report` as a required input to `video.render`. Preserve the current audio mix, ASR subtitles, thumbnail, deterministic validation, final review, package, and release approval. Record scene and Stage attempts as OTLP spans with `atom.scene.id`, plan/component/asset hashes, provider, renderer, GPU, elapsed time, and retry number. Keep failed attempts and superseding outputs visible in the Stage folders.

**Acceptance:** The master matches the approved sequence plan and duration; FFprobe validates the media; the render manifest verifies hardware use for GPU-required blocks; per-scene and sequence review reports passed; the package contains the approved video, poster, subtitles, manifest, and provenance. Server-side temporary compositions and previews are removed after artifact transfer.

### Task 9: Version the Line and document the operator workflow

**Files:**

- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `docs/newsletter-video-workflow.md`
- Modify: `tests/test_factory_definitions.py`
- Modify: `tests/test_factory_cli.py`

**Change:** Bump the Line version to `4.0.0` because the Artifact graph and stage sequence change. Document how to inspect a Run, open the director treatment and scene plan, review scene previews, submit scene-specific revision notes, review the sequence preview, and approve the final delivery. State clearly that the server renders temporary previews and returns them to the local Run.

**Acceptance:** Factory doctor validates all new stage and Artifact IDs. The guide includes exact CLI commands, exact output folders, approval points, and the GPU evidence fields. An existing v3.3.0 Run remains readable without migration.

## Validation sequence

1. Validate every Artifact contract and Stage dependency before running media generation.
2. Run focused tests for source extraction, scene planning, component hashes, per-scene retry behavior, preview manifests, sequence timing, and OTLP spans.
3. Run the full existing Factory and HyperFrames test suites after focused tests pass.
4. Run a small local fixture that builds the treatment, scene plan, and scene component set without contacting the server.
5. With the Atom Server online, run one representative GPU image, one Three.js scene, and a sequence preview. Confirm the returned manifests report the NVIDIA GPU.
6. Run the full newsletter Line in a new `/tmp` output directory. Review scene previews and the sequence preview before the final master render.
7. Verify the final Run folders, OTLP trace, artifact hashes, `awaiting_release_approval` state, and absence of retained render files on the server.

## Rollout order

Implement Tasks 1–3 first. They establish the director's source evidence, treatment, and scene plan without expensive GPU runs. Implement Tasks 4–6 next and validate one scene component end to end. Implement Tasks 7–8 after scene review works. Finish with Task 9 and the Line version bump. Do not move to final master rendering while scene or sequence review is untested.

## Out of scope

- New GPU video-generation models such as Wan.
- WebGPU, ray tracing, or a replacement renderer.
- Automatic publication to LinkedIn or another platform.
- Paid asset, music, voice, or video services.
- Changing the existing voice, subtitle, thumbnail, or release formats unless a new Artifact contract requires it.
