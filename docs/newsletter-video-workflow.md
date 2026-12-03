# Create a LinkedIn video from a newsletter

Atom turns a reviewed newsletter into a short vertical video project. Newsletter drafting and optional still-image generation use the connected Atom node. Scene composition, motion, transitions, rendering, audio mixing, and review run on the Mac CPU. This workflow does not call the GPU video endpoint.

## Prepare the Mac

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

Put `$HOME/.atom-media/bin` first in `PATH` while running `atom`. Connect to the Atom server before drafting. The newsletter text is sent to the selected Atom text model; do not submit content you cannot send to that node.

## 1. Choose a visual direction

Create mobile previews for both bundled profiles:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill style-preview --output-dir style-preview
open style-preview/cinematic-editorial/contact-sheet.png
open style-preview/data-newsroom/contact-sheet.png
```

Each profile defines its own licensed fonts, palette, type scale, safe area, graphic treatment, motion bounds, transition rules, and narration direction. `style-preview` runs locally and makes no inference request. Review the 360 × 640 scene samples, then pass the chosen style to `scene-compose`.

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

## 4. Render, add recorded audio, and review

Render a silent master with software rendering and FFmpeg:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render \
  --input-dir linkedin-project --output silent-master.mp4
```

Add a recorded voiceover and optional user-supplied music:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill audio-mix \
  --input silent-master.mp4 --voice voiceover.wav \
  --music licensed-track.wav --output final.mp4
```

The default `strict` policy rejects narration more than 0.5 seconds away from the video duration. `--duration-policy fit` explicitly pads or trims the narration to fit. Music is optional, user-supplied, and mixed below the voice. The CLI measures loudness and peaks; it does not claim a platform loudness target or synthesize a voice.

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

The video render requires Playwright, Chromium, FFmpeg, and ffprobe. The local utility commands do not require a connected Atom node. Newsletter drafting and generated stills do.
