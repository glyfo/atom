# HyperFrames renderer migration implementation plan

> **For agentic workers:** Execute the tasks in order. Keep the Factory line and artifact contracts stable.

**Goal:** Replace Remotion with pinned HyperFrames rendering in Atom CLI while preserving `newsletter-to-video` stages and artifacts.

**Architecture:** Keep Atom's Python scene project and Factory contracts. Generate a portable native HyperFrames HTML project at the existing `scene-render` boundary, render it with the pinned HyperFrames CLI, and continue using FFmpeg for final audio assembly and media validation. Add remote Server rendering only through the existing `/skills/run` interface after local rendering and the compatibility contract are established.

**Tech Stack:** Python 3, Node.js >=22.19, HyperFrames 0.10.15, GSAP, Chromium, FFmpeg, existing Atom skill and Factory interfaces.

**Progress (2026-12-04):** Phase 0 upstream/interface inspection and Phase 1 local CLI rendering are implemented and validated. The existing Factory line, `scene-render` binding, and `rendered-video` artifact were retained. Phase 2 remains pending; the Windows Server package still reports HyperFrames rendering as client-only, and no Windows remote render or GPU path has been validated.

## Global Constraints

- Preserve `newsletter-to-video` line stages, stage order, and `rendered-video` artifact.
- Keep composition authoring and rendering deterministic and offline after dependencies and assets are resolved.
- Do not invoke cloud rendering, paid APIs, telemetry, or untrusted skill scripts automatically.
- Keep local CPU execution as the default. Treat browser GPU and hardware encoding as independent opt-ins.
- Do not claim remote Server rendering or GPU acceleration until the Windows Server runtime can execute and validate it.

---

## File map

- `media_hyperframes.py`: translate Atom scene bundles into a portable HyperFrames project, validate it, render video, and capture review stills.
- `media_render.py`: route premium projects through HyperFrames and preserve the existing legacy renderer only where compatibility requires it.
- `media_review.py`: use HyperFrames to capture premium pre-render review frames and FFmpeg to inspect final MP4 review frames.
- `atom_client.py`: report HyperFrames requirements and the selected local renderer.
- `media_motion.py`, `schemas/motion-plan.schema.json`: remove Remotion-specific engine labels while keeping the motion plan artifact stable.
- `hyperframes/package.json`, `hyperframes/package-lock.json`: pin the CLI and local browser animation dependency.
- `atom.py`: expose Server rendering capability truthfully and add remote execution only after the Server runtime is installed.
- `tests/test_media_hyperframes.py`, existing render, review, Factory, and runtime tests: validate adapter and artifact compatibility.
- `docs/newsletter-video-workflow.md`, `docs/hyperframes.md`: document the local renderer, remote status, security boundaries, and supported features.
- `remotion/`, `media_remotion.py`, `tests/test_media_remotion.py`: remove after their rendering and preview responsibilities are covered by HyperFrames.

## Phase 0 — Baseline and upstream contract

1. Record the existing `scene-render` inputs and output artifact. Keep the Factory files unchanged unless the current schema rejects HyperFrames metadata.
2. Inspect the pinned HyperFrames CLI, HTML contract, official skill set, registry discovery commands, GPU flags, package license, and runtime requirements.
3. Record which current premium visuals can map to native HTML, CSS, SVG, and GSAP. Mark unsupported effects instead of silently dropping them.
4. Capture the current local render and preview behavior before deleting Remotion code.

**Exit condition:** The pinned CLI and project format are verified from upstream source and local command help.

## Phase 1 — Local CLI renderer

1. Add a pinned HyperFrames workspace and confirm `doctor`, `lint`, and local CPU render commands work.
2. Translate `scene.json`, approved images, fonts, theme, timing, and motion tracks to a self-contained `index.html` with root-relative assets and a paused GSAP timeline.
3. Render through HyperFrames and reuse FFprobe checks for MP4 codec, dimensions, FPS, frame count, and duration.
4. Capture pre-render review stills through the HyperFrames render path. Keep final-video review on FFmpeg frame extraction.
5. Keep `video.render` bound to `scene-render` and keep `rendered-video` as the output artifact.
6. Replace Remotion-only readiness/status fields and engine labels. Remove Remotion source, dependency locks, tests, and imports only after parity tests pass.
7. Render a real premium project and compare scene frames, transition frames, output metadata, and audio assembly against the existing baseline.

**Exit condition:** `scene-render` produces a validated MP4 with HyperFrames, Factory definitions remain valid, and no runtime or readiness path requires Remotion.

## Phase 2 — Atom Server execution

1. Add HyperFrames and its pinned runtime to the Windows Server package using the existing installer and update flow.
2. Extend the existing `/skills/run` contract with a portable render request and return a validated `rendered-video` artifact.
3. Reuse existing authentication, transfer, workspace isolation, locks, and cleanup. Do not create a second job manager or artifact store.
4. Probe Node, Chromium, FFmpeg encoders, GPU driver, WebGL, and VRAM on the Server. Report browser GPU and encoding support independently.
5. Keep CPU as default. Add explicit provider selection and resource guards before enabling remote GPU rendering.
6. Verify remote CPU rendering first, then test browser GPU and NVENC separately on the Windows node.

**Exit condition:** The same scene bundle renders on Windows through Atom Server and returns the same Factory artifact contract. Hardware paths report measured support.

## Phase 3 — Skills, registry, and validation

1. Add the nine official skills shipped in the pinned upstream repository to Atom's discoverable authoring resources without auto-running them.
2. Add on-demand catalog search/import with source hash, version, license, dependencies, parameters, and approval state.
3. Validate imported components and composition bundles before execution. Restrict network and filesystem access for render jobs.
4. Exercise representative typography, product, chart, shader, 3D, hybrid, and complete-video compositions. Report any feature that the current Server hardware cannot execute.

**Exit condition:** Approved components are discoverable and importable, and representative local and remote artifacts pass technical and visual review.

## Phase 4 — Measured optimization

1. Compare local CPU, remote CPU, browser GPU, and hardware encoding with equivalent compositions.
2. Record render duration, effective FPS, CPU, memory, GPU, VRAM, file size, failures, and output quality.
3. Add routing, caching, or concurrency only when the measurements justify it.

**Exit condition:** Benchmark evidence supports each enabled execution path; unsupported paths remain explicit.

## Validation commands

```bash
python3 -m unittest tests.test_media_hyperframes tests.test_media_render tests.test_media_review
python3 scripts/validate_factory_definitions.py
cd hyperframes && npm ci && npx hyperframes doctor
python3 atom_client.py skill scene-render --input-dir <premium-project> --output /tmp/atom-hyperframes-validation.mp4
ffprobe -v error -show_streams -show_format -of json /tmp/atom-hyperframes-validation.mp4
```

Run the local MP4 render and visual inspection before removing the old renderer. Do not claim Phase 2 or GPU support from a mocked CLI test.
