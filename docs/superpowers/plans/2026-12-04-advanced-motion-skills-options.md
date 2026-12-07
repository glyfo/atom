# Advanced motion skills implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve Atom's Remotion output through a reusable, deterministic motion system that can compose polished newsletter videos from validated scene and timeline inputs.

**Architecture:** Keep Remotion as the only final renderer and add a typed, frame-driven motion timeline shared by all ten Atom motion skills. Plan A builds on the current 2D renderer and adds CPU-efficient 2.5D effects; Plan B adds an optional WebGL/Three.js renderer for scenes where depth or shader work produces a measurable visual gain. Both plans keep skill registration and execution inside Atom and leave Media Factory unchanged.

**Tech Stack:** TypeScript, React 18, Remotion 4.0.548, SVG/CSS/Canvas; optional Plan B dependencies are `@remotion/three` 4.0.548, Three.js and React Three Fiber 8. Python Atom skill handlers and the existing in-process registry expose validated skill inputs.

**Implementation decision:** Plan A selected. WebGL/3D remains pending. The user authorized changes to the `newsletter-to-video` Line and its Stage definitions so the Atom Skills can be composed and their Artifacts traced.

## Global constraints

- All skills belong exclusively to Atom.
- Preserve the existing extension architecture, contracts, registry, runtime, and CLI.
- Keep the implementation in Atom and Remotion. Modify only the `newsletter-to-video` Line and Stages needed to orchestrate the new Atom Skills; do not add WebGL/3D in this version.
- Use Remotion as the deterministic rendering engine.
- Prefer CPU-efficient implementations. GPU-dependent operations stay optional.
- Implement reusable motion components and composable scene artifacts.
- Support persistent objects across scene boundaries.
- Use coordinated timelines rather than isolated component animations.
- Expose visual capabilities through structured, validated inputs.
- Avoid generating React code for each video.
- Render the final composition once whenever practical.
- Do not add paid services.
- Prioritize demonstrated visual quality over the number of effects.
- Preserve current uncommitted work. This plan only targets Atom skill and Remotion files.

---

## Current implementation and gap

The current renderer defines six layouts in `remotion/src/types.ts`. `remotion/src/motion.ts` supplies a single entrance curve and `cut`, `push`, and `wipe` transitions. `remotion/src/AtomPremiumV2.tsx` gives each scene its own sequence and local frame, so elements do not share a cross-scene timeline. The result is deterministic, but the renderer has no common choreography model, persistent visual elements, typography tracks, or data-driven transition graph.

The Atom skill registry lives in `atom_skill_registry.py`; media skill definitions live under `skills/media/`. The current Python renderer bridge is `media_remotion.py`. Additions should follow these boundaries and must not extend `factories/media/`, `factory_runtime/`, or `factory_bindings/`.

## Research findings

- Remotion's `interpolate()` and frame APIs support deterministic, frame-based animation. Keep animation state derived from the frame instead of elapsed wall time. See [Remotion interpolate](https://www.remotion.dev/docs/interpolate) and [Sequence](https://www.remotion.dev/docs/terminology/sequence).
- The current project pins Remotion 4.0.548. The matching [`@remotion/three` 4.0.548 package](https://www.npmjs.com/package/%40remotion/three?activeTab=versions) is available. Remotion's [Three.js guide](https://www.remotion.dev/docs/three) uses `<ThreeCanvas>` and requires the `angle` GL option for WebGL rendering.
- The project uses React 18. If Plan B is selected, pin React Three Fiber 8. R3F 9 targets React 19. Keep every Remotion package on the same version as required by the [Remotion upgrade guide](https://www.remotion.dev/docs/upgrading).
- Remotion supports multiple Chromium GL backends. `angle` can provide WebGL for a compatible machine; SwiftShader is a software path and can be slow. See [Remotion GL options](https://www.remotion.dev/docs/gl-options).
- The [Remotion showcase](https://www.remotion.dev/showcase) is useful as a visual review set. It does not provide an Atom-ready implementation or benchmark.
- The listed cinematic and motion-graphics skill repositories can inform broad patterns, but implementation must remain native to Atom. The [cinematic skill repository](https://github.com/Vibha-Ramprakash/remotion-cinematic-skill) declares MIT for its own content. The [agent skill repository](https://github.com/Boriwatopal/agent-skill-remotion-motion-graphics) distinguishes its own license from copied reference material. Do not copy their files or prompts. Verify terms for each source before redistributing any derived text. Treat `remotion-dev/skills` as reference-only unless its license and terms are confirmed.
- Remotion's [pricing and license page](https://www.remotion.dev/pricing) describes commercial licensing for automated video generation. No paid service is part of either technical plan, but GLYFO LABS LLC should confirm the applicable Remotion license before shipping an automated commercial product.
- Motion Canvas is not introduced as a runtime dependency. Its ideas may be studied, but Remotion remains the sole renderer as required.

## Plan A: CPU-first frame-driven motion system

### Intended result

Build one shared timeline and motion vocabulary for all ten Atom skills. Use CSS transforms, SVG, Canvas, procedural 2D effects, and restrained 2.5D layers. This directly addresses the current output's disconnected scene animations while keeping the existing render path and CPU operation as the default.

### Work sequence

#### Task A1: Capture a reproducible quality and performance baseline

**Files:**
- Create: `docs/superpowers/plans/2026-12-04-advanced-motion-baseline.md` or store the baseline within the selected run's trace folder outside the repository.
- Read only: `media_remotion.py`, `remotion/src/Root.tsx`, `remotion/src/AtomPremiumV2.tsx`, existing newsletter run inputs and the existing contact-sheet tooling.

- [ ] Select one existing newsletter input and preserve it as a fixed benchmark fixture outside the repository.
- [ ] Render the unchanged composition at its current dimensions and frame rate.
- [ ] Record exact command, dependency versions, renderer backend, output dimensions, render duration, peak memory when available, file size, and frame samples.
- [ ] Review and record current issues: continuity, title fit, hierarchy, motion repetition, contrast, and audio-sync alignment. Do not invent numerical pass limits before measuring this baseline.

#### Task A2: Define the shared motion timeline contract

**Files:**
- Create: `remotion/src/motion/types.ts`
- Create: `remotion/src/motion/validate.ts`
- Create: `remotion/src/motion/timeline.ts`
- Modify: `remotion/src/types.ts`
- Modify: `media_remotion.py`
- Create: `schemas/motion-timeline.schema.json`
- Test: `remotion/src/motion/timeline.test.ts`
- Test: `tests/test_media_remotion.py`

- [ ] Define a versioned timeline input with composition dimensions, frame rate, duration, scene spans, persistent element IDs, element tracks, keyframes, easing IDs, transition spans, and optional audio cue references.
- [ ] Use frame numbers as the authoritative clock. Reject non-finite values, negative durations, duplicate IDs, unknown easing names, tracks outside composition duration, and unsupported effect parameters.
- [ ] Add a deterministic evaluator that maps `(timeline, frame)` to a resolved scene and element state. Seed all procedural randomness from an explicit timeline seed.
- [ ] Validate the JSON schema in Python before passing props to Remotion. Keep the TypeScript validator aligned with the JSON schema.
- [ ] Test boundary frames, scene overlap rules, persistent IDs, deterministic repeated evaluation, and invalid input rejection.

#### Task A3: Add shared choreography, transition, and camera primitives

**Files:**
- Create: `remotion/src/motion/easing.ts`
- Create: `remotion/src/motion/track.ts`
- Create: `remotion/src/motion/camera2d.ts`
- Create: `remotion/src/motion/transitions.ts`
- Modify: `remotion/src/motion.ts`
- Test: `remotion/src/motion/track.test.ts`
- Test: `remotion/src/motion/transitions.test.ts`

- [ ] Implement named easing curves and keyframe tracks for position, scale, rotation, opacity, color, blur, and clip-path progress.
- [ ] Implement spatial continuity using shared element IDs and matched start/end transforms. Preserve selected visual anchors, such as an image subject, section marker, or headline baseline, across a scene change.
- [ ] Implement procedural SVG masks and path reveal. Keep a hard cut option and use masking or morphing only when the source and target shapes support it.
- [ ] Implement a frame-driven virtual 2D camera with pan, zoom, parallax layers, and optional perspective transforms. Do not label a flat transform as 3D depth of field.
- [ ] Add tests for same-frame determinism, endpoints, continuity of shared elements, and transition bounds.

#### Task A4: Build reusable typography and scene-composition components

**Files:**
- Create: `remotion/src/motion/typography.tsx`
- Create: `remotion/src/motion/scene.tsx`
- Create: `remotion/src/motion/composition.tsx`
- Modify: `remotion/src/AtomPremiumV2.tsx`
- Modify: `remotion/src/layouts.tsx`
- Test: `remotion/src/motion/typography.test.tsx`
- Test: `remotion/src/Root.test.tsx`

- [ ] Add word, line, and glyph-group timing with configurable stagger, tracking, clipping, and SVG text path support. Preserve readable text and reduced-motion/static render behavior.
- [ ] Replace per-layout isolated entrances with one timeline-driven scene graph while keeping existing layouts as compatible input presets.
- [ ] Support persistent background fields, section markers, image subjects, and other elements that can span multiple scenes.
- [ ] Add responsive safe-area and text-measurement checks for vertical, square, and landscape composition sizes. Keep the current 1080×1920 composition covered.
- [ ] Add data-driven SVG chart and diagram components with stable labels, shared type scale, and frame-based path progression.
- [ ] Test text bounds, scene continuity, all existing layout presets, and multiple output aspect ratios.

#### Task A5: Add CPU-efficient procedural effects and synchronization

**Files:**
- Create: `remotion/src/motion/effects.tsx`
- Create: `remotion/src/motion/synchronization.ts`
- Modify: `remotion/src/Root.tsx`
- Test: `remotion/src/motion/effects.test.tsx`
- Test: `remotion/src/motion/synchronization.test.ts`

- [ ] Implement a small set of measured CPU effects: grain, vignetting, light sweep, particle fields, and image-layer parallax. Make each effect deterministic, bounded by an explicit quality setting, and disabled by default unless requested by the timeline.
- [ ] Implement narration cue markers and beat/cue-driven timeline anchors. Audio analysis may prepare cue metadata before rendering; frame animation itself must remain deterministic.
- [ ] Render a demo with text, an image, one animated data graphic, a persistent marker, and a scene transition. Capture a contact sheet and verify text readability and composition.
- [ ] Measure effect render costs against A1. Remove effects that add visible cost without a clear improvement.

#### Task A6: Register the ten Atom skills on the shared engine

**Files:**
- Create or modify: `skills/media/motion.typography/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.transition/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.camera/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.composition/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.graphics/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.effects/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.choreography/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.scene/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.synchronization/skill.yaml` and `SKILL.md`
- Create or modify: `skills/media/motion.evaluate/skill.yaml` and `SKILL.md`
- Modify: `atom_client.py`
- Modify: `atom_skill_registry.py` only if the existing request contract cannot support a shared timeline payload.
- Test: `tests/test_media_skills.py`
- Test: `tests/test_media_remotion.py`

- [ ] Give each skill its own validated input/output schema and a narrow responsibility, but have each produce or update the same versioned timeline artifact.
- [ ] Register all ten IDs through the established Atom registry. The `newsletter-to-video` motion Stages invoke the nine design Skills and the post-render evaluation Skill.
- [ ] Implement `motion.evaluate` to emit a human-readable review, contact sheet, frame samples, validation evidence, renderer settings, elapsed time, and a machine-readable report.
- [ ] Test all ten registrations, schema rejection, composition of skills in one timeline, and CLI invocation through existing Atom command conventions.

#### Task A7: Compare, revise, document, and accept

**Files:**
- Create: `skills/media/motion.*` rendered demo assets in an external run output folder, not in the source tree.
- Modify: `docs/newsletter-video-workflow.md` only if it documents Atom motion skills; do not modify Factory files.
- Create: `docs/advanced-motion-skills.md`
- Test: `remotion/src/Root.test.tsx`, focused TypeScript tests, `tests/test_media_skills.py`, `tests/test_media_remotion.py`.

- [ ] Render the same fixed newsletter input with baseline and Plan A using identical output dimensions, frame rate, and machine.
- [ ] Compare contact sheets, title bounds, line breaks, continuity anchors, transition frames, audio cue alignment, render time, memory, and output size.
- [ ] Make at least one visual revision based on inspected frames. Do not stop at successful compilation or schema tests.
- [ ] Document usage, timeline examples, limits, tested renderer backend, performance numbers, and the effects that remain unvalidated.
- [ ] Accept only if all ten skills are registered and testable, rendering is repeatable, text does not clip, cross-scene continuity is visible in the demo, and the chosen effects stay within the measured CPU budget agreed after A1.

### Plan A trade-offs

- **Strengths:** uses the current renderer and version pins, works without a GPU, targets the current structural gap, and keeps dependency and CI changes small.
- **Limits:** sophisticated volumetric lighting, true 3D object tracking, and shader-heavy transitions are not part of the default path.
- **Risk:** overuse of typography and procedural effects can still make a video busy. The evaluation skill and visual review must reject effects that do not support the story.

## Plan B: Hybrid Remotion with optional WebGL/3D scenes

### Intended result

Build the same timeline contract as Plan A, then add a renderer adapter for selected 2.5D/3D scenes, camera paths, shader transitions, particles, and image planes. Continue to render the complete video through Remotion. Keep 2D as the fallback for every scene and make WebGL opt-in per scene.

### Work sequence

#### Task B1: Complete Plan A Tasks A1–A4

The baseline, timeline contract, choreography, transitions, typography, camera, scene graph, and composition components are shared foundations. Do not start WebGL until these deterministic contracts and 2D fallback render correctly.

#### Task B2: Verify and pin the WebGL dependency set

**Files:**
- Modify: `remotion/package.json`
- Modify: `remotion/package-lock.json`
- Create: `remotion/src/motion/webgl-capabilities.ts`
- Test: `remotion/src/motion/webgl-capabilities.test.ts`

- [ ] Pin `@remotion/three` to 4.0.548 and confirm all Remotion packages still use 4.0.548.
- [ ] Select a React Three Fiber 8 release compatible with React 18 and the selected `@remotion/three` version. Pin it and its exact peer dependencies. Do not install R3F 9 with the current React 18 app.
- [ ] Add a capability probe that reports whether Chromium can use `angle`, whether a configured software fallback is available, and which backend the render will use.
- [ ] Add an explicit feature policy: scenes requiring WebGL fall back to their 2D equivalent if the backend is unavailable. Never silently render a blank scene.
- [ ] Confirm license and commercial use terms for every added dependency before release.

#### Task B3: Add deterministic 2.5D and 3D scene primitives

**Files:**
- Create: `remotion/src/motion/webgl/ThreeScene.tsx`
- Create: `remotion/src/motion/webgl/camera3d.ts`
- Create: `remotion/src/motion/webgl/shaders.ts`
- Create: `remotion/src/motion/webgl/particles.tsx`
- Modify: `remotion/src/motion/types.ts`
- Test: `remotion/src/motion/webgl/ThreeScene.test.tsx`

- [ ] Drive every animation from Remotion's current frame. Do not use frame deltas or wall-clock animation hooks for rendered motion.
- [ ] Implement a small demonstration: layered image planes with a camera move, controlled focus cues, a deterministic particle field, and one shader transition with a 2D equivalent.
- [ ] Seed particle placement and procedural texture inputs from the shared timeline seed.
- [ ] Cap resolution, sample count, particle count, and effect duration through validated quality settings.
- [ ] Test identical frame output under repeated render, WebGL failure fallback, and boundary behavior.

#### Task B4: Route selected scenes and GL settings through Remotion

**Files:**
- Modify: `media_remotion.py`
- Modify: `remotion/src/Root.tsx`
- Modify: `remotion/src/AtomPremiumV2.tsx`
- Test: `tests/test_media_remotion.py`
- Test: `remotion/src/Root.test.tsx`

- [ ] Add a validated renderer choice (`2d` or `webgl`) per scene and a composition-level GL backend setting.
- [ ] Pass the configured GL backend to Remotion only when a scene requests WebGL. Keep a CPU-compatible default.
- [ ] Ensure `motion.evaluate` records requested backend, actual backend, fallback reason, render elapsed time, and frame failure count.
- [ ] Render the same test composition under `angle` and the supported software fallback. Record the actual performance and image differences.

#### Task B5: Finish skill registrations, benchmark, and visual review

**Files:**
- Create or modify: all ten `skills/media/motion.*/skill.yaml` and `SKILL.md` files listed in Task A6.
- Modify: `atom_client.py`
- Create: `docs/advanced-motion-skills.md`
- Test: `tests/test_media_skills.py`, `tests/test_media_remotion.py`, `remotion/src/Root.test.tsx`.

- [ ] Use the shared timeline engine for all ten skills. Only `motion.scene`, `motion.camera`, `motion.effects`, and `motion.transition` may request WebGL-specific nodes; all must retain CPU-safe alternatives.
- [ ] Render baseline, Plan A-equivalent, and hybrid outputs from the same fixture with identical settings.
- [ ] Compare visual quality, fallback correctness, CPU and GL render time, peak memory, output size, and deterministic repeatability.
- [ ] Accept WebGL only for operations that show a clear visual improvement at an acceptable measured cost. Mark every untested GL platform as unsupported until rendered successfully.
- [ ] Document exact dependency versions, hardware/backend combinations tested, CPU fallback, performance limits, and visual evidence.

### Plan B trade-offs

- **Strengths:** enables camera depth, layered parallax, 3D scenes, and shader transitions that are difficult to express with CSS/SVG alone.
- **Limits:** increases dependencies, browser configuration, hardware variability, and render time. Software WebGL may be too slow for CPU-only production.
- **Risk:** a successful WebGL context does not prove high-quality output. Plan B still requires the same timeline, editorial design, and frame-by-frame review as Plan A.

## Shared acceptance criteria

- All ten proposed skills are registered in Atom, each with an input/output schema, executable behavior, usage example, focused tests, rendered demonstration, performance evidence, and documented limitations.
- The skills compose into one validated timeline rather than ten disconnected renderers.
- Repeated rendering of the same input with the same dependency versions, seed, renderer backend, and settings produces matching selected-frame hashes. If browser encoding prevents a byte-identical MP4, compare decoded frames and record the difference.
- At least one visual element persists across multiple scenes with continuous, intentional motion.
- Typography has explicit hierarchy and safe margins, and `motion.evaluate` detects text clipping and unexpected frame bounds.
- Data graphics preserve their labels and source values. Motion does not imply unsupported data claims.
- The demo contains a full narrative arc with an opening, progression, and conclusion. Transitions support that arc instead of repeating one preset.
- The benchmark records dependency versions, renderer backend, dimensions, frame rate, total and per-scene times, memory when available, output size, and review evidence.
- No generated React source code is required for a new newsletter video.
- No Media Factory definition, runtime module, or binding changes as part of this work.
- Report all unvalidated effects, backends, and platforms plainly.

## Recommendation and decision

Choose **Plan A** first. The present weakness is the lack of a shared motion and scene-continuity model, not the lack of a WebGL library. Plan A addresses that gap directly, delivers a meaningful CPU-first improvement, and leaves a timeline renderer interface that Plan B can extend later.

Choose **Plan B** now only if the next target video depends on depth, 3D camera motion, or shader effects that a rendered Plan A prototype cannot achieve. In that case, do not skip Tasks A1–A4; WebGL should add visual capability to the shared timeline instead of becoming another independent renderer.

This work contains distinct but dependent areas: timeline contract, motion components, Atom skill interfaces, and quality evaluation. Keep these as tasks in one plan because they must share the same scene/timeline contract. If the user selects Plan B, implement WebGL support as a separate, gated follow-on after the Plan A foundations pass review.

## Execution handoff

Plan complete. Choose **Plan A** for a CPU-first implementation, or **Plan B** for the hybrid implementation with optional WebGL/3D scenes. After that choice, execute the selected tasks with review checkpoints and render comparisons. Do not publish or change package versions until the rendered demos, tests, and license check pass.
