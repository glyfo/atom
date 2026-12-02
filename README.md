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
| Text-to-video | Wan 2.1 T2V 1.3B | `atom video` |
| Image-to-video | Wan 2.1 VACE 1.3B Q4_K_M | `atom video "..." --input-image frame.png` |
| Newsletter to scene project | Atom text + local composition | `atom skill scene-compose --newsletter newsletter.md --output-dir linkedin-project` |
| Kinetic type | Local CPU composition | `atom skill kinetic-type --input-dir linkedin-project --entrance rise --emphasis underline` |
| Image parallax | Local CPU composition | `atom skill image-parallax --input-dir linkedin-project --scene scene-1 --background assets/bg.png --foreground assets/fg.png` |
| Statistic callout | Local CPU composition | `atom skill stat-callout --input-dir linkedin-project --scene scene-1 --value "42%" --label "growth"` |
| Brand motion kit | Local CPU composition | `atom skill brand-motion-kit --input-dir linkedin-project --accent "#ed7254"` |
| Editorial pacing | Local CPU composition | `atom skill editorial-pacing --input-dir linkedin-project --tempo balanced` |
| Scene effects and recipes | Local CPU composition | `atom skill scene-effects --input-dir linkedin-project --recipe newsletter-editorial` |
| Scene project to LinkedIn MP4 | Chromium + FFmpeg on Mac CPU | `atom skill scene-render --input-dir linkedin-project --output linkedin-video.mp4` |
| Image pan and zoom | Local FFmpeg | `atom skill image-to-motion --input image.png` |
| Script to captions | Local Python | `atom skill script-to-captions --input cues.json --output captions.srt` |
| Audio inspect | Local FFmpeg | `atom skill audio-inspect --input voiceover.wav` |
| Video validate | Local FFmpeg | `atom skill video-validate --input scene.mp4` |
| LinkedIn render plan | Local Python | `atom skill linkedin-render-plan --input scenes.json --output render-plan.json` |

A Skill receives an input and returns an output. A Skill can run on the Windows GPU node or the Mac. `prompt-to-image` creates a PNG on the Windows GPU node. `atom video --input-image` sends a PNG or JPEG to the Windows node and uses Wan VACE to generate a conditioned video. The local `image-to-motion` command applies a deterministic FFmpeg pan-and-zoom effect. It does not use a video model. Use `atom skill list` to see local Skills. Connect first to include the Windows inference Skills.

`scene-compose` turns newsletter text into an editable storyboard and a scene project. Newsletter drafting uses Atom's connected text service. The five base Skills edit titles, image layers, metric callouts, brand colors, and entrance pacing on the Mac. `scene-effects` combines them with a named recipe or an effects JSON file. `scene-render` creates a 1080 × 1920, 30 fps MP4 with Chromium and FFmpeg. See [Create a LinkedIn video from a newsletter](docs/newsletter-video-workflow.md) for setup and review steps.

`script-to-captions`, `linkedin-render-plan`, `audio-inspect`, and `video-validate` run on the Mac. `script-to-captions` reads a JSON object with a `cues` array. Each cue has `start_seconds`, `end_seconds`, and `text`. `linkedin-render-plan` reads a `scenes` array. Each scene has `video` and `duration_seconds`. It writes a 1080 × 1920 plan at 30 fps with safe areas. `image-to-motion`, `audio-inspect`, `video-validate`, and `scene-render` require FFmpeg. Install it with `brew install ffmpeg`.

## Create a LinkedIn video from a newsletter

Install the local render runtime once on the Mac:

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

Put the virtual environment first in `PATH` when running `atom` so the CLI can use its Playwright package:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --newsletter newsletter.md --source-url https://example.com/newsletter --duration 45 --output-dir linkedin-project
```

Review and edit `linkedin-project/storyboard.json`. To rebuild the scene project from your edits, run:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --storyboard linkedin-project/storyboard.json --pattern hook-story-cta --output-dir linkedin-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render --input-dir linkedin-project --output linkedin-video.mp4
```

The first command needs a connected Atom text service. Storyboard editing and rendering work without a node connection. Review the storyboard before rendering. The render uses CPU and takes about as long as the video duration, plus encoding time. The project keeps the source newsletter, generated draft and response, editable storyboard, scene HTML, and a manifest with hashes and timings. Phase 1 uses supplied images and text or shape layouts. It does not generate narration or new images and video.

## Requirements

- A Windows node with Python 3.10 or later and an NVIDIA GPU.
- A Mac with Homebrew for the client.
- A private network. Do not expose port `9077` to the public internet.

The VACE video profile adds about 1.5 GB of model files. Video generation uses CPU weight offload when needed, which can increase render time.

## Install the Windows server

Run this command on the Windows node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
```

Run the same command once to install, update, or repair Atom. It preserves the node identity, network settings, and downloaded models in `%LOCALAPPDATA%\Atom`.

The installer replaces the server with the current release and preserves the node identity and downloaded files. When it finishes, run the `atom start` command it prints. Atom downloads or verifies every required model profile, runtime, and CUDA DLL, including both Wan video profiles. Do not copy DLLs manually. `atom start` prints the Windows IP and a pairing code.

## Update an existing node once

Run the Windows installer once, then run its printed `atom start` command. On the Mac, update the CLI and run one end-to-end check:

```bash
brew update && brew upgrade glyfo/atom/atom
atom test all --runs 1
```

The test waits for setup, checks all seven inference paths before it starts, then records text-to-video and image-to-video separately. An existing client does not need to pair again. For a new Mac, run `atom connect` with the IP and code from `atom start`.

## Install the Mac client

Install or update the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom). Run these commands on the Mac:

```bash
brew tap glyfo/atom
brew upgrade glyfo/atom/atom
atom connect
```

For a new client, replace `brew upgrade` with `brew install glyfo/atom/atom`.

Enter the Windows IP and pairing code from `atom start`. `atom connect` verifies the network connection and authorization.

The current release tags are `cli-v0.5.30` and `server-v0.4.24`. The Mac client and Windows server have separate version numbers and release tags. Run `atom --version` on each machine to see the installed package version. Updating the Homebrew client does not update the Windows server.

## Test Skills

Run the CPU-only media check without connecting to an Atom server:

```bash
atom test cpu
```

It applies all five media components, renders and validates a 30-second, 1080 × 1920 MP4, and writes the video, scene project, and `report.json` under `atom-cpu-test/`. It uses local Chromium and FFmpeg. It does not call inference models or require a GPU.

To test the Windows node's inference services, connect to the node and run:

```bash
atom test all --runs 3
```

`atom test all` checks readiness before inference, then tests seven paths: text, code, decision, extraction, image, text-to-video, and image-to-video. It reports each result and time, and saves `image.png`, `video-text.webm`, and `video-image.webm` under `atom-skills-test/run-1/` through `run-3/`. The default test uses small workloads. Use `--runs 1` for one end-to-end pass.

It also writes `manifest.json` and an OTLP JSON trace for automated review. See [Review test results](docs/test-traces.md).

To measure representative image and video workloads, run:

```bash
atom test all --profile benchmark --runs 1
```

The benchmark uses each run's generated image as the input frame for image-to-video. Both text-to-video and image-to-video run on every profile. To supply your own image, generate or choose a PNG or JPEG and run:

```bash
atom video "The climber steps forward as snow blows across the ridge" --input-image frame.png --output clip.webm
```

The input image must be 12 MB or smaller. The GPU node downloads the VACE model on `atom start` before the first request can run.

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
