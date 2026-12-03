# CPU media Skills expansion plan

> **For agentic workers:** Implement this plan inline in small reviewed changes. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add ten composable CPU-only media Skills that improve typography, data display, image treatment, and scene motion in LinkedIn videos.

**Architecture:** Keep Atom's scene JSON and Chromium Canvas renderer as the execution path. Add validated, scene-scoped effects to `media_effects.py`, render them at deterministic frame times in `media_scene.py`, and expose one local CLI Skill per effect in `atom_client.py`. Add one `premium-newsletter` recipe that applies safe defaults without inventing source facts.

**Tech Stack:** Python standard library, Chromium Canvas, Playwright, and FFmpeg already used by Atom.

## Global Constraints

- All ten Skills render locally on CPU and require no inference model or Atom server.
- Preserve the `atom.media-scene/v1` project format and existing projects without effects.
- Reject malformed values and scene IDs before writing project files.
- Use source-backed text for quotes, labels, and displayed metrics.
- Keep effects deterministic for a given scene, configuration, and frame time.
- Do not add Python packages, a GPU dependency, or a remote service.

---

## Files

- Modify `media_effects.py` to validate ten new effect types and add the premium recipe.
- Modify `media_scene.py` to draw the effects on the existing Canvas at the scene's local time.
- Modify `atom_client.py` to expose each effect as a local CPU Skill and include all ten in `atom test cpu`.
- Modify `README.md` and `docs/media-scenes.md` to describe the Skills, inputs, recipe, and CPU limits.
- Modify `tests/test_atom.py` only if needed for CLI inventory behavior; use focused media tests in a new `tests/test_media_skills.py`.

## Ten new Skills

1. `lower-third`: show an attributed name or source in the bottom safe area.
2. `quote-card`: show a verbatim source quote as a designed card.
3. `kinetic-captions`: display timed subtitle cues with the active cue highlighted.
4. `number-counter`: animate a numeric metric to its validated final value.
5. `bar-chart`: animate labeled values as horizontal bars.
6. `line-chart`: animate a small time series with points and labels.
7. `flow-diagram`: reveal two to five connected steps.
8. `section-label`: add a short editorial eyebrow above the scene title.
9. `image-treatment`: apply a named color treatment to a supplied scene image.
10. `scene-transition`: apply a short fade or wipe as a scene enters.

Each Skill is a scene effect and can be combined through `scene-effects --effects effects.json`. Effects that occupy the visual card area (`quote-card`, `bar-chart`, `line-chart`, and `flow-diagram`) replace the base image area for that scene. Bottom overlays use separate safe-area slots.

## Implementation

### Task 1: Validate effect schemas and add the recipe

**Files:** `media_effects.py`, `tests/test_media_skills.py`

- [x] Add named validators for all ten effects, including cue order, chart bounds, exact quote matching, and numeric ranges.
- [x] Add `premium-newsletter` as a recipe that applies brand colors, kinetic titles, balanced pacing, section labels, and scene transitions.
- [x] Test valid and invalid effect data, source quote enforcement, and recipe output.

### Task 2: Render effects on the CPU

**Files:** `media_scene.py`, `tests/test_media_skills.py`

- [x] Draw lower thirds, quote cards, timed captions, animated counters, charts, diagrams, section labels, image treatments, and scene transitions on the Canvas.
- [x] Keep each effect within the 1080 × 1920 safe areas and reset Canvas transforms, filters, alpha, and clipping after drawing.
- [x] Test generated HTML for the scene data and render a CPU sample with every effect enabled.

### Task 3: Expose CLI Skills and extend the CPU check

**Files:** `atom_client.py`, `tests/test_media_skills.py`

- [x] Register ten local commands and show them in `atom skill list` without requiring a server connection.
- [x] Make `atom test cpu` apply all fifteen base and new effects in one representative scene.
- [x] Verify the CLI rejects an unknown scene, malformed cue, unsupported image treatment, and missing chart values.

### Task 4: Document and validate

**Files:** `README.md`, `docs/media-scenes.md`

- [x] Add the ten Skills and `premium-newsletter` recipe to the capability table and reference guide.
- [x] Run focused media tests, the full CPU Skill integration, and inspect the rendered MP4 frames for legible text, safe spacing, and visible motion.
- [x] Confirm the final MP4 codec, dimensions, frame rate, duration, and frame count with FFprobe.
