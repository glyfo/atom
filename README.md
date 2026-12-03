# Atom

Atom is local inference infrastructure for an AI factory. It runs models on a Windows GPU node and delivers private inference services to clients on a private network. Start with a personal node. Grow it into a shared service with clear ownership for models, runtime, and access.

Atom has two packages: `atom-server` runs on Windows, and `atom-cli` runs on macOS.

The Windows node owns model downloads, runtimes, and CUDA dependencies. Macs connect to Atom on port `9077` with a bearer token. llama.cpp and stable-diffusion.cpp stay inside the Windows node.

## Skills

| Skill | Runtime | Command |
| --- | --- | --- |
| Text generation | Liquid LFM3-1.7B | `atom text` |
| Code generation | Liquid LFM3-1.7B | `atom code` |
| Decisions | Liquid d1-3B | `atom decide` |
| Extraction | NuExtract 2.0 | `atom extract` |
| Prompt to image | Z-Image-Turbo | `atom skill prompt-to-image --prompt "..."` |
| Newsletter to scene project | Atom text + local composition | `atom skill scene-compose --newsletter newsletter.md --output-dir linkedin-project` |
| Visual style previews | Local CPU; bundled fonts | `atom skill style-preview --output-dir style-preview` |
| Per-scene still images | Optional Windows GPU image endpoint | `atom skill scene-assets --input-dir linkedin-project --generate-missing` |
| Kinetic type | Local CPU composition | `atom skill kinetic-type --input-dir linkedin-project --entrance rise --emphasis underline` |
| Image parallax | Local CPU composition | `atom skill image-parallax --input-dir linkedin-project --scene scene-1 --background assets/bg.png --foreground assets/fg.png` |
| Statistic callout | Local CPU composition | `atom skill stat-callout --input-dir linkedin-project --scene scene-1 --value "42%" --label "growth"` |
| Brand motion kit | Local CPU composition | `atom skill brand-motion-kit --input-dir linkedin-project --accent "#ed7254"` |
| Editorial pacing | Local CPU composition | `atom skill editorial-pacing --input-dir linkedin-project --tempo balanced` |
| Lower third | Local CPU composition | `atom skill lower-third --input-dir linkedin-project --scene scene-1 --label "Research desk" --detail "March 2026"` |
| Source quote card | Local CPU composition | `atom skill quote-card --input-dir linkedin-project --scene scene-1 --quote "Exact quote from this scene's source"` |
| Kinetic captions | Local CPU composition | `atom skill kinetic-captions --input-dir linkedin-project --scene scene-1 --cues cues.json` |
| Number counter | Local CPU composition | `atom skill number-counter --input-dir linkedin-project --scene scene-1 --value 42 --suffix "%" --label "Year-over-year change"` |
| Bar chart | Local CPU composition | `atom skill bar-chart --input-dir linkedin-project --scene scene-1 --title "Quarterly results" --data bars.json` |
| Line chart | Local CPU composition | `atom skill line-chart --input-dir linkedin-project --scene scene-1 --title "Monthly trend" --data series.json` |
| Flow diagram | Local CPU composition | `atom skill flow-diagram --input-dir linkedin-project --scene scene-1 --steps '["Read","Review","Publish"]'` |
| Section label | Local CPU composition | `atom skill section-label --input-dir linkedin-project --scene scene-1 --text "THE TAKEAWAY"` |
| Image treatment | Local CPU composition | `atom skill image-treatment --input-dir linkedin-project --scene scene-1 --style cinematic` |
| Scene transition | Local CPU composition | `atom skill scene-transition --input-dir linkedin-project --scene scene-1 --mode fade` |
| Scene effects and recipes | Local CPU composition | `atom skill scene-effects --input-dir linkedin-project --recipe newsletter-editorial` |
| Scene project to LinkedIn MP4 | Chromium + FFmpeg on Mac CPU | `atom skill scene-render --input-dir linkedin-project --output linkedin-video.mp4` |
| Scene review and source checks | Local CPU | `atom skill scene-review --input-dir linkedin-project --video linkedin-video.mp4` |
| Poster and optional aspect variants | Local FFmpeg CPU | `atom skill video-package --input final.mp4 --review-dir linkedin-project/review --human-reviewed` |
| Image pan and zoom | Local FFmpeg | `atom skill image-to-motion --input image.png` |
| Script to captions | Local Python | `atom skill script-to-captions --input cues.json --output captions.srt` |
| Audio inspect | Local FFmpeg | `atom skill audio-inspect --input voiceover.wav` |
| Voiceover and music mix | Local FFmpeg CPU | `atom skill audio-mix --input linkedin-video.mp4 --voice voiceover.wav --output final.mp4` |
| Video validate | Local FFmpeg | `atom skill video-validate --input scene.mp4` |
| LinkedIn render plan | Local Python | `atom skill linkedin-render-plan --input scenes.json --output render-plan.json` |

A Skill receives an input and returns an output. A Skill can run on the Windows GPU node or the Mac. `prompt-to-image` creates a PNG on the Windows GPU node. GPU video generation is deferred because this node cannot currently support it reliably; it is excluded from `atom test all` and the connected Skill list. Local CPU video composition remains available through `scene-render` and `image-to-motion`. Use `atom skill list` to see available Skills.

`scene-compose` turns newsletter text into an editable source-linked storyboard. First run `style-preview` and choose one of two versioned profiles, `cinematic-editorial` or `data-newsroom`; fonts, palette, safe areas, type scale, and motion limits are bundled with each project. `scene-assets` can generate still images only for scenes explicitly marked `generated_image`. It uses the Windows image endpoint and never requests GPU video. Review `asset-review.html`, mark the images approved, then recompose. Sixteen reusable composition effects run on the Mac CPU. `scene-render` creates a silent 1080 × 1920, 30 fps MP4. `audio-mix` adds a supplied voice recording and optional user-owned music. `scene-review` checks exact source strings, numeric-token presence, profile hashes, assets, and timing, then writes screenshots and a review report. Those checks do not establish semantic support or aesthetic quality; a person still reviews the images, story, narration, and sound. See [Create a LinkedIn video from a newsletter](docs/newsletter-video-workflow.md) for the workflow.

`script-to-captions`, `linkedin-render-plan`, `audio-inspect`, and `video-validate` run on the Mac. `script-to-captions` reads a JSON object with a `cues` array. Each cue has `start_seconds`, `end_seconds`, and `text`. `linkedin-render-plan` reads a `scenes` array. Each scene has `video` and `duration_seconds`. It writes a 1080 × 1920 plan at 30 fps with safe areas. `image-to-motion`, `audio-inspect`, `video-validate`, and `scene-render` require FFmpeg. Install it with `brew install ffmpeg`.

## Create a LinkedIn video from a newsletter

Install the local render runtime once on the Mac:

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

Put the virtual environment first in `PATH` when running `atom` so the CLI can use its Playwright package. Create and review both style boards before choosing a profile:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill style-preview --output-dir style-preview
open style-preview/cinematic-editorial/contact-sheet.png
open style-preview/data-newsroom/contact-sheet.png
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --newsletter newsletter.md --source-url https://example.com/newsletter --duration 45 --style cinematic-editorial --output-dir linkedin-project
```

Review `linkedin-project/storyboard.json`. It assigns each scene a visual mode, visual direction, and, for generated stills, a text-free image prompt. Generate optional images, inspect them, and approve them before recomposing:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets --input-dir linkedin-project --generate-missing
open linkedin-project/asset-review.html
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets --input-dir linkedin-project --mark-reviewed
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --storyboard linkedin-project/storyboard.json --pattern hook-story-cta --style cinematic-editorial --output-dir linkedin-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-effects --input-dir linkedin-project --recipe premium-newsletter
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render --input-dir linkedin-project --output linkedin-video.mp4
PATH="$HOME/.atom-media/bin:$PATH" atom skill audio-mix --input linkedin-video.mp4 --voice voiceover.wav --music licensed-track.wav --output final.mp4
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-review --input-dir linkedin-project --video final.mp4
PATH="$HOME/.atom-media/bin:$PATH" atom skill video-validate --input final.mp4
```

Newsletter drafting and still-image generation need a connected Atom server. Local style previews, storyboard edits, effects, rendering, audio mix, and review run on the Mac CPU. Voiceover and music are supplied by the user; the client does not bundle TTS voices or music. `scene-review` marks deterministic source checks separately from human aesthetic review.

## Requirements

- A Windows node with Python 3.10 or later and an NVIDIA GPU.
- A Mac with Homebrew for the client.
- A private network. Do not expose port `9077` to the public internet.

## Install the Windows server

Run this command on the Windows node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
```

Run the same command once to install, update, or repair Atom. It preserves the node identity, network settings, and downloaded models in `%LOCALAPPDATA%\Atom`.

The installer replaces the server with the current release and preserves the node identity and downloaded files. When it finishes, run the `atom start` command it prints. Atom downloads or verifies the configured models, runtime, and required CUDA files. GPU video is outside the node’s validated capacity. Do not copy DLLs manually. `atom start` prints the Windows IP and a pairing code.

## Update an existing node once

Run the Windows installer once, then run its printed `atom start` command. On the Mac, update the CLI and run one end-to-end check:

```bash
brew update && brew upgrade glyfo/atom/atom
atom test all --runs 1
```

The test waits for setup, checks five inference paths before it starts, and does not request GPU video. An existing client does not need to pair again. For a new Mac, run `atom connect` with the IP and code from `atom start`.

## Install the Mac client

Install or update the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom). Run these commands on the Mac:

```bash
brew tap glyfo/atom
brew upgrade glyfo/atom/atom
atom connect
```

For a new client, replace `brew upgrade` with `brew install glyfo/atom/atom`.

Enter the Windows IP and pairing code from `atom start`. `atom connect` verifies the network connection and authorization.

The current release tags are `cli-v0.5.34` and `server-v0.4.24`. The Mac client and Windows server have separate version numbers and release tags. Run `atom --version` on each machine to see the installed package version. Updating the Homebrew client does not update the Windows server.

## Test Skills

Run the CPU-only media check without connecting to an Atom server:

```bash
atom test cpu
```

It applies all sixteen media components, renders and validates a 30-second, 1080 × 1920 MP4, and writes the video, scene project, and `report.json` under `atom-cpu-test/`. It uses local Chromium and FFmpeg. It does not call inference models or require a GPU.

To test the Windows node's inference services, connect to the node and run:

```bash
atom test all --runs 3
```

`atom test all` tests five inference paths: text, code, decision, extraction, and image. It does not request GPU video generation. Each run saves `image.png` under `atom-skills-test/run-N/`; the command also writes `manifest.json` and an OTLP JSON trace for review. The default profile uses small workloads. Use `--runs 1` for a single pass.

```bash
atom test all --profile benchmark --runs 3
```

The benchmark generates one 1024 × 576 image at 12 steps per run and measures the four text paths. GPU video is excluded from node tests until this node can support it reliably. Local CPU video rendering remains available through `atom test cpu` and `atom skill scene-render`.

See [Review test results](docs/test-traces.md) for the trace and manifest format.

To validate both Skills as one content pipeline, run this one-shot Skill test. It generates one remote image, renders one local MP4, and writes a manifest under the selected directory.

```bash
atom test prompt-to-motion --runs 1
```

## Status and logs

```bash
atom status
atom status --details
atom logs
```

`atom status --details` reports the server status, system, models, and Skill status. `atom logs` retrieves recent server logs.


## Troubleshoot

If a Skill test fails, run this command on the Mac:

```bash
atom logs
```

`atom logs` retrieves the recent Windows bootstrap, text, image, and Atom logs through the authenticated connection.

## License

Atom source code uses the [Apache License 2.0](LICENSE). [NOTICE](NOTICE) identifies GLYFO LABS LLC as the copyright holder.

- LFM3-1.7B and d1-3B use the Liquid LFM Open License. Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI.
- NuExtract 2.0 uses MIT.
- Z-Image-Turbo and Wan 2.1 use Apache-2.0.

## Resources

[Organizing Intelligence](https://storage.googleapis.com/deepmind-media/papers/organizing-intelligence.pdf) is a useful reference for building intelligence organizations.
