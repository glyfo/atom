# Produce content from a newsletter

Atom turns a newsletter into a directed, scene-based video production. The local Factory Run keeps the source, plans, scene evidence, review decisions, trace, and delivery together. Text inference, image generation, voice synthesis, speech transcription, audio mixing, and HyperFrames previews and master renders call the connected Atom Server; the Line fails closed when a required remote service is unavailable. Deterministic scene and motion planning, captions, and packaging run locally on CPU. Binary media returns to the Run through authenticated, hash-verified artifacts; the server removes temporary artifacts after use or expiry.

## Standard workflow: `atom factory`

Use the Brand Factory to create and approve a portable Brand Profile once. It records palette roles, typefaces, assets, voice guidance, image direction, and source hashes. Palette can come from explicit roles in the brief or deterministic sampling from artwork. Review the candidate and its contrast check before approval. The Factory does not assign the profile to a newsletter or production Line.

```bash
atom factory run brand identity-to-profile \
  --brand-source brand-source \
  --brand-brief brand-source/brand-brief.json
atom factory approve-brand-profile PATH_TO_CANDIDATE
```

The Media Factory consumes that approved profile with independent composition, format, and quality inputs. It resolves them before any creative Skill runs and stores `resolved-media-profile.json` in the Run. `premium` means the output must pass premium quality checks. It does not bundle brand styling with one production workflow.

## Request several deliverables in one Run

`media/newsletter-to-video` keeps one shared source extraction and editorial direction per Run. The selected format profile controls the one video master. A deliverable request can add destination-specific social copy, a blog article, and an email. Each requested text piece has its own audience, objective, editorial angle, and call to action.

The binding keeps the editorial job separate from the Atom implementation:

| Factory Stage and Skill | Atom command | Shared or per Run |
| --- | --- | --- |
| `content.extract`: `text.extract` | `content-extract` | Shared source facts |
| `video.blueprint.design`: `narrative.design`, `visual.storytelling`, `brand.composition` | `scene-compose` | Shared video direction |
| `content.adapt`: `content.adapt` | `content-adapt` | One model request for all requested written pieces |
| `scene.plan`: `scene.plan` | `scene-plan` | One selected video format |
| `assets.produce`: `image.generate`, `brand.composition` | `scene-assets` | Shared video image assets |
| `video.render`: `video.render` | `scene-render` | One selected video format |

The Line runs fact extraction and video direction once. `content.adapt` uses both artifacts to create the requested text pieces. The video continues through the existing production stages.

Pass `--format` to select the video master profile. Pass `--deliverables` to request additional written pieces. The request does not create a new Line for each destination.

```bash
atom factory profiles

atom factory run media newsletter-to-video --format linkedin-vertical ...
atom factory run media newsletter-to-video --format youtube-shorts ...
atom factory run media newsletter-to-video --format instagram-reels ...
atom factory run media newsletter-to-video --format tiktok-vertical ...
```

For example, request social copy for four destinations, plus a blog article and an email, in the same Run:

```bash
atom factory run media newsletter-to-video \
  --newsletter newsletter.md \
  --brand-profile PATH_TO_APPROVED_BRAND_PROFILE \
  --composition editorial \
  --format instagram-reels \
  --quality premium \
  --deliverables examples/media-factory-smoke/deliverables.json \
  --output-dir /tmp/atom-media-run
```

The video master uses the single selected `--format`. The request creates destination-specific social copy, a blog article, and an email under `delivery/content-deliverables/`. It does not render a separate video edit for each social destination. The package includes `manifest.json` and `generation-trace.json`; the latter records the shared adaptation prompt, model response, and token usage when the server reports it.

Each request item uses `type` `social-post`, `blog-article`, or `email`. Set `audience`, `objective`, `editorial_angle`, and `call_to_action` to control that piece. Atom validates the response shape, requested IDs, source claim references, and numeric claims before saving the output.

All requested text pieces are produced in one adaptation Stage. A content revision still creates a new Run so its original inputs and decisions remain auditable. For a rejected or failed production Stage, use `atom factory retry-stage RUN_ID STAGE_ID --reason "..."`; Atom keeps the same Run, records another numbered attempt, and replays only that Stage and its downstream dependents. If a Stage failed during execution, `atom factory resume RUN_ID` retries the failed Stage and continues from there. Earlier Stages and their Artifacts are reused.

The YouTube Shorts, Instagram Reels, and TikTok profiles target 45 seconds. The LinkedIn profile targets 35 seconds. The Run records the selected destination, profile version, and duration. The selected audience and screen-text limits reach the editorial and scene-planning Stages.

The current renderer supports vertical output only. A landscape channel profile needs matching layout, safe-area, and render support before it can be added.

Media Run outputs are stored outside the Factory definition tree. By default, Runs go to Atom's application support directory. Pass `--output-dir` to use a separate execution root; Atom creates one unique subfolder per Run. Pass that same directory to `status`, `approve-assets`, `approve-release`, `resume`, and `retry-stage` so they reopen the Run in the right place.

Use `media/newsletter-to-storyboard` when you want the narrative and editable storyboard without rendering or generating images. It consumes the same Brand Profile and profile catalogs as `newsletter-to-video`.

```bash
atom factory run media newsletter-to-storyboard \
  --newsletter newsletter.md \
  --brand-profile PATH_TO_APPROVED_BRAND_PROFILE \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium
```

```bash
atom factory doctor

atom factory run media newsletter-to-video \
  --newsletter newsletter.md \
  --brand-profile PATH_TO_APPROVED_BRAND_PROFILE \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium \
  --output-dir /tmp/atom-media-run
```

Review the generated assets before approving them. Then review each scene preview before Atom assembles the sequence. Review the full sequence preview before it renders the final master. The final video, audio, captions, and thumbnail still require release review.

`atom factory doctor` inspects the paired Atom Server infrastructure: connection, system and GPU details, models, graphics runtime, and server Skills. It does not load Factory definitions or evaluate Lines, Stages, Artifacts, or profiles. `factory run` performs a separate preflight against its selected inputs and Line before creating a Run or starting inference and rendering.

The Run preflight checks the source hash, director's complete opening-to-conclusion arc, narration pace against the target duration, exact source evidence for factual scenes, screen-text limits, image prompts, premium image coverage, layout variety, and resolved editorial tokens before image generation starts. It evaluates deterministic premium policy before rendering the full-sequence preview. The current Line sends previews and the master to `remote.gpu` and never falls back to local rendering.

The editorial composition profile defines hierarchy, narrative roles, image direction, and continuity. The format profile sets safe areas and text limits. The quality profile sets measurable thresholds. The brand profile supplies colors, typefaces, voice tone, and brand constraints. The resolved tokens are stored with the Run and consumed by the scene planner and renderer.

These gates catch incomplete inputs and measurable layout risks before image generation and rendering. They do not prove aesthetic quality; scene and sequence previews still require visual review. See [the preflight plan](superpowers/plans/2026-12-07-newsletter-to-video-preflight-v2.md) for the full sequence and current remote/local execution boundary.

Open `stages/` in the Run folder to follow production in order. Each Stage README identifies its display name, technical Stage ID, and definition version. Use the single `trace.json` beside `stages/` for the Run timeline and Skill spans.

Use the returned Run ID to inspect and advance the work:

```bash
atom factory status RUN_ID --output-dir /tmp/atom-media-run
atom factory approve-treatment RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
atom factory approve-storyboard RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
atom factory approve-assets RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
atom factory submit-scene-review RUN_ID --input PATH_TO_SCENE_REVIEW_JSON --output-dir /tmp/atom-media-run
atom factory submit-sequence-review RUN_ID --input PATH_TO_SEQUENCE_REVIEW_JSON --output-dir /tmp/atom-media-run
atom factory retry-stage RUN_ID assets.produce --reason "Review rejected generated image assets" --output-dir /tmp/atom-media-run
atom factory approve-release RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
```

When a Run pauses with `awaiting_treatment_approval`, review the treatment Artifact linked from the production board. Approve its current hash with `atom factory approve-treatment RUN_ID`. If the direction needs a change, edit the source or storyboard input and start a new Run so the original record stays intact.

When a Run pauses with `awaiting_storyboard_approval`, review the storyboard and shot list. Approve its current hash with `atom factory approve-storyboard RUN_ID`. This approval happens after narration and before image generation.

When a Run pauses with `awaiting_scene_review`, open `workspace/project/scene-previews/` inside the Run and edit its `review-template.json`. Mark every scene `passed` or `revise`; each revision needs a concrete `requested_changes` entry and a structured `patch` using `narration`, `on_screen_text`, `layout`, or `diagram_steps`. Submit the file with `atom factory submit-scene-review`. Atom validates that the submission names the current preview hash, applies the patches, and reruns scene components and downstream checks. Prior attempts remain in the Run, and content-addressed component hashes remain stable for unchanged scenes.

When a Run pauses with `awaiting_sequence_review`, watch `sequence-preview.mp4`, edit its `review-template.json`, and submit it with `atom factory submit-sequence-review`. A revision must name affected scene IDs and include a nonempty `scene_patches` entry for every affected scene. Atom validates and applies those fields, then replays planning and downstream checks before rendering the master. Each review records the exact preview hash, reviewer, findings, and revision targets.

When a review rejects a Stage output, retry just that Stage with `atom factory retry-stage RUN_ID STAGE_ID --reason "what failed and what must change"`. The prior attempt and Artifacts stay in the Run; the retry gets a new attempt number, and dependent Stages rerun against its new output. `resume` is the recovery path when the current Stage itself failed to execute, such as a temporary Atom Server disconnect.

Open the Run's `stages/` folder to follow production in Stage order. Each numbered Stage folder now has a `README.md` with its Stage ID, Stage-definition version, Line version, objective, declared inputs and outputs, and current attempt status. `input/` shows the Artifacts consumed; `output/` shows the Artifacts produced. Every `artifact.json` gives the Artifact type, checksum, validation state, and producing Stage.

`evidence/` contains records about the Stage execution and its checks, not the Artifact contents and not a second trace. `stage.json` records the Stage and Line definition versions, status, timestamps, and Artifact references. `attempt.json` records the execution result and Skill evidence when available. The generated `evidence/README.md` explains these files. When a Stage is retried, each numbered folder under `attempts/` contains that attempt's own inputs, outputs, and evidence. The one ordered Run → Stage → Skill timeline remains `trace.json` at the Run root.

The requested written pieces appear in `delivery/content-deliverables/`. The folder contains one Markdown file per request, a manifest, and the prompt-response trace. The first-cut preview is for review. Atom renders the master only after the sequence review passes.

The production terms have fixed meanings. The brief states the assignment and constraints. The treatment sets the editorial direction. The script contains spoken copy and timing. The storyboard maps the story to scenes and shots. A scene is one visual beat. The first cut is the complete review video. The master is the approved full-quality render. Delivery contains the publishable files and their provenance.

The Run contains `trace.json`, exported in OTLP/JSON shape, and `trace.html`, an offline visual viewer generated from that exact trace. The trace contains a parent span per Run, a span per Stage attempt, and child spans for each Atom Skill invocation, with timing, status, response preview, and Artifact references. The HTML viewer shows the span tree, attributes, statuses, and timeline. See the [visual trace guide](observability/factory-trace-guide.html) for the folder map, field meanings, and current conformance gaps.

```text
atom-run/
  newsletter-to-video/
    <run-uuid>/
      .runtime/                   # hidden state: canonical Artifacts, checkpoints, delivery, work files
      stages/
        01-profile-resolve/
          README.md               # Stage ID/version, purpose, I/O, status
          input/                  # Artifacts consumed
          output/                 # Artifacts produced
          evidence/
            README.md             # Meaning of Stage evidence
            stage.json            # Stage/Line versions and Artifact refs
            attempt.json          # Skill execution evidence
          attempts/                # Present only after a retry
        ...
      trace.json                  # one OTLP/JSON trace for this Run
```

The old `--profile cinematic-editorial`, `--profile data-newsroom`, and `--profile cinematic-premium-v2` flags remain as migration aliases. New runs should choose `--composition`, `--format`, and `--quality` separately.

Each profile selector accepts either an installed catalog ID or a path to a JSON profile with an `id` and `version`. This lets teams introduce their own compatible compositions, output formats, and quality policies without editing the Line or Atom binding. The current renderer supports 1080 × 1920 at 30 fps and the scene patterns and effect recipes shipped with Atom.

The local definition tree is part of this repository. `factories/brand/` defines the Brand Factory. `factories/newsletter-video/` defines Media production. Each Stage declares Artifact inputs and outputs, Skills, dependencies, and approval gates. `factory_bindings/atom-local/` maps Skills to executable Atom Skills. It does not own palette, typography, composition, or quality choices. The runtime records profile versions and hashes alongside the Run and its Stage, Skill, and Artifact evidence.

The motion contract, reusable Skills, CLI examples, and current renderer limits are documented in [Advanced motion Skills](advanced-motion-skills.md).

## Individual Skills: manual and diagnostic workflow

The remainder of this document describes the underlying `atom skill` commands. Use them to inspect, edit, repair, or test a specific production step. The Factory command is the normal route for a complete video.

## Prepare the Mac

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

Put `$HOME/.atom-media/bin` first in `PATH` while running `atom`. Connect to the Atom server before drafting. The newsletter text is sent to the selected Atom text model; do not submit content you cannot send to that node.

## 1. Choose a visual direction

Create mobile previews for the bundled profiles:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill style-preview --output-dir style-preview
open style-preview/cinematic-editorial/contact-sheet.png
open style-preview/data-newsroom/contact-sheet.png
open style-preview/cinematic-premium-v2/contact-sheet.png
```

Each profile defines its own licensed fonts, palette, type scale, safe area, graphic treatment, motion bounds, transition rules, and narration direction. `style-preview` runs locally and makes no inference request. Review the 360 × 640 scene samples, then pass the chosen style to `scene-compose`.

Choose `cinematic-premium-v2` when the video needs an image-led editorial treatment. The premium profile requires portrait assets, at least four layouts across the project, and a passing quality report. It does not turn a text-only storyboard into a premium video.

## 2. Draft the storyboard

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --newsletter newsletter.md \
  --source-url https://example.com/newsletter \
  --duration 45 \
  --pattern hook-story-cta \
  --style cinematic-editorial \
  --output-dir linkedin-project
```

Review `draft.json` and `storyboard.json` before production. The storyboard separates narration, on-screen text, source excerpts, visual purpose, visual mode, and optional image prompt. Exact quote checks only establish that text appears in the source; they do not prove that a claim is supported. Review claims, numbers, names, and units yourself.

```text
linkedin-project/
  source.md
  draft.json
  storyboard.json
  scene.json
  index.html
  manifest.json
  style-profile/       # selected profile, fonts, and licenses
```

## 3. Generate and approve selected stills

Only scenes explicitly marked `generated_image` are eligible. The image endpoint creates still images, at most five per command. It does not create video.

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets \
  --input-dir linkedin-project --generate-missing
open linkedin-project/asset-review.html
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets \
  --input-dir linkedin-project --mark-reviewed
```

`asset-plan.json` records each prompt, selected model, dimensions, file size, checksum, and generation time. The storyboard rebuild is blocked until these images are explicitly approved. Regeneration requires `--force --scene SCENE_ID` and does not overwrite supplied images.

Recompose after storyboard or image edits. Keep the same style profile:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --storyboard linkedin-project/storyboard.json \
  --pattern hook-story-cta --style cinematic-editorial \
  --output-dir linkedin-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-effects \
  --input-dir linkedin-project --recipe premium-newsletter
```

### Use the premium v2 asset and quality gate

For `cinematic-premium-v2`, the storyboard identifies every required asset with `asset_required: true`. The asset skill generates those scenes as portrait images at 1024 × 1536 pixels or larger. Do not change a required scene to typography to bypass a failed asset. Replace the prompt or select a supplied image instead.

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --newsletter newsletter.md \
  --source-url https://example.com/newsletter \
  --duration 45 \
  --pattern hook-story-cta \
  --style cinematic-premium-v2 \
  --output-dir premium-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets \
  --input-dir premium-project --generate-missing
open premium-project/asset-review.html
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets \
  --input-dir premium-project --mark-reviewed
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --storyboard premium-project/storyboard.json \
  --pattern hook-story-cta --style cinematic-premium-v2 \
  --output-dir premium-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-effects \
  --input-dir premium-project --recipe premium-v2
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-review \
  --input-dir premium-project
```

Inspect each generated image before approval. Reject an image when it has invented text, a logo, a poor portrait crop, or does not support the scene. `scene-review` writes `premium-project/review/premium-quality.json`. The report checks approved image assets, typography limits, layout variety, motion and transition variety, and quote-card limits.

## 4. Render, generate speech, and review

Render a silent master with software rendering and FFmpeg:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render \
  --input-dir linkedin-project --output silent-master.mp4
```

For a premium project, replace `linkedin-project` with `premium-project`. Homebrew installs the pinned HyperFrames runtime with Atom. For a source checkout, run `cd hyperframes && npm ci && npx hyperframes browser ensure`. `scene-render` checks the premium quality policy and lints the native HyperFrames project before rendering. It rejects missing approved portrait assets, too few layouts, repeated transitions, and quote cards used in place of imagery. Premium pre-render scene review uses `hyperframes snapshot` to capture midpoint frames from that same composition. Fix the storyboard or assets, recompose, run `scene-effects --recipe premium-v2`, and run `scene-review` again before rendering.

Generate narration from the approved narrative, or use a reviewed recording:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill voice-generate \
  --narrative linkedin-project/narrative.json --output voiceover.wav --language en
```

Mix narration into the silent master. Licensed music is optional:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill audio-mix \
  --input silent-master.mp4 --voice voiceover.wav \
  --music licensed-track.wav --output final.mp4
```

The default `strict` policy rejects narration more than 0.5 seconds away from the video duration. `--duration-policy fit` explicitly pads or trims it to fit. Music is mixed below the voice. The CLI measures loudness and peaks; it does not claim a platform loudness target.

Create captions from the final mixed audio so they match the spoken timing:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill audio-transcribe \
  --input final.mp4 --output captions.srt --language en
```

Generate scene samples and a review report, then validate the final file:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-review \
  --input-dir linkedin-project --video final.mp4
PATH="$HOME/.atom-media/bin:$PATH" atom skill video-validate --input final.mp4
PATH="$HOME/.atom-media/bin:$PATH" atom skill video-package \
  --input final.mp4 --review-dir linkedin-project/review \
  --output-dir distribution --human-reviewed
```

The review report separates deterministic checks from human judgment. It checks exact source excerpts, numeric-token presence, timing, bundled profile/font hashes, and registered assets. It samples each scene and transition into a contact sheet. Source string checks do not prove semantic support, and automated checks cannot decide whether the images, pacing, narration, or transitions feel editorially right. Inspect the contact sheet, audio, and full video before distribution.

`video-package` requires a passing scene report for that exact file and the explicit `--human-reviewed` confirmation. It writes a 1080 × 1920 poster by default. Optional `--alternate square`, `--alternate portrait`, or `--alternate landscape` create center-cropped versions; review each crop before publishing because automatic reframing can cut off important content.

## Local CPU check

`atom test cpu` renders a 30-second project with all local visual components. It does not use the Atom server or GPU endpoints. The output and report are saved under `atom-cpu-test/`.

Premium local video rendering and pre-render scene review require Node.js 22.19 or later, HyperFrames 0.10.15, GSAP 3.15.0, Chromium, FFmpeg, and ffprobe. Legacy Canvas rendering and review require Python Playwright, Chromium, FFmpeg, and ffprobe. The local utility commands do not require a connected Atom node. Newsletter drafting and generated stills do. Remote HyperFrames rendering is available through a paired Atom Server 0.4.35 or later when its HyperFrames service is ready. `remote.gpu` requires hardware WebGL; NVENC is selected independently when available. Rendered MP4s up to 256 MiB are returned to the CLI, and the server removes the artifact after the job.
