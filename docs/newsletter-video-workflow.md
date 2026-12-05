# Create a LinkedIn video from a newsletter

Atom turns a reviewed newsletter into a short vertical video project. Newsletter drafting and optional still-image generation use the connected Atom node. Scene composition, motion, transitions, rendering, audio mixing, and review run on the Mac CPU. This workflow does not call the GPU video endpoint.

## Standard workflow: `atom factory`

Use the Brand Factory to create and approve a portable Brand Profile once. It records palette roles, typefaces, assets, voice guidance, image direction, and source hashes. Palette can come from explicit roles in the brief or deterministic sampling from artwork. Review the candidate and its contrast check before approval. The Factory does not assign the profile to a newsletter or production Line.

```bash
atom factory run brand identity-to-profile \
  --brand-source brand-source \
  --brand-brief brand-source/brand-brief.json
atom factory approve-brand-profile PATH_TO_CANDIDATE
```

The Media Factory consumes that approved profile with independent composition, format, and quality inputs. It resolves them before any creative Skill runs and stores `resolved-media-profile.json` in the Run. `premium` means the output must pass premium quality checks. It does not bundle brand styling with one production workflow.

Media Run outputs are stored outside the Factory definition tree. By default, Runs go to Atom's application support directory. Pass `--output-dir` to use a separate execution root; Atom creates one unique subfolder per Run. Pass that same directory to `status`, `approve-assets`, `approve-release`, and `resume` so they reopen the Run in the right place.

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
atom factory doctor \
  --brand-profile PATH_TO_APPROVED_BRAND_PROFILE \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium

atom factory run media newsletter-to-video \
  --newsletter newsletter.md \
  --brand-profile PATH_TO_APPROVED_BRAND_PROFILE \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium \
  --output-dir /tmp/atom-media-run
```

Review the generated assets before approving them. Then resume the Run. Review the final video, audio, captions, and thumbnail before you approve the release. Atom creates the delivery package after approval.

Use the returned Run ID to inspect and advance the work:

```bash
atom factory status RUN_ID --output-dir /tmp/atom-media-run
atom factory approve-assets RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
atom factory approve-release RUN_ID --output-dir /tmp/atom-media-run
atom factory resume RUN_ID --output-dir /tmp/atom-media-run
```

Open the `newsletter-to-video/` folder inside that Run to follow the production in order. Each numbered Stage has `input/`, `output/`, and `evidence/`; its `artifact.json` shows the type, checksum, validation state, and producing Stage. The `motion.design` Stage composes nine CPU motion Skills into `motion-plan.json` and emits a new compiled `timeline` Artifact. HyperFrames renders the scene project, then `motion.evaluate` writes `motion-evaluation.json` and a contact sheet before audio mixing.

The folder includes `trace.json`, exported as OTLP/JSON OpenTelemetry. It contains a parent span per Run, a span per Stage attempt, and child spans for each Atom Skill invocation, with timing, status, response preview, and Artifact references. This trace can be loaded into an OpenTelemetry-compatible viewer; the linked Stage Artifacts remain available for human and agent review.

```text
RUN_ID/
  newsletter-to-video/
    01-profile.resolve/{input,output,evidence}/
    02-content.extract/{input,output,evidence}/
    03-video.blueprint.design/{input,output,evidence}/
    08-motion.design/{input,output,evidence}/
    11-motion.evaluate/{input,output,evidence}/
    ...
    trace.json
    README.md
```

The old `--profile cinematic-editorial`, `--profile data-newsroom`, and `--profile cinematic-premium-v2` flags remain as migration aliases. New runs should choose `--composition`, `--format`, and `--quality` separately.

Each profile selector accepts either an installed catalog ID or a path to a JSON profile with an `id` and `version`. This lets teams introduce their own compatible compositions, output formats, and quality policies without editing the Line or Atom binding. The current renderer supports 1080 × 1920 at 30 fps and the scene patterns and effect recipes shipped with Atom.

The local definition tree is part of this repository. `factories/brand/` defines the Brand Factory. `factories/media/` defines Media production. Each Stage declares Artifact inputs and outputs, Skills, dependencies, and approval gates. `factory_bindings/atom-local/` maps Skills to executable Atom Skills. It does not own palette, typography, composition, or quality choices. The runtime records profile versions and hashes alongside the Run and its Stage, Skill, and Artifact evidence.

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

Premium local video rendering and pre-render scene review require Node.js 22.19 or later, HyperFrames 0.10.15, GSAP 3.15.0, Chromium, FFmpeg, and ffprobe. Legacy Canvas rendering and review require Python Playwright, Chromium, FFmpeg, and ffprobe. The local utility commands do not require a connected Atom node. Newsletter drafting and generated stills do. Remote HyperFrames rendering is available through a paired Atom Server 0.4.34 or later when its HyperFrames service is ready. `remote.gpu` requires hardware WebGL; NVENC is selected independently when available. The rendered MP4 is returned to the CLI, and the server does not retain the artifact.
