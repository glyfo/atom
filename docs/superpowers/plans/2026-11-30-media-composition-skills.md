# Atom newsletter-to-LinkedIn video implementation plan

> **For agentic workers:** Implement this plan inline in small reviewed changes. Use checkbox (`- [ ]`) syntax to track progress.

**Goal:** Turn a newsletter into a short LinkedIn video through a repeatable workflow for outlining, scene composition, rendering, and packaging.

**Architecture:** `scene-compose` uses Atom's existing text generation to draft a script and storyboard from a newsletter, then maps the reviewed storyboard to reusable LinkedIn scene patterns. It writes an editable project bundle. `scene-render` turns that bundle into MP4 with Chromium and FFmpeg on the Mac. These are the only two new Skills in phase 1. Later phases add motion components, audio assembly, a reusable creative library, and distribution files.

**Tech Stack:** Atom text inference, Python 3.10+, JSON, HTML, CSS, SVG, Playwright-controlled Chromium, FFmpeg, and ffprobe. Scene rendering runs locally on CPU. Script drafting uses the connected Atom text service.

## Global constraints

- Keep the deliverable focused on a short LinkedIn video derived from a newsletter.
- Preserve source facts, links, names, and numbers when drafting the script. Record which newsletter passages support each claim.
- Require a reviewable script and storyboard before rendering. Do not present generated copy as approved editorial content.
- Implement `scene-compose` and `scene-render` first. Add visual components and audio only after the first rendered videos have been reviewed and revised.
- Use one scene schema and renderer for titles, images, video clips, charts, diagrams, and audio tracks.
- Keep scene composition and rendering on the Mac. Use the connected Atom text service only to draft and structure newsletter content.
- Keep the renderer deterministic for a fixed scene bundle, renderer version, font set, and output settings.
- Make every render include a manifest with input paths, SHA-256 hashes, durations, render settings, tool versions, output path, and output hash.
- Do not claim that a technically valid MP4 is visually good. The workflow must produce artifacts that a person or agent can inspect.
- Keep media composition and rendering CPU-based. Keep newsletter script drafting as an explicit call to the connected Atom text service. Preserve existing `image-to-motion`, `audio-inspect`, and `video-validate` behavior.

## Implementation phases

| Phase | Focus | New Skills or components | Deliverable |
| --- | --- | --- | --- |
| 1 | Composition engine | `scene-compose`, `scene-render` | Newsletter storyboard rendered as a short LinkedIn MP4 |
| 2 | Motion graphics | `text-to-motion`, `chart-to-motion`, `diagram-to-motion` | Reusable title, data, and process scene patterns |
| 3 | Audio and video assembly | `video-compose`, `text-to-speech`, `audio-mix` | Narrated video with synchronized music and assembled scenes |
| 4 | Creative components | Reusable library | A reviewed set of branded layouts, opening hooks, transitions, quote cards, chart styles, and closing calls to action |
| 5 | Distribution assets | `video-to-thumbnail`, `linkedin-package` | Thumbnail and a publish-ready folder with video, captions, post copy, and metadata |

`video-transition` is a reusable scene or assembly component in phase 3, not a separate command by default. Add standalone commands only when they support a distinct user workflow. `linkedin-package` is proposed to make the two phase 5 deliverables explicit; it packages outputs and does not publish to LinkedIn.

Treat the phase 2 and phase 3 names as capabilities first. Add a standalone command only when it has a distinct input and output that users need to run on its own. Otherwise, expose it as a component in the shared composition workflow.

### Phase 1 workflow

1. Provide newsletter text as Markdown or plain text, with its source URL when available.
2. Run `scene-compose`. It uses Atom text generation to draft a short script and storyboard with a central idea, opening hook, key points, closing call to action, and source passages for factual claims.
3. Review or edit `storyboard.json`. `scene-compose` maps the approved storyboard to a selected pattern and writes an editable scene bundle.
4. Run `scene-render` to create an MP4 and a manifest with source and render provenance.
5. Review the MP4, revise the storyboard or pattern, and render again.

Phase 1 targets a 30 to 60 second vertical LinkedIn video at 1080 × 1920, with an opening hook, three to five content scenes, and a closing call to action. It uses supplied images and simple text or shape treatments. It does not depend on TTS, charts, diagrams, AI video, or automatic LinkedIn publishing.

## Architecture and file map

- Create `newsletter_storyboard.py` for the prompt, response schema, source-claim references, and validation for newsletter-to-script drafting. `scene-compose` calls the existing Atom text endpoint through this helper; it does not add another model runtime or a third Skill.
- Create `media_scene.py` for storyboard-to-scene mapping, scene schema validation, asset resolution, portable bundle creation, provenance, and checksums.
- Create `media_render.py` for Chromium frame rendering, FFmpeg encoding, and output inspection. Keep command construction and resource limits in this module.
- Modify `atom_client.py` to register the two Skills, parse their CLI arguments, report local and node prerequisites, and return concise results with report paths.
- Modify `Formula/atom.rb` and the Homebrew tap formula only if phase 1 adds a Python package or executable dependency. Prefer installed Chromium and FFmpeg discovery before adding a large bundled browser download.
- Modify `README.md` to explain the local composition workflow, requirements, outputs, and limits.
- Create `docs/newsletter-video-workflow.md` for the end-to-end process and editorial review points.
- Create `docs/media-scenes.md` as the reference for the JSON scene format and component contract.
- Create `tests/test_media_scene.py` for schema and bundle validation, and `tests/test_media_render.py` for renderer behavior with small fixtures and mocked process calls.
- Add small source fixtures under `tests/fixtures/media/`. Do not commit generated MP4 files.

## Phase 1 implementation

### Task 1: Define the newsletter-to-storyboard contract

**Files:**
- Create: `newsletter_storyboard.py`
- Modify: `atom_client.py`
- Create: `tests/test_newsletter_storyboard.py`
- Create: `docs/newsletter-video-workflow.md`

**Interface:** `scene-compose --newsletter NEWSLETTER.md --output-dir PROJECT` accepts source text, optional source URL, target duration, audience, and tone. The Atom text response must contain a title, hook, narration, three to five ordered scenes, closing call to action, and exact source excerpts for factual statements. Validate that every excerpt appears in the newsletter text. Reject malformed JSON, unsupported duration, empty source text, and factual claims without matching source excerpts. The output includes an editable `storyboard.json`.

- [ ] Set a LinkedIn short-form target duration and a default scene count.
- [ ] Prompt Atom to retain source meaning, avoid adding unsupported facts, and write spoken language suitable for narration.
- [ ] Validate the storyboard and include the prompt, raw model response, validated result, and source hash in the workflow record.
- [ ] Document the human review step before rendering and how edited storyboard JSON is reused without another model call.

### Task 2: Define the scene project contract

**Files:**
- Create: `docs/media-scenes.md`
- Create: `tests/fixtures/media/minimal-scene.json`
- Create: `tests/fixtures/media/sample.svg`

**Interface:** A project JSON file contains `schema_version`, `canvas`, `fps`, `scenes`, and optional `assets`. The initial canvas is portrait at 1080 × 1920. Each scene has a stable ID, duration, and ordered `elements`. Each element declares a supported `type`, timeline interval, and type-specific content. Asset paths resolve relative to the project file. Reject path traversal outside the project directory by default.

- [ ] Specify a versioned schema and provide one minimal portrait project with a title, image, and SVG shape.
- [ ] Define validation errors for missing assets, unsupported element types, invalid durations, out-of-canvas positions, and unsafe paths.
- [ ] Define which values are source inputs and which values are normalized into the portable bundle.
- [ ] Document font fallback behavior and record the selected font family in the manifest.

### Task 3: Build and validate portable scene bundles

**Files:**
- Create: `media_scene.py`
- Create: `tests/test_media_scene.py`

**Interface:** `compose(storyboard_path: Path, pattern: str, output_dir: Path) -> dict[str, Any]` maps an approved storyboard to a named LinkedIn pattern, validates the scene project, copies or references approved local assets, writes normalized scene JSON and the browser document, then returns bundle metadata. It does not render video.

- [ ] Implement JSON parsing and schema validation with actionable path-qualified errors.
- [ ] Resolve and hash every local asset before writing output.
- [ ] Add the initial patterns `hook-story-cta` and `insight-breakdown-cta`, each with explicit scene timing, mobile-safe typography, and layout rules.
- [ ] Generate self-contained HTML, CSS, and SVG from validated data. Escape user text and attribute values.
- [ ] Write `source.md`, editable `storyboard.json`, `scene.json`, `index.html`, and `manifest.json` into the project directory.
- [ ] Write the bundle to a temporary directory and replace generated scene files only after every file is complete. Preserve `source.md` and editable `storyboard.json` when rebuilding the same project.

### Task 4: Resolve and document the Chromium rendering path

**Files:**
- Modify: `docs/media-scenes.md`
- Modify: `Formula/atom.rb` only if a package dependency is selected

**Interface:** The renderer uses a supported local Chromium installation and FFmpeg. `atom skill list` reports each missing executable separately. A setup command must tell the user exactly how to install any missing prerequisite.

- [ ] Use Playwright's Python API to control headless Chromium. Set a scene timestamp before capturing each frame.
- [ ] Pin the Playwright package version in the Homebrew formula and document the explicit Chromium installation command.
- [ ] Confirm with a short scene that seeking to the same timestamp twice produces the same frame before building the full renderer.
- [ ] Do not download Playwright or Chromium in response to a render command. Report a missing dependency with the setup command.
- [ ] Set per-render limits for duration, dimensions, frame rate, frame count, and temporary disk use.

### Task 5: Render a scene bundle to MP4

**Files:**
- Create: `media_render.py`
- Create: `tests/test_media_render.py`

**Interface:** `render(bundle_dir: Path, output_path: Path, *, preset: str = "linkedin") -> dict[str, Any]` renders the bundle, encodes H.264 MP4 with FFmpeg, validates the result with ffprobe, and updates the render manifest with timing and output checksum.

- [ ] Render frames at explicit timestamps so the same bundle does not depend on wall-clock playback speed.
- [ ] Pipe frames to FFmpeg with bounded buffering instead of storing an unbounded image sequence.
- [ ] Support the `linkedin` 1080x1920 preset, with aspect-preserving padding as the default.
- [ ] Encode H.264 using `yuv420p` and `+faststart` for common playback and upload support.
- [ ] Write to a temporary output and replace the requested output only after ffprobe confirms dimensions, frame rate, duration, and video stream.
- [ ] Record Chromium and FFmpeg versions, selected font, preset, elapsed time, source hashes, and output SHA-256.
- [ ] Fail with a clear message if Chromium, FFmpeg, ffprobe, or the output validation step is unavailable.

### Task 6: Expose the newsletter workflow and two local Skills

**Files:**
- Modify: `atom_client.py`
- Modify: `tests/test_atom.py`

**Interface:**
- `atom skill scene-compose --newsletter newsletter.md --source-url https://example.com/newsletter --duration 45 --output-dir project`
- `atom skill scene-compose --storyboard project/storyboard.json --pattern hook-story-cta --output-dir project`
- `atom skill scene-render --input-dir project --output linkedin-video.mp4 --preset linkedin`

- [ ] Add exactly the two phase 1 commands without changing the existing inference commands.
- [ ] Let `scene-compose` draft from a newsletter or rebuild from an edited storyboard. Require exactly one input mode.
- [ ] Add `--source-url`, `--duration` (default 45 seconds), `--audience`, and `--tone` to newsletter mode.
- [ ] Make the `linkedin` preset vertical 1080x1920.
- [ ] Report local CPU runtime and prerequisite state in `atom skill list`.
- [ ] Print a short success line with output path, duration, dimensions, and render time. Keep full provenance in `manifest.json`.
- [ ] Return nonzero with a direct fix when input validation or a prerequisite fails.
- [ ] Allow newsletter drafting only when a connected Atom text service is available. Allow edited-storyboard composition and rendering without a node connection.

### Task 7: Document an end-to-end deliverable workflow

**Files:**
- Modify: `README.md`
- Create: `docs/newsletter-video-workflow.md`
- Modify: `docs/media-scenes.md`

- [ ] Add one complete command sequence from newsletter Markdown through storyboard review and MP4 rendering.
- [ ] Explain which steps use Atom text inference and which steps run locally on CPU.
- [ ] Explain that phase 1 renders supplied assets and scene components; it does not generate images, video, or speech.
- [ ] List CPU, memory, disk, Chromium, and FFmpeg requirements after measuring the first supported implementation.
- [ ] Explain the manifest and how an agent can inspect the source hashes, renderer versions, and output properties.
- [ ] Keep the existing GPU Skills and their requirements in their own documentation section.

### Task 8: Review and iterate on the first deliverables

**Files:**
- Review: `media_scene.py`
- Review: `newsletter_storyboard.py`
- Review: `media_render.py`
- Review: `atom_client.py`
- Review: `README.md`
- Review: `docs/media-scenes.md`

- [ ] Create a sample video from a newsletter with a clear thesis, supporting points, and a call to action.
- [ ] Render the sample to the LinkedIn vertical preset on macOS CPU.
- [ ] Review factual fidelity, opening hook, pacing, readability on a phone, scene changes, clipping, font substitutions, and final call to action.
- [ ] Review each `manifest.json` and confirm that a reviewer can trace output files back to source assets and settings.
- [ ] Record generation and render time, peak memory, output size, and editorial or visual defects for each iteration.
- [ ] Revise the storyboard prompt, scene pattern, or layout based on observed defects, then render again.
- [ ] Decide whether phase 1 meets the acceptance criteria before starting motion graphics.

## Phase 1 acceptance criteria

- A user can go from newsletter text to an editable storyboard, review it, and render a LinkedIn-ready vertical MP4.
- The script preserves the newsletter's key facts and identifies source passages for factual claims.
- The first composition patterns produce readable text, clear scene progression, and a closing call to action.
- The renderer preserves aspect ratio and can use the LinkedIn vertical preset.
- A failed render leaves no partial final file and gives a useful error.
- The manifest identifies source assets and their SHA-256 hashes, output hash, settings, tool versions, elapsed time, dimensions, frame rate, and duration.
- An agent can inspect the source newsletter, approved storyboard, scene bundle, and manifest to trace the final MP4.
- The output receives a manual visual review. Passing technical metadata checks alone does not mark visual quality as passed.

## Phase gates

- Start phase 2 after the first LinkedIn pattern has been reviewed and revised on at least three different newsletters.
- Start phase 3 after the scene timeline supports reliable durations, scene boundaries, and audio tracks.
- Build the reusable creative library from patterns that worked across those newsletter examples. Do not design it from one video.
- Start phase 5 after the final MP4, captions, and thumbnail can be generated from the same approved project and verified together.
