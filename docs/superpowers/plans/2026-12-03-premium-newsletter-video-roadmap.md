# Premium Newsletter Video Skills Roadmap

> Implementation is split into independently reviewable plans. Keep image generation and all video composition/rendering as separate steps; video generation on the Windows GPU node remains out of scope.

**Goal:** Turn an approved newsletter into a visually engaging, narrated vertical LinkedIn video with traceable source facts, reviewed scene imagery, intentional motion, and a final quality report.

**Architecture:** `scene-compose` remains the editorial entry point and creates an editable storyboard. A new image asset step uses the existing image inference endpoint for selected scenes, then builds a visual contact sheet for review. The Mac CPU renderer adds restrained scene motion and deliberate transitions; audio is prepared as a separate track and muxed into the final MP4. Each stage records its inputs and outputs so the user can review and rerun one stage without repeating the others.

**Tech Stack:** Existing Atom text and image endpoints, Python CLI, versioned JSON scene bundles, Chromium canvas renderer, FFmpeg/ffprobe, local audio assets, and unit tests with inference/network calls mocked.

## Global constraints

- Focus on newsletter-derived LinkedIn videos, normally 30–60 seconds and 1080 × 1920 at 30 fps.
- Preserve claims, names, numbers, quotations, and links from the newsletter; keep source excerpts attached to factual scenes.
- Generate illustrative images without text, logos, or invented chart values. Render all meaningful typography and data labels from the reviewed scene project.
- Require storyboard review before generating multiple images or producing the final video.
- Ask for or generate images for scenes where imagery helps the story; use typography, real data graphics, or a deliberate branded end card where a photo would add no value.
- Keep video rendering, image motion, transitions, audio mixing, and final encoding on the Mac CPU. GPU use is limited to Atom's existing still-image generation capability; do not call GPU video generation.
- Support user-supplied voiceover and music. Never bundle music without a license or imply that generated music is cleared for commercial use.
- Keep image generation, TTS, and rendering separately runnable and separately traceable. A failure in one stage must not discard completed artifacts from another.
- A valid MP4 is not proof of editorial or visual quality. Produce screenshots/contact sheets, audio measurements, and a manifest for human review.
- Preserve the existing `atom test cpu` path as a fully local, deterministic check that makes no GPU inference request.

## Current gaps confirmed in the repository

- `newsletter_storyboard.py` requests `visual_direction`, but it does not require a distinct image prompt or visual type for each scene.
- `media_scene.py` can embed a supplied `image_path`; `scene-compose` does not create images or decide which scenes need them.
- `media_render.py` renders a silent video. Its current timeline joins scenes with `concat`; the existing `scene-transition` component is a short overlay reveal, not a varied editorial transition system.
- The CLI has `audio-inspect` and caption utilities, but no speech synthesis, voiceover alignment, music ducking, or final audio/video mix Skill.
- The renderer has no complete-project preview/contact sheet that shows whether imagery, titles, and visual rhythm work together before a long render.

For a priority-by-priority comparison with the proposed catalog, see the [CPU Skill catalog gap analysis](2026-12-03-skill-catalog-cpu-gap-analysis.md). It distinguishes local CPU work from connected text inference and Windows GPU still-image generation.

## Shared creative style

The earlier roadmap did not define a visual style. It proposed adding images, motion, and audio while leaving fonts, colors, layouts, image direction, and narration tone to each Skill. That would keep the outputs inconsistent. The two options below are complete art directions. Both use the same versioned style file, and every Skill reads the same settings.

### Option A: Cinematic editorial

Use Source Sans 3 for titles, body text, and captions. Use Source Serif 4 only for quotations. Use an ink canvas (`#101820`), warm white type (`#F4F1E8`), cool gray secondary type (`#B9C4CC`), coral accent (`#F0785A`), and a restrained teal accent (`#5BC8B4`). Limit each scene to one accent color.

Use a 1080 × 1920, 30 fps canvas with 90 px side margins, 140 px top margin, and 240 px bottom-safe area. Use 96 px hook titles, 72 px scene titles, 42 px body text and captions, 34 px labels, and 32 px minimum text. Keep headlines under three lines and captions under two. Put one photographic image in the main scene area, framed around one clear subject with natural light and negative space. Keep data graphics and quote cards distinct from photographic scenes.

Use slow image pushes or drifts, hard cuts for most scene changes, and short dissolves only between related scenes. Set narration to a warm, measured editorial tone. Music stays optional and subtle. See the [cinematic editorial style plan](2026-12-03-style-cinematic-editorial.md).

### Option B: Data newsroom

Use IBM Plex Sans for titles, body text, and captions. Use IBM Plex Mono for numbers, chart labels, and source notes. Use a warm paper canvas (`#F7F5EF`), charcoal type (`#17212B`), slate secondary type (`#55616D`), cobalt accent (`#315FE8`), and coral accent (`#D9534A`). Limit each scene to one accent color.

Use the same 1080 × 1920, 30 fps canvas and safe areas as Option A. Use 92 px hook titles, 68 px scene titles, 40 px body text, 42 px captions, 32 px labels, and 32 px minimum text. Keep headlines under three lines and captions under two. Use a clear grid, larger data callouts, compact charts, and occasional editorial photos. Draw text and charts in the renderer. Do not ask the image model to render words, logos, or numbers.

Use hard cuts as the default, animate charts and figures in short reveals, and use a wipe only when it explains a change in topic or data. Set narration to a clear, direct explainer tone. Music stays optional and subtle. See the [data newsroom style plan](2026-12-03-style-data-newsroom.md).

### Shared implementation for either option

Store the selected tokens in a versioned `style-profile.json` inside each project. The profile defines fonts and weights, canvas dimensions, safe areas, palette roles, type sizes, image-art direction, scene layouts, movement and transitions, caption style, and narration direction. `scene-compose`, `scene-assets`, `scene-effects`, `scene-render`, text-to-speech, and audio mixing consume that profile. Each manifest stores the profile version and checksum. A skill must not quietly substitute its own fonts, colors, or motion defaults.

Bundle the selected font files and their licenses with the CLI so Chromium renders the same font on each supported Mac. Keep decorative progress bars and project names out of the final video. Show them only in review previews. Generate a style board from the chosen profile before generating a full video's images.

Both options are complete plans. Choose the visual direction that matches the intended newsletter audience. After the choice, use that style profile across the existing image, motion, and audio plans.

## Delivery order

| Stage | Deliverable | Detailed plan |
| --- | --- | --- |
| 0. Creative style | Select one of the two art directions and create its shared `style-profile.json` and preview board | [Cinematic editorial](2026-12-03-style-cinematic-editorial.md) or [Data newsroom](2026-12-03-style-data-newsroom.md) |
| 1. Scene visual direction and assets | Storyboard specifies visual intent; selected scenes get distinct generated or supplied images; contact sheet is reviewable | [Scene assets plan](2026-12-03-newsletter-scene-assets-plan.md) |
| 2. Editorial motion | Distinct but restrained image motion, animated graphics, and scene-aware transitions | [Motion design plan](2026-12-03-newsletter-motion-design-plan.md) |
| 3. Narration and sound | User voiceover or selected local TTS, optional licensed music, ducking, sync, and final mux | [Audio pipeline plan](2026-12-03-newsletter-audio-pipeline-plan.md) |
| 4. Integrated review | A low-cost preview, sampled PNGs, audio/video validation, complete manifest, and one final output directory | Integrate acceptance tasks below after stages 1–3 |

Stages 1–3 can be reviewed separately, but the final end-to-end flow must compose their outputs without overwriting reviewed inputs. Do not add a single `premium` command until each stage has stable inputs, outputs, and error messages.

## Integrated workflow target

```bash
atom skill scene-compose --newsletter newsletter.md --duration 45 --output-dir linkedin-project
atom skill scene-assets --input-dir linkedin-project --generate-missing
atom skill scene-compose --storyboard linkedin-project/storyboard.json --output-dir linkedin-project
atom skill scene-preview --input-dir linkedin-project --output-dir linkedin-project/review
atom skill scene-render --input-dir linkedin-project --output linkedin-project/video-silent.mp4
atom skill text-to-speech --input-dir linkedin-project --output linkedin-project/audio/voiceover.wav
atom skill video-compose --input linkedin-project/video-silent.mp4 --voice linkedin-project/audio/voiceover.wav --music assets/licensed-bed.wav --output linkedin-video.mp4
atom skill video-validate --input linkedin-video.mp4
```

The workflow commands are available in CLI 0.5.33. `--music` is optional. The user reviews the storyboard before image generation and reviews the asset contact sheet before rendering. A recorded voiceover can replace `text-to-speech`.

## Integrated acceptance criteria

- Every factual scene retains one or more source excerpts and a validated link to the source newsletter.
- Every stage reads the same selected style profile; the project stores its version and checksum.
- The style-board preview shows the selected palette, type hierarchy, image art direction, caption style, motion, and voice direction before a full video run.
- Every scene declares a visual mode: generated image, supplied image, data graphic, diagram, or typography. No image is generated for a scene whose visual mode is not imagery.
- Generated/supplied image coverage, prompts, profiles, file sizes, checksums, and scene associations appear in the project manifest.
- A contact sheet contains one labeled thumbnail per visual scene and can be reviewed before final rendering.
- Scene motion and transition choices have per-scene or per-cut provenance. A video does not apply the same conspicuous transition to every cut.
- Final MP4 contains H.264 video and an audio stream when voiceover is provided. It is exactly 1080 × 1920, 30 fps, within the selected duration, and plays from start to finish.
- Narration aligns with the approved script and scene order. Music is optional, lower in level than narration, and has clean start/end fades. Report measured levels and clipping checks instead of silently claiming broadcast loudness.
- Final review artifacts include a contact sheet, scene-boundary and midpoint screenshots, audio/video probe report, and a manifest containing source and output hashes, prompts, model/runtime identifiers when available, timings, and validation results.
- Tests for the CPU pipeline use fixtures/mocks and assert that no `/video` inference request is made. GPU image inference is exercised only in an explicit connected-node image test.

## Final review tasks

### Task 1: Add a consolidated scene preview and visual report

**Files:** `media_render.py`, `atom_client.py`, `tests/test_media_render.py`, `tests/test_atom.py`, `docs/newsletter-video-workflow.md`

- [ ] Add `scene-preview --input-dir PROJECT --output-dir PROJECT/review` to capture a thumbnail at the midpoint of every scene and just before/after every transition.
- [ ] Generate an HTML contact sheet that shows the thumbnail, scene title, scene duration, visual source, and selected motion/transition.
- [ ] Record missing assets, text overflow, unresolved source references, and invalid image dimensions as actionable findings.
- [ ] Keep preview generation CPU-only and skip speech/image/network inference.
- [ ] Test empty scenes, missing image files, long titles, and all output paths; verify that preview failure leaves the project and final MP4 untouched.

### Task 2: Validate an integrated sample and document the workflow

**Files:** `tests/fixtures/media/`, `tests/test_newsletter_video_workflow.py`, `README.md`, `docs/newsletter-video-workflow.md`, `docs/media-scenes.md`

- [ ] Add a source newsletter fixture with verifiable claims, a supplied image fixture, a licensed sample music fixture only if repository licensing permits it, and a short voice fixture or mocked TTS output.
- [ ] Run the pipeline in separate stages and assert that reviewed storyboard and image assets survive later stages unchanged.
- [ ] Validate one rendered MP4 with and without music, one generated narration path via a mocked backend, and one user-supplied voiceover path.
- [ ] Inspect scene contact sheets and listen to the final sample; check phone readability, visual relevance, pacing, narration sync, music balance, and clean cuts.
- [ ] Document actual output folders, which commands call the Atom server, which commands use CPU, how to replace one image or voiceover, and how to assess failures from the manifest.
- [ ] Run the unit suite and the local `atom test cpu`; verify the latter sends no network or GPU request.

