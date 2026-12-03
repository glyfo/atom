# Newsletter Video Motion Design Implementation Plan

> **Goal:** Make still images, titles, data graphics, and scene changes feel intentionally directed without relying on GPU video generation or distracting template effects.

**Architecture:** Add declarative motion and transition fields to the scene schema. The Chromium renderer applies slow, bounded camera moves to still images and animates text/graphics using the existing CPU canvas pipeline. FFmpeg combines independently timed scenes with a small, named transition set while preserving the requested total duration. Keep hard cuts as the default and use transitions only where the editorial pattern calls for them.

**Tech Stack:** Existing scene JSON, Chromium canvas renderer, FFmpeg/ffprobe, Python standard library, unittest fixtures.

## Global constraints

- Animate images and scene graphics only; this work does not generate video frames with a model.
- Keep all movement on the Mac CPU and deterministic for fixed input, render version, and settings.
- Preserve safe margins for 1080 × 1920 output and avoid motion behind text that makes it harder to read.
- Use a restrained cut, dissolve, push, and wipe set; do not apply a conspicuous transition to every scene.
- Avoid stretching, edge exposure, rapid zoom, and sudden direction changes. Preserve a static preset for charts or dense text.
- Keep each effect overridable in the project and record it in the render manifest.

## Files

- Modify `media_effects.py` for motion and transition schema validation and recipes.
- Modify `media_scene.py` for per-scene motion fields and deterministic canvas transforms.
- Modify `media_render.py` for frame-accurate scene extraction and FFmpeg transition composition.
- Modify `atom_client.py` for the scene motion options and readable CLI output.
- Extend `tests/test_media_skills.py`, `tests/test_media_render.py`, and `tests/test_atom.py`.
- Update `docs/media-scenes.md`, `docs/newsletter-video-workflow.md`, and `README.md`.

## Interface contract

Each scene may specify `motion` as `static`, `slow-push-in`, `slow-pull-out`, `drift-left`, or `drift-right`. Each scene after the opener may specify `transition_in` as `cut`, `dissolve`, `push-left`, `push-right`, or `wipe`. `cut` is the default. Motion duration and transition duration are bounded in schema validation. The recipe may suggest defaults, but the scene project remains authoritative.

## Tasks

### Task 1: Define and validate motion and transition settings

**Files:** `media_effects.py`, `tests/test_media_skills.py`, `docs/media-scenes.md`

- [ ] Add the five motion preset names and five transition names to the versioned scene/effects contract.
- [ ] Require finite durations, limit transitions to 0.2–0.8 seconds, and reject `transition_in` on the first scene.
- [ ] Make `static` the default for chart and dense-text scenes; make `slow-push-in` or `drift` available for image scenes.
- [ ] Update `premium-newsletter` and `newsletter-editorial` recipes to vary choices across a sequence and retain hard cuts for at least half of scene boundaries.
- [ ] Add tests for defaults, invalid names, bounds, first-scene transition rejection, and recipe variety.

### Task 2: Animate still-image scenes safely on CPU

**Files:** `media_scene.py`, `tests/test_media_skills.py`, `docs/media-scenes.md`

- [ ] Implement each motion preset as a deterministic transform based on scene progress and easing; calculate crop bounds from source aspect ratio before drawing.
- [ ] Keep title, caption, metric, and chart panels on a stable layer above moving imagery.
- [ ] Clamp pan/zoom to the image boundaries and fall back to a static crop when the source lacks enough overscan.
- [ ] Keep image treatments and existing parallax components composable with a single scene motion preset; reject conflicting camera presets.
- [ ] Test first, midpoint, and last frame transforms, crop bounds for portrait/landscape/square images, and stable-frame mode for charts.

### Task 3: Implement deliberate transitions in the CPU renderer

**Files:** `media_render.py`, `tests/test_media_render.py`

- [ ] Extend `_timeline_filter` to normalize scene clips to common dimensions and frame rate before applying `cut`, `dissolve`, `push-left`, `push-right`, or `wipe`.
- [ ] Account for transition overlap when calculating offsets so the final MP4 keeps the exact storyboard duration and frame count.
- [ ] Use FFmpeg CPU filters only; cap transition overlap at the validated range and preserve clean hard cuts at the first and final boundaries.
- [ ] Fail with the scene ID and transition mode if FFmpeg cannot construct or encode a transition; retain the prior final MP4 until a replacement validates.
- [ ] Test each transition with short generated fixtures, exact output duration/frame count, boundary frames, and invalid timing marks.

### Task 4: Expose visual direction and inspect results

**Files:** `atom_client.py`, `tests/test_atom.py`, `tests/test_media_render.py`, `docs/newsletter-video-workflow.md`, `README.md`

- [ ] Ensure `scene-effects --recipe premium-newsletter` writes motion and transition fields into the project instead of applying hidden renderer defaults.
- [ ] Include motion and transition settings in `manifest.json` and in the scene preview contact sheet.
- [ ] Add a fixture with still-image, chart, quote, and CTA scenes; render it with CPU and extract screenshots at each scene midpoint and transition boundary.
- [ ] Inspect screenshots at native size and phone-width scale; reject clipped crops, covered titles, weak chart readability, repeated transition patterns, or visibly abrupt cuts.
- [ ] Run local CPU tests only; assert that no image or video inference endpoint is called by motion/render Skills.

