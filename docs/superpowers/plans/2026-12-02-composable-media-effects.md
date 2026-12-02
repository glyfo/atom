# Composable media effects implementation plan

> **For agentic workers:** Implement this plan inline in small reviewed changes. Use checkbox (`- [ ]`) syntax to track progress.

**Goal:** Add CPU-rendered motion components and named combinations to Atom's newsletter video workflow.

**Architecture:** Keep `scene-render` as the sole renderer. Store validated effect components in `scene.json`, render them at explicit timestamps in the existing Chromium canvas, and expose one local `scene-effects` Skill to compose components or apply a named recipe to an existing project.

**Tech Stack:** Python standard library, the existing scene JSON format, Chromium Canvas, Playwright, and FFmpeg.

## Global Constraints

- Preserve the existing `atom.media-scene/v1` project format and old project behavior.
- Render locally on CPU with no new model, runtime, or package dependency.
- Reject unknown effect names, invalid values, and unsafe project paths before writing files.
- Let each scene combine more than one effect component.
- Preserve original source assets and write scene project changes atomically.
- Do not claim that layered image motion creates natural generated video.

---

### Task 1: Define reusable effect components and combinations

**Files:**
- Create: `media_effects.py`

**Interfaces:**
- `normalize_effects(value: object) -> list[dict[str, Any]]` validates component configuration.
- `apply_recipe(project: dict[str, Any], recipe: str) -> dict[str, Any]` applies composable components to a scene project.
- Component IDs: `kinetic-type`, `image-parallax`, `stat-callout`, `brand-motion-kit`, `editorial-pacing`.
- Local component commands apply one component to a project while preserving previously applied components.
- Composite recipes: `newsletter-editorial`, `data-story`.
- `atom test cpu` runs one local CPU render and does not connect to the server.

- [x] Validate component options, ranges, IDs, and recipe names.
- [x] Define composition rules so a project-level brand theme and per-scene motion, callout, and pacing components can coexist.
- [x] Make the editorial recipe select effects from scene content without changing source text.

### Task 2: Render components from scene data

**Files:**
- Modify: `media_scene.py`
- Modify: `media_render.py`
- Modify: `docs/media-scenes.md`

**Interfaces:**
- `scene.json` may include a `theme` object and per-scene `effects` array.
- Existing projects with no `theme` or `effects` retain their current appearance.

- [x] Pass normalized effects and theme values into the browser project.
- [x] Render text reveals, highlights, and underlines with deterministic frame-time animation.
- [x] Render metric callouts with value, label, and source text.
- [x] Render image parallax only when the project supplies separate background and foreground layers; reject incomplete layer configuration.
- [x] Apply brand colors and accent rules consistently across scenes.
- [x] Document component schemas, supported combinations, CPU limits, and an example project.

### Task 3: Expose a composable local Skill

**Files:**
- Modify: `atom_client.py`
- Modify: `media_effects.py`
- Modify: `README.md`
- Modify: `docs/newsletter-video-workflow.md`

**Interface:**
- `atom skill scene-effects --input-dir PROJECT --recipe newsletter-editorial`
- `atom skill scene-effects --input-dir PROJECT --effects effects.json`

- [x] Register each base component and `scene-effects` as local CPU Skills and report readiness in `atom skill list`.
- [x] Add a standalone CPU media check that renders a 30-second sample without a server connection.
- [x] Require exactly one of `--recipe` or `--effects`.
- [x] Resolve all project files under the selected project directory and write `scene.json`, `index.html`, and `manifest.json` to staged files.
- [x] Record recipe or effect configuration hash in the manifest.
- [x] Document how users combine base components before `scene-render`.

### Task 4: Inspect the implementation and report limits

**Files:**
- Review: `media_effects.py`
- Review: `media_scene.py`
- Review: `media_render.py`
- Review: `atom_client.py`
- Review: `README.md`
- Review: `docs/media-scenes.md`

- [x] Preserve the default rendering path for old scene projects.
- [ ] Review the command help and documentation for all new Skill names and options.
- Automated tests were not added or run because the request did not ask for tests.
