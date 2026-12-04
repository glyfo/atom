# Create a LinkedIn video from a newsletter

Atom turns a reviewed newsletter into a short vertical video project. Newsletter drafting and optional still-image generation use the connected Atom node. Scene composition, motion, transitions, rendering, audio mixing, and review run on the Mac CPU. This workflow does not call the GPU video endpoint.

## Standard workflow: `atom factory`

Use `atom factory` for a complete, traceable production Run. It reads the `media/newsletter-to-video` Line bundled in Atom, manages intermediate Artifacts, runs Atom Skills in process, and pauses at the asset-review and release-review gates.

Check the local definition and the environment:

```bash
atom factory doctor --profile cinematic-premium-v2
```

Start a premium Run:

```bash
atom factory run media/newsletter-to-video \
  --newsletter newsletter.md \
  --brand-profile brand.json \
  --profile cinematic-premium-v2
```

Review the generated assets before approving them. Then resume the Run. Review the final video, audio, captions, and thumbnail before you approve the release. Atom creates the delivery package after approval.

Use the returned Run ID to inspect and advance the work:

```bash
atom factory status RUN_ID
atom factory approve-assets RUN_ID
atom factory resume RUN_ID
atom factory approve-release RUN_ID
atom factory resume RUN_ID
```

`cinematic-premium-v2` is a production profile consumed by the one `newsletter-to-video` Line. It requires portrait assets, varied layouts, and a passing quality report. It does not create a second workflow.

The local definition tree is part of this repository. `factories/media/factory.yaml` owns the Factory. Its Line selects the active Stages. Each Stage declares the Artifact inputs and outputs, Factory Skills, dependencies, and any approval gate. `artifacts/` defines the Artifact contracts. `factory_bindings/atom-local/` maps Factory Skills to executable Atom Skills. The runtime records Run, Stage attempt, Skill attempt, and Artifact evidence under the local Factory run directory.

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

For a premium v2 project, replace `linkedin-project` with `premium-project`. Run `npm ci` in Atom's `remotion/` directory before the first render. `scene-render` reads the premium quality policy before it starts Remotion. It rejects a project that has missing approved portrait assets, too few layouts, repeated transitions, or a quote card used as a fallback for missing imagery. Premium scene review renders midpoint stills through Remotion. It does not require Python Playwright. Fix the storyboard or assets, recompose, run `scene-effects --recipe premium-v2`, and run `scene-review` again before rendering.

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

Premium video rendering requires Node, the project-local Remotion dependencies, Chromium, FFmpeg, and ffprobe. Legacy Canvas rendering requires Python Playwright, Chromium, FFmpeg, and ffprobe. The local utility commands do not require a connected Atom node. Newsletter drafting and generated stills do.
