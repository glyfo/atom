# Create a LinkedIn video from a newsletter

This workflow converts a newsletter into a short vertical video. Atom drafts an editable script and storyboard. You review the draft, compose it with a reusable scene pattern, and render the MP4 on the Mac.

## Prepare the Mac

Install FFmpeg, Playwright, and its Chromium browser once:

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

Put `$HOME/.atom-media/bin` first in `PATH` while running `atom`. The CLI then uses the Python environment that contains Playwright.

Connect the Mac to the Windows Atom server before drafting from newsletter text. Atom sends the newsletter to the configured text model. Keep this in mind when the newsletter contains private or customer data.

## Draft and review a storyboard

Save the newsletter as Markdown or plain text. Run `scene-compose`:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --newsletter newsletter.md \
  --source-url https://example.com/newsletter \
  --duration 45 \
  --pattern hook-story-cta \
  --output-dir linkedin-project
```

The command creates:

```text
linkedin-project/
  source.md
  draft.json
  storyboard.json
  scene.json
  index.html
  manifest.json
```

`draft.json` records the prompt, raw model response, token usage when reported, and validated storyboard. `storyboard.json` is the editable review copy. Each factual scene must cite an exact excerpt from the newsletter. Atom checks that each excerpt appears in the source. This check does not prove that the excerpt supports the claim, so review the script before rendering.

The first patterns are `hook-story-cta` and `insight-breakdown-cta`. They structure a hook, three to five content scenes, and a closing call to action. To add a supplied image, place it under `linkedin-project/` and set that scene's `image_path` to the relative path in `storyboard.json`.

After editing the storyboard, rebuild the scene files:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose \
  --storyboard linkedin-project/storyboard.json \
  --pattern hook-story-cta \
  --output-dir linkedin-project
```

The rebuild preserves `source.md`, `draft.json`, and the edited storyboard. It updates the generated scene files and manifest.

## Add a visual recipe

Apply reusable CPU-rendered effects to the project before rendering:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-effects --input-dir linkedin-project --recipe newsletter-editorial
```

For a video centered on data, add `metric` objects to the relevant content scenes in `storyboard.json`, rebuild the project, then apply `data-story`. For individual choices, pass an `atom.media-effects/v1` configuration with `--effects effects.json`. Components include title entrances, metric callouts, project colors, pacing, and parallax using supplied aligned foreground and background layers. See [the scene format reference](media-scenes.md#composable-effects) for the schema and limits.

To validate the local CPU renderer without contacting the Atom server, run `atom test cpu`. It renders a 30-second sample using all fifteen media components and saves the MP4, scene project, and capture report under `atom-cpu-test/`.

## Render and review the video

Render the project to H.264 MP4:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render \
  --input-dir linkedin-project \
  --output linkedin-video.mp4
```

The renderer creates a 1080 × 1920 video at 30 fps. Chromium draws the scenes with software rendering. FFmpeg encodes the MP4. Rendering takes at least as long as the video duration, followed by encoding time.

Review the MP4 on a phone-sized screen. Check that the hook is clear, the text fits within safe margins, each scene carries one point, the pace fits the narration, and the closing call to action is visible. The renderer creates silent video. It does not write captions, generate narration, make new images, or publish to LinkedIn.

`manifest.json` records the newsletter and storyboard hashes, scene pattern, render settings, tool versions, elapsed time, output dimensions, frame count, file size, and SHA-256. `draft.json` preserves the source prompt and model response for later review.

## Use an existing storyboard offline

If you already have a reviewed storyboard and `source.md`, `scene-compose` and `scene-render` do not need a connected Atom server. Newsletter drafting does require a connected server.

Check local requirements with `atom skill list`. The render Skill needs Python Playwright, Playwright's Chromium browser, FFmpeg, and ffprobe. Install the two FFmpeg tools with `brew install ffmpeg`.
