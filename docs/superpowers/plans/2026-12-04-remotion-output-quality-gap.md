# Remotion output quality gap implementation plan

> **For agentic workers:** Implement the steps in order. Keep all generated media outside the repository.

**Goal:** Make the newsletter-to-video line choose layouts from scene meaning, render readable premium compositions, and expose one final MP4 while retaining stage provenance.

**Architecture:** Keep Remotion as the deterministic renderer. Validate scene semantics before rendering, resolve readable panel colors when a Brand Profile omits them, and let the composition profile select a metric card, process flow, image story, or evidence card from the scene type. Store the silent master as an internal Factory artifact, then remove its workspace copy after audio mixing.

**Tech Stack:** Python Skills and Factory runtime, TypeScript/React Remotion components, JSON profile catalogs, FFmpeg media validation.

## Global constraints

- Generated video, images, and traces stay under `/tmp`, outside the Atom repository.
- Never label a `standard` Quality Profile as premium.
- Preserve source facts and approved image records; do not invent chart values.
- Keep the render artifact and hashes for traceability, but show only the final video in the delivery folder.

## Task 1: Select layouts by scene meaning

**Files:** `media_effects.py`, `media_scene.py`, `media_quality.py`, `tests/test_media_skills.py`

- Replace position-based layout cycling with layout selection from `visual_mode` and `metric`.
- Add a `metric-highlight` layout for source-backed data graphics.
- Reject `process-flow` scenes without two to five nonempty steps. Remove the generic Source / Story / Video fallback.
- Add regression cases for data-graphic layout selection and missing diagram steps.

## Task 2: Resolve a readable visual system

**Files:** `media_profiles.py`, `media_style.py`, `tests/test_media_profiles.py`

- Derive a distinct panel color and a readable muted text color when the Brand Profile omits those roles.
- Preserve explicit brand colors and validate contrast for every generated role.
- Add tests for derived and explicit roles.

## Task 3: Improve Remotion composition components

**Files:** `remotion/src/layouts.tsx`, `remotion/src/types.ts`, `media_remotion.py`, `tests/test_media_remotion.py`

- Wrap supporting copy within the safe text column and use the profile body size.
- Build an explicit metric card with a prominent value, short label, and source context.
- Improve process-flow cards so all steps remain legible and distinct from the background.
- Give image-free closing scenes a composed metric or editorial layout instead of an empty image region.
- Test prop mapping for metrics and add render checks for the new layout.

## Task 4: Keep intermediate video out of delivery

**Files:** `factory_runtime/runner.py`, `tests/test_factory_runtime.py`

- Write the silent render under a run-internal intermediate directory.
- Keep the registered `rendered-video` artifact and its digest for provenance.
- Delete the workspace intermediate after `audio.mix` succeeds, leaving one MP4 under `workspace/delivery/`.
- Test success cleanup and preserve the intermediate when mixing fails.

## Task 5: Render and review a run-scoped sample

- Copy the prior approved project to a new unique directory under `/tmp`.
- Correct the project-scoped storyboard/layout assignments and render one final MP4 with audio.
- Record stage commands, timestamps, durations, artifacts, hashes, and validation outcomes.
- Inspect the contact sheet and label the result as standard or premium according to the selected Quality Profile and its actual checks.

## Verification

- Run focused media, profile, Remotion, and Factory runtime tests.
- Render the 35-second sample to a unique `/tmp` run directory and verify the MP4 with `ffprobe` and `video-validate`.
- Confirm `workspace/delivery/` contains one MP4 after successful audio mixing; trace artifacts may retain the silent render under the artifact store.
