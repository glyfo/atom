# Newsletter to video production standard

> **For agentic workers:** Implement this plan inline, one task at a time. Keep the existing Atom Factory and HyperFrames contracts unless a task explicitly versions them.

**Goal:** Make the newsletter video Line readable to editors, producers, and publicists while keeping its source evidence, review decisions, and technical trace complete.

**Architecture:** Keep the current Atom Factory, Artifact, Skill, and HyperFrames contracts. Give each production Stage a plain-language name, one owner, one visible output, and a clear pass condition. Keep internal Stage IDs and OTLP spans stable for software and agent use. Run inexpensive editorial checks before remote image or render work, and require a human approval at each creative handoff.

**Tech stack:** Atom Factory YAML, Atom Run and Artifact records, Atom Server text and image inference, HyperFrames remote rendering, FFmpeg quality checks, OpenTelemetry OTLP/JSON.

## Global constraints

- Keep the production Line named `newsletter-to-video` and retain current technical Stage IDs unless a versioned migration proves necessary.
- Run text inference, image generation, previews, and final renders through the connected Atom Server.
- Do not silently substitute local rendering when the requested remote provider is unavailable.
- Keep every source claim linked to the newsletter or an approved reference.
- Do not render the final master until the producer approves the assembled cut.
- Separate technical checks from editorial judgment. Passing a file check does not mean that a video is good.
- Keep the full Run, evidence, decisions, attempts, and OTLP trace in one output folder.
- Do not claim a 100x quality improvement without a measured baseline. Treat 100x as the goal for reducing rework and increasing repeatability.

## Production language

Show producer-facing labels in the Run summary and folder index. Keep technical IDs in manifests and trace spans. Use this stage sequence:

| # | Producer-facing stage | Purpose | Review output | Gate |
|---|---|---|---|---|
| 01 | Project setup | Confirm audience, platform, duration, language, format, and approved brand profile. | One-page production brief. | Stop if a required input is missing or the profile is unapproved. |
| 02 | Source and fact check | Extract claims, figures, names, dates, and exact source passages from the newsletter. | Claim sheet with source links and hashes. | Stop if a factual claim has no source passage. |
| 03 | Editorial treatment | Set the central message, audience promise, opening hook, story arc, and closing takeaway. | Director's treatment in plain language. | Producer approves the direction before script and asset work. |
| 04 | Script and timing | Write narration, on-screen copy, scene duration, and opening and closing lines. | Timed script with claim references. | Stop on unsupported copy, duration mismatch, or unreadable text estimates. |
| 05 | Storyboard and shot list | Turn each script beat into a scene with purpose, visual type, shot direction, transition, and continuity notes. | Numbered storyboard and shot list. | Producer approves scene order and visual plan before image generation. |
| 06 | Visual assets | Generate or prepare approved images, charts, diagrams, and graphic elements. | Asset board with prompt, source, rights, hash, and intended scene. | Stop if any required asset is missing, unlicensed, or not reviewed. |
| 07 | Scene assembly | Build each scene from the approved script, assets, style tokens, and reusable motion components. | One labeled preview per scene. | Stop on clipping, missing assets, incorrect facts, or style violations. |
| 08 | Scene review | Review each scene for message clarity, visual fit, typography, and continuity. | Pass or revision note per scene. | Only approved or revised scenes enter the first cut. |
| 09 | First cut | Assemble approved scenes, narration, music, captions, and transitions into one review video. | Watermarked or review-quality sequence preview. | Producer reviews pacing, story, sound, and ending before master render. |
| 10 | Editorial review | Record exact changes against the preview hash and affected scene IDs. | Structured review decision and revision list. | Revisions invalidate only affected scenes and downstream outputs. |
| 11 | Master render | Render the approved cut on the remote Atom Server using the selected delivery format. | Final-resolution master and render evidence. | Start only after the first-cut approval. |
| 12 | Quality control | Check decode, duration, frame size, frame rate, audio, captions, safe areas, spelling, and visual continuity. | Technical QC report plus editorial checklist. | Fail on any critical defect; do not package a failed master. |
| 13 | Delivery | Package the approved video, thumbnail, caption file, post copy, and provenance. | Named delivery folder with a short index. | Require release approval and retain final hashes. |

## Changes to implement

### Task 1: Make the Run readable

**Files:** `factory_runtime/stage_view.py`, `factory_runtime/run_store.py`, `factory_runtime/runner.py`, `factories/media/stages/*.yaml`, `docs/newsletter-video-workflow.md`, `tests/test_factory_runtime.py`.

- Add a producer-facing `display_name`, `purpose`, `owner`, and `review_output` to each Stage definition.
- Generate `RUN_ID/README.md` and `production-board.md` from the selected Line. List stages in execution order with status, output path, review gate, and next action.
- Keep folders ordered by stage number and use readable names such as `03-editorial-treatment` while preserving the technical stage ID in `stage.json` and trace attributes.
- Add a glossary for brief, treatment, script, storyboard, scene, first cut, master, and delivery. Use these terms consistently in the CLI.

**Acceptance:** A producer can open the Run folder and find the current step, its output, and the next action without reading JSON or knowing Atom Skill names.

- [ ] Add producer-facing names and handoff descriptions to the Stage definitions.
- [ ] Generate the Run index and production board from the Line definition.
- [ ] Add readable stage folder names while preserving stable technical IDs.
- [ ] Add the production glossary to the workflow documentation.

### Task 2: Separate editorial approval from execution

**Files:** `factories/media/lines/newsletter-to-video.yaml`, `factories/media/stages/video.blueprint.design.yaml`, `factories/media/stages/scene.plan.yaml`, `factory_runtime/runner.py`, `factory_runtime/contracts.py`, `tests/test_factory_runtime.py`.

- Add approval gates after the editorial treatment, storyboard, scene previews, and first cut.
- Bind each gate to a review template that names the exact Artifact hash under review.
- Accept `approve` or `revise` decisions with concise findings and structured scene-specific changes.
- When a reviewer requests a revision, rerun only the changed scene and its dependent outputs. Keep previous attempts and review records.

**Acceptance:** A revision never silently reuses an approval from a different treatment, scene, or preview hash.

- [ ] Add the four creative approval gates.
- [ ] Bind approvals to exact Artifact hashes.
- [ ] Add structured approve and revise submissions.
- [ ] Re-run only changed scenes and dependent outputs.

### Task 3: Move inexpensive checks ahead of GPU work

**Files:** `newsletter_factory_stages.py`, `newsletter_storyboard.py`, `scene_assets.py`, `factories/media/stages/*.yaml`, `tests/test_newsletter_factory_stages.py`, `tests/test_storyboard.py`.

- Before image generation, validate source hash, claim evidence, narrative arc, script duration, scene coverage, approved style tokens, image requirements, target aspect ratio, estimated title fit, and asset rights fields.
- Before scene previews, validate every scene input, required font, layout bounds, render provider, and component dependency.
- Before the first-cut preview, require all scene reviews and run deterministic checks for repeated layouts, missing visual evidence, title overflow, empty frames, and voice-to-scene timing.
- Before the master render, require first-cut approval and a clean preview QC report.
- Record each check with `check_id`, `status`, `reason`, `artifact_hashes`, and `remote_operations_skipped` when a check prevents a remote request.

**Acceptance:** Invalid source, script, profile, storyboard, assets, or scene layout stops before the next long-running remote operation. Atom records the failed check and tells the producer what to fix.

- [ ] Validate source, narrative, script, style, layout, and rights before image generation.
- [ ] Validate scene inputs and provider support before preview rendering.
- [ ] Validate the complete scene set before sequence rendering.
- [ ] Validate approval and preview evidence before master rendering.
- [ ] Record failed checks and remote work skipped.

### Task 4: Make the style system consistent across scenes

**Files:** `media_profiles/compositions/editorial.json`, `media_profiles.py`, `media_style.py`, `media_scene.py`, `media_hyperframes.py`, `tests/test_media_profiles.py`, `tests/test_media_hyperframes.py`.

- Define named roles for headline, supporting line, body copy, metric, source label, caption, and closing action.
- Define consistent font family, weight, size range, line height, width, safe area, contrast, and maximum line count for each role.
- Require each scene to choose a semantic layout from the approved component set. Do not let a Stage invent its own typography or spacing.
- Require a visual motif and transition relationship for adjacent scenes so the first cut reads as one story.
- Add automated frame checks for text bounds, safe areas, contrast thresholds, blank frames, and missing assets. Keep human review for meaning, taste, and narrative quality.

**Acceptance:** The same role uses the same style tokens across all scenes; every render check points to the frame and element that failed.

- [ ] Define shared type and layout roles in the composition profile.
- [ ] Require approved semantic layouts and adjacent-scene continuity.
- [ ] Add automated frame checks for technical visual defects.
- [ ] Keep human review for meaning and editorial quality.

### Task 5: Make remote work observable

**Files:** `atom_client.py`, `factory_runtime/runner.py`, `factory_runtime/contracts.py`, `docs/newsletter-video-workflow.md`, `tests/test_factory_runtime.py`.

- Record request and response Artifact hashes, remote provider, server version, renderer version, GPU evidence, elapsed time, and retry number for each remote call.
- Record whether a request was skipped, rejected in preflight, completed, or failed. Never mark a remote render as GPU-accelerated without server evidence.
- Add a Run remote-usage record with provider-reported operations, generated assets, preview and master renders, elapsed time, GPU evidence, and transferred bytes when available. Keep this technical evidence with the Run, outside the producer board.
- Preserve OTLP spans and add producer-facing links from each board stage to its evidence and trace span.

**Acceptance:** An editor can see what ran and what it produced. An engineer or agent can follow the same execution through trace spans and hashes.

- [ ] Record remote provider, versions, timing, retries, GPU evidence, and Artifact hashes.
- [ ] Distinguish skipped, rejected, completed, and failed work.
- [ ] Add a technical remote-usage record. Keep unreported values unknown and place it in Run evidence.
- [ ] Link production board rows to evidence and OTLP spans.

### Task 6: Validate the production standard

**Files:** `tests/test_newsletter_factory_stages.py`, `tests/test_factory_runtime.py`, `scripts/validate_factory_definitions.py`, `docs/newsletter-video-workflow.md`.

- Test a short newsletter, a data-heavy newsletter, a newsletter with weak source evidence, a rejected treatment, a scene revision, and a failed remote render.
- Run one representative production end to end on the connected Atom Server. Save all intermediate Artifacts and the final master under `/tmp` outside the repository.
- Review the treatment, storyboard, labeled scene previews, first cut, QC report, and delivery folder. Capture findings and rerun only affected scenes.
- Compare against the current production baseline using scene rework count, blocked remote requests, total render time, defects found before master render, and producer review time.

**Acceptance:** The definition validator and focused tests pass. The representative production has complete stage evidence, no unapproved expensive operation, no critical QC defects, and a producer-readable delivery folder.

- [ ] Add tests for normal, data-heavy, unsupported-claim, rejected-treatment, revision, and remote-failure cases.
- [ ] Run one representative production outside the repository.
- [ ] Review all handoff artifacts and rerun only affected scenes.
- [ ] Compare rework, skipped remote operations, render time, defect detection, and producer review time against a saved baseline.

## Rollout order

1. Ship readable Stage labels, Run index, and glossary.
2. Add treatment and storyboard approval gates.
3. Move deterministic preflight checks ahead of remote image generation and rendering.
4. Apply shared style tokens and scene-level visual checks.
5. Add engineering-only remote execution evidence.
6. Run and review one representative newsletter production before changing the default Line version.

Do not claim that the Line is industry standard or 100× better until producers have used it on multiple newsletters and the measured review and rework metrics improve against the saved baseline.
