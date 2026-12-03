# Premium newsletter video Skills implementation plan

> **Implementation record:** Core CPU-first workflow implemented in this repository. See the status and remaining human gates below; this file records the implementation and its acceptance criteria.

**Goal:** Turn an approved newsletter into a source-faithful, visually coherent, narrated LinkedIn video with readable typography, relevant scene imagery, coordinated CPU motion, and reviewable quality evidence.

**Architecture:** Add one versioned creative style profile that controls every visual and audio stage. `scene-compose` uses the connected Atom text service to produce an editable, source-linked script and visual scene plan. Local CPU Skills render graphics, motion, transitions, captions, audio mix, previews, and final video. The existing Windows GPU endpoint may generate still images for selected scenes; the pipeline never requests GPU video generation.

**Tech Stack:** Python CLI, JSON profiles and scene bundles, existing Atom text and image endpoints, Chromium canvas renderer, FFmpeg/ffprobe, bundled licensed fonts, and unittest fixtures with network calls mocked.

## Global constraints

- Target 1080 × 1920, 30 fps LinkedIn videos between 30 and 60 seconds.
- Keep the Mac CPU responsible for scene composition, motion, transition effects, caption rendering, audio mixing, encoding, previews, and validation.
- Use the Windows GPU node only for optional still-image generation through the existing image endpoint. Never call the video endpoint from this workflow.
- Keep source claims, names, numbers, quotations, and URLs traceable to the input newsletter. Do not treat an exact quote match as proof that the quote supports a claim.
- Store one selected style profile in each project. All Skills read the same profile and record its version and checksum. Skills must not invent their own font, color, size, or movement defaults.
- Review the storyboard before generating scene images. Review the style board and asset contact sheet before final rendering.
- Accept a user-recorded voiceover as the first audio path. TTS is optional and requires its own language, quality, license, and speed evaluation.
- Accept user-supplied music only. Do not bundle tracks without a license.
- Keep low-level components such as charts, quote cards, and text animation as scene effects. Do not create a separate top-level CLI command for every effect.
- Keep `video.generate` unavailable until the Windows node passes a separate quality and reliability gate.
- A passing MP4 probe does not prove visual quality. Save screenshots, contact sheets, audio measurements, source checks, and render metadata for review.

## Implemented baseline

- `scene-compose` assigns each scene a visual purpose and source references, and requires an explicit style profile.
- `style-preview` creates two offline boards; `scene-assets` manages optional still-image generation through the existing image endpoint and requires review before recomposition.
- The Mac renderer uses the bundled style profile for typography, palette, spacing, bounded image motion, charts, diagrams, and scene transitions.
- `audio-mix` combines supplied voiceover and optional user-provided music on CPU. Local TTS remains deferred pending human listening evaluation.
- `scene-review` records source and style checks, contact sheets, sampled frames, and technical media evidence. `video-package` requires a matching reviewed video hash and human-review confirmation.
- `atom test cpu` and the unit suite exercise local components without requesting image or video inference.

## Implementation status and remaining gates

- Implemented: the seven dependency stages in this plan, the two bundled style profiles and licensed fonts, source-linked scene planning, optional per-scene still assets, CPU graphics and motion, supplied voiceover mixing, review reports, video validation, posters, center-cropped variants, CLI integration, documentation, and Homebrew formula packaging.
- Published as [`cli-v0.5.33`](https://github.com/glyfo/atom/releases/tag/cli-v0.5.33); the Homebrew tap now installs it. `brew upgrade glyfo/atom/atom` installed `atom-cli 0.5.33`, and the installed package passed both `atom test cpu` (30 seconds, 1080 × 1920, 30 fps, 900 frames) and `atom skill style-preview` with both profiles.
- Verified in this checkout: 95 unit tests passed; both mobile style boards rendered locally with no inference requests and passed profile contrast checks; CLI help lists the new Skills; `git diff --check` passed.
- Human review still required: inspect both style boards, choose the profile for a real newsletter, review generated stills and the final contact sheet, and listen to any audio mix. Automated checks do not certify aesthetic quality or factual entailment.
- Deferred: production TTS pending comparative listening and backend/license selection; GPU video generation remains unsupported by design. This is a CLI-only release; the server remains at `server-v0.4.24`.

## File map

- Create `media_style.py` for profile parsing, validation, font resolution, contrast checks, and stable profile hashes.
- Create `style_profiles/cinematic-editorial.json` and `style_profiles/data-newsroom.json` with the two approved art directions.
- Create `style_profiles/fonts/` for pinned font files and their license texts.
- Create `tests/test_media_style.py` and `tests/fixtures/media/` for profile and scene fixtures.
- Modify `newsletter_storyboard.py` to request visual purpose, visual mode, and image prompt while preserving source references.
- Modify `media_scene.py` to resolve the selected style profile and apply its layout and typography tokens.
- Create `scene_assets.py` for selected still-image generation, supplied-image registration, and contact-sheet output.
- Modify `media_effects.py` and `media_render.py` to consume the style profile and improve CPU chart, diagram, image-motion, and transition rendering.
- Create `media_audio.py` for supplied narration validation, captions timing, audio mixing, normalization, and final mux.
- Modify `local_skills.py` for media metadata and validation output where appropriate.
- Modify `atom_client.py` to expose stage-level Skills and report local CPU or connected-node requirements.
- Modify `tests/test_media_skills.py`, `tests/test_media_render.py`, `tests/test_atom.py`, and create `tests/test_scene_assets.py` and `tests/test_media_audio.py`.
- Modify `Formula/atom.rb` and the Homebrew tap formula to package new Python modules, profiles, and fonts.
- Update `README.md`, `docs/media-scenes.md`, and `docs/newsletter-video-workflow.md`.

## Dependency order

```text
style profile and preview
        ↓
newsletter analysis and scene plan
        ↓
approved scene assets and contact sheet
        ↓
CPU composition, graphics, motion, and transitions
        ↓
captions and supplied voiceover/music mix
        ↓
scene review, source checks, and final MP4 validation
        ↓
thumbnail and optional alternate sizes
```

Do not build scene asset prompts before the style profile exists. Do not build the final audio mix before the silent master has stable timing. Do not implement thumbnails or alternate sizes before the 9:16 master passes the review gates.

## Stage 1: Establish one shared style profile

### Task 1.1: Define the profile schema and loader

**Files:** `media_style.py`, `tests/test_media_style.py`, `tests/fixtures/media/style-profile-invalid.json`

**Interface:** `load_style_profile(profile_path: Path) -> dict[str, Any]` validates `atom.media-style/v1`, resolves local font files, returns normalized tokens, and computes a stable SHA-256.

- [ ] Define required fields: `style_id`, `version`, `canvas`, `safe_area`, `palette`, `fonts`, `type_scale`, `imagery`, `graphics`, `motion`, `transitions`, `captions`, and `narration`.
- [ ] Validate canvas dimensions and frame rate, safe-area bounds, hexadecimal color values, font files, supported font weights, and minimum type size of 32 px.
- [ ] Calculate text-to-background contrast for normal and display text. Report the exact failing token pair and contrast ratio.
- [ ] Reject missing fonts or unknown effect presets instead of silently falling back to a system-dependent font or color.
- [ ] Test valid profile loading, invalid tokens, missing fonts, unsafe margins, contrast reporting, and stable profile hashes.

### Task 1.2: Add the two candidate style profiles

**Files:** `style_profiles/cinematic-editorial.json`, `style_profiles/data-newsroom.json`, `tests/test_media_style.py`

- [ ] Encode the cinematic profile: 1080 × 1920 at 30 fps; 90 px side margins, 140 px top, and 240 px bottom safe area; ink `#101820`, warm white `#F4F1E8`, cool gray `#B9C4CC`, coral `#F0785A`, and teal `#5BC8B4`.
- [ ] Set the cinematic type scale to Source Sans 3 at 96 px for hooks, 72 px for scene titles, 42 px for body and captions, 34 px for labels, and 32 px minimum. Use Source Serif 4 for quotes only.
- [ ] Set cinematic imagery to text-free editorial photography with one subject, motivated natural light, and image composition suited to the renderer's crop. Set motion to slow pushes or drifts up to 8 percent and use cuts by default with short dissolves between related scenes.
- [ ] Encode the newsroom profile with the same canvas and safe areas; use paper `#F7F5EF`, white `#FFFFFF`, charcoal `#17212B`, slate `#55616D`, cobalt `#315FE8`, and coral `#D9534A`.
- [ ] Set the newsroom type scale to IBM Plex Sans at 92 px for hooks, 68 px for scene titles, 40 px for body, 42 px for captions, 32 px for labels, and 32 px minimum. Use IBM Plex Mono for numbers and source labels.
- [ ] Set newsroom charts and diagrams to use high-contrast panels, direct labels, and SVG/canvas-rendered text. Set image motion to a maximum 5 percent scale change. Use hard cuts by default and short wipes only for a topic or data change.
- [ ] Package font files and matching OFL license texts. Record font hashes so Chromium uses the same files on supported Macs.
- [ ] Test both profiles against the same fixtures and confirm that only presentation tokens change. Source text, facts, and chart values must stay identical.

### Task 1.3: Render a CPU style preview and select a direction

**Files:** `media_render.py`, `atom_client.py`, `tests/test_media_render.py`, `tests/test_atom.py`

**Interface:** `atom skill style-preview --style STYLE_ID --output-dir OUTPUT_DIR` renders static PNGs and an HTML contact sheet from local fixtures.

- [ ] Render a hook, photo-led content scene, quote, chart, and CTA for each style using the same source fixture.
- [ ] Show the selected fonts, font sizes, color values, margins, and image crop on the contact sheet.
- [ ] Include one 360 px-wide preview of every scene so the user can inspect mobile readability.
- [ ] Assert that preview generation makes no Atom text, image, or video requests.
- [ ] Review both boards and select one profile for the newsletter workflow before continuing to the full video pipeline.

**Gate:** The selected board must have no clipped titles, no body text below 32 px, no caption overlap, valid contrast results, and consistent chart labels. Do not render a full newsletter video before this gate passes.

## Stage 2: Plan newsletter scenes with explicit visual intent

### Task 2.1: Extend the storyboard contract

**Files:** `newsletter_storyboard.py`, `tests/test_newsletter_storyboard.py`, `docs/newsletter-video-workflow.md`

**Interface:** Each scene contains `purpose`, `narration`, `on_screen_text`, `source_quotes`, `visual_mode`, `visual_direction`, `image_prompt`, and optional `image_path` and `metric`.

- [ ] Define `visual_mode` values `generated_image`, `supplied_image`, `data_graphic`, `diagram`, and `typography`.
- [ ] Make `scene-compose` ask for one central video idea, an opening hook, a clear progression, three to five content scenes, and a relevant CTA.
- [ ] Require every factual scene to cite exact newsletter excerpts. Preserve the current exact-quote check and report that it does not prove semantic entailment.
- [ ] Require a visual direction for every scene. Require an image prompt only for `generated_image` scenes.
- [ ] Make image prompts text-free and specific about subject, framing, light, and useful negative space. Keep words, numbers, charts, and logos in renderer data.
- [ ] Add schema tests for every visual mode, missing source quotes, invalid image fields, unsupported modes, and excessively long on-screen text.

### Task 2.2: Apply the selected style to scene composition

**Files:** `media_scene.py`, `tests/test_media_scene.py`, `docs/media-scenes.md`

- [ ] Make scene creation read the project's `style-profile.json` and use its typography, palette, margins, layouts, and caption placement.
- [ ] Add a visual layout field per scene so a photo, chart, quote, and typographic scene reserve the correct image and text area.
- [ ] Make `scene-compose --storyboard ...` preserve the selected profile and reviewed image paths when it rebuilds scene files.
- [ ] Add the style ID, profile version, checksum, scene map, and visual mode to `manifest.json`.
- [ ] Test that rendering the same story with each profile changes layout tokens but does not alter factual content or duration.

## Stage 3: Build and review scene image assets

### Task 3.1: Add per-scene asset orchestration

**Files:** `scene_assets.py`, `atom_client.py`, `tests/test_scene_assets.py`, `tests/test_atom.py`

**Interface:** `atom skill scene-assets --input-dir PROJECT --generate-missing [--scene ID]` creates assets only for selected `generated_image` scenes without an image path.

- [ ] Reuse the authenticated `/image` endpoint. Do not add a video endpoint call.
- [ ] Limit one command to five generated stills. Keep the image dimensions compatible with the selected profile's renderer crop.
- [ ] Write files under `assets/generated/` and record the scene ID, exact prompt, model/profile, dimensions, bytes, checksum, and elapsed time in `asset-plan.json`.
- [ ] Update only the matching image path in `storyboard.json`. Never overwrite a supplied image. Require `--force` plus an explicit scene ID to regenerate an image.
- [ ] Generate `asset-review.html` with one labeled thumbnail per image, its scene purpose, headline, visual direction, and prompt.
- [ ] Preserve successful assets if a later image request fails. Give a clear retry command for the failed scene.
- [ ] Mock image requests in unit tests and assert that the command calls `/image` only for eligible scenes and never `/video`.

### Task 3.2: Recompose the reviewed asset set

**Files:** `media_scene.py`, `tests/test_media_scene.py`, `docs/newsletter-video-workflow.md`

- [ ] Require the user to review `asset-review.html` before rebuilding the project.
- [ ] Rebuild through `scene-compose --storyboard PROJECT/storyboard.json --output-dir PROJECT`.
- [ ] Keep source text, draft, selected style, and images unchanged during recomposition.
- [ ] Test that missing or unsafe image paths fail before writing new scene files.

## Stage 4: Improve CPU graphics, motion, and transitions

### Task 4.1: Make existing components consume the selected style

**Files:** `media_effects.py`, `media_scene.py`, `tests/test_media_skills.py`

- [ ] Replace hard-coded effect colors and type sizes with values resolved from the project profile.
- [ ] Keep bars, line charts, process diagrams, quotes, and metric cards as renderer components. Do not create a top-level command for each component.
- [ ] Apply the selected profile's grid, spacing, corner radius, line weight, chart label font, and value hierarchy.
- [ ] Reject missing values or labels that overflow their safe area. Use profile-defined truncation rules only for nonessential labels.
- [ ] Test all 15 current components under the selected style and check that no component substitutes a local palette or font.

### Task 4.2: Coordinate image and graphic motion

**Files:** `media_scene.py`, `media_effects.py`, `tests/test_media_skills.py`

- [ ] Support profile-defined `static`, slow push, slow pull, and horizontal drift for still images.
- [ ] Animate title entrances, counters, charts, and diagrams with bounded easing and scene timing.
- [ ] Keep charts and dense text static unless the profile explicitly requests a short reveal.
- [ ] Keep all motion deterministic and CPU-only. Test first, midpoint, and last frames for crop bounds and overlapping type.

### Task 4.3: Replace the current transition reveal with scene transitions

**Files:** `media_render.py`, `media_effects.py`, `tests/test_media_render.py`

- [ ] Support hard cut, dissolve, wipe, and push transitions between complete scenes.
- [ ] Let the profile set allowed transition types and default durations. Use cuts for most boundaries.
- [ ] Normalize scenes before transition composition and preserve exact target duration, 30 fps, and frame count.
- [ ] Fail with the scene boundary and transition type if FFmpeg cannot encode the transition. Keep an existing final output until a new file validates.
- [ ] Test all transition types with small CPU fixtures and inspect boundary frames.

## Stage 5: Add voiceover, music, captions, and audio mix on CPU

### Task 5.1: Validate supplied audio

**Files:** `media_audio.py`, `tests/test_media_audio.py`, `atom_client.py`

- [ ] Validate local WAV, MP3, and M4A inputs with ffprobe.
- [ ] Record codec, duration, sample rate, channels, bytes, and SHA-256 for each input.
- [ ] Reject corrupt or unsupported audio and report voice/video duration differences before mixing.
- [ ] Support a user-recorded voiceover as the first production audio path. Keep music optional and user supplied.

### Task 5.2: Mix audio into the silent master

**Files:** `media_audio.py`, `atom_client.py`, `tests/test_media_audio.py`

**Interface:** `atom skill audio-mix --input VIDEO.mp4 --voice VOICE.wav [--music TRACK.wav] --output FINAL.mp4` runs entirely on CPU.

- [ ] Keep narration above the music bed, apply a short start/end fade, and avoid clipping.
- [ ] Normalize or report loudness with FFmpeg analysis. Store measured integrated loudness and peak values; do not claim compliance with an unselected platform target.
- [ ] Require an explicit duration policy when the voiceover does not match the video. Never silently stretch or trim narration.
- [ ] Preserve video dimensions, frame rate, frame count, and duration. Encode audio as AAC.
- [ ] Validate the temporary output with ffprobe and a full audio decode before replacing the requested output.
- [ ] Test narration alone, narration with music, invalid audio, duration mismatch, clipping, and failure preservation.

### Task 5.3: Keep local TTS optional

**Files:** Create `docs/tts-evaluation.md`, `tests/fixtures/audio/tts-sample.json`; add a production module only after selecting a backend.

- [ ] Compare two installable local TTS candidates on the target Mac with the same English and Spanish scripts.
- [ ] Record language quality, name/number pronunciation, installation steps, model size, license, offline behavior, CPU latency, and voice consistency.
- [ ] Add TTS only if outputs pass human listening review and can be installed without making `audio-mix` depend on a model.
- [ ] Preserve user-recorded voiceover as a supported alternative.

## Stage 6: Add source, visual, audio, and technical review

### Task 6.1: Add a source-fidelity report

**Files:** Create `media_review.py`, `tests/test_media_review.py`, `tests/fixtures/media/newsletter-review.md`

- [ ] Check that quoted text, names, dates, figures, and URLs appear in the source newsletter.
- [ ] Report every claim with its source excerpt and scene ID. Do not mark semantic support as proven by string matching.
- [ ] Use the connected text service only for an optional semantic review. Label that result separately from deterministic checks.
- [ ] Test exact source matches, missing references, changed figures, and optional model failure.

### Task 6.2: Add visual style and layout checks

**Files:** `media_review.py`, `media_render.py`, `tests/test_media_review.py`, `tests/test_media_render.py`

**Interface:** `atom skill scene-review --input-dir PROJECT [--video FINAL.mp4] --output-dir REVIEW_DIR` writes a contact sheet, sampled screenshots, and a readable review report.

- [ ] Check profile hash, required font availability, minimum text size, contrast, safe-area bounds, missing images, chart labels, and scene duration.
- [ ] Render one screenshot at each scene midpoint and just before and after each transition.
- [ ] Generate a contact sheet with scene ID, visual mode, duration, image source, and profile ID.
- [ ] Mark aesthetic judgments as requiring human review. Do not use heuristic checks to claim that an image looks premium.
- [ ] Test that visual review makes no image, text, or video inference request.

### Task 6.3: Extend final media validation

**Files:** `local_skills.py`, `tests/test_local_skills.py`, `media_review.py`

- [ ] Keep `video-validate` responsible for codec, resolution, frame rate, duration, audio stream presence, and complete decode.
- [ ] Add audio silence, clipping, and loudness measurements to the report when an audio stream exists.
- [ ] Report video integrity separately from visual, narrative, and audio judgments.
- [ ] Test silent and narrated MP4 files and malformed media.

## Stage 7: Add distribution outputs

### Task 7.1: Add thumbnails and optional output sizes

**Files:** Create or extend `media_distribution.py`, `atom_client.py`, `tests/test_media_distribution.py`

- [ ] Generate a thumbnail from an approved scene or timestamp using the local CPU renderer.
- [ ] Add only output sizes with a documented safe-area profile. Recompose from scene data when layout changes; do not stretch vertical text into a wide layout.
- [ ] Record dimensions, crop rules, output hash, and source scene in the manifest.
- [ ] Test thumbnail selection, safe cropping, and output validation.

### Task 7.2: Package and document the release

**Files:** `Formula/atom.rb`, Homebrew tap formula, `README.md`, `docs/media-scenes.md`, `docs/newsletter-video-workflow.md`

- [ ] Add new Python modules, profiles, and font licenses to the Homebrew formula.
- [ ] Document the exact user workflow and distinguish local CPU stages from connected text inference and optional GPU still-image generation.
- [ ] Document that GPU video generation remains unsupported.
- [ ] Run unit tests, `atom test cpu`, and one reviewed end-to-end sample using the selected style. Do not include GPU video in tests.
- [ ] Confirm the release tag, Homebrew version, installed `atom --version`, bundled profile, and font hashes before publishing.

## Implemented workflow

The CLI exposes the following workflow. Review gates are explicit; GPU video generation is not part of it.

```bash
atom skill style-preview --style cinematic-editorial --output-dir preview-cinematic
atom skill style-preview --style data-newsroom --output-dir preview-newsroom
# Select one style after reviewing both boards.
atom skill scene-compose --newsletter newsletter.md --style STYLE_ID --duration 45 --output-dir linkedin-project
atom skill scene-assets --input-dir linkedin-project --generate-missing
# Open asset-review.html, then approve the reviewed stills before recomposition.
atom skill scene-assets --input-dir linkedin-project --mark-reviewed
atom skill scene-compose --storyboard linkedin-project/storyboard.json --output-dir linkedin-project
atom skill scene-render --input-dir linkedin-project --output linkedin-project/video-silent.mp4
atom skill audio-mix --input linkedin-project/video-silent.mp4 --voice voiceover.wav --music licensed-music.wav --output linkedin-video.mp4
atom skill video-validate --input linkedin-video.mp4
atom skill scene-review --input-dir linkedin-project --video linkedin-video.mp4 --output-dir linkedin-project/review
atom skill video-package --input linkedin-video.mp4 --review-dir linkedin-project/review --human-reviewed --output-dir linkedin-video-package
```

`--music` is optional. If the user supplies audio, do not run TTS. If the scene plan needs no generated images, do not call the GPU image endpoint.

