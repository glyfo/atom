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
| GPU image motion | Windows RTX via Chromium WebGL2/ANGLE; returns a reusable PNG frame sequence | `atom skill motion-image --input image.png --output-dir motion-frames` |
| Motion timeline Skills | Windows CPU; validated and run by Atom Server | `atom skill motion-typography --input-dir linkedin-project` |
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
| Scene project to LinkedIn MP4 | HyperFrames + FFmpeg for premium; Chromium Canvas for legacy | `atom skill scene-render --input-dir linkedin-project --output linkedin-video.mp4` |
| Scene review and source checks | HyperFrames stills for premium; local Canvas for legacy | `atom skill scene-review --input-dir linkedin-project --video linkedin-video.mp4` |
| Poster and optional aspect variants | Local FFmpeg CPU | `atom skill video-package --input final.mp4 --review-dir linkedin-project/review --human-reviewed` |
| Image pan and zoom | Local FFmpeg | `atom skill image-to-motion --input image.png` |
| Script to captions | Local Python | `atom skill script-to-captions --input cues.json --output captions.srt` |
| Audio inspect | Local FFmpeg | `atom skill audio-inspect --input voiceover.wav` |
| Voice generation and transcription | Kokoro and Whisper, local Mac CPU | `atom voice install` |
| Timed speech captions | Local Whisper model | `atom skill audio-transcribe --input voiceover.wav --output captions.srt --language es` |
| Voiceover and music mix | Local FFmpeg CPU | `atom skill audio-mix --input linkedin-video.mp4 --voice voiceover.wav --output final.mp4` |
| Video validate | Local FFmpeg | `atom skill video-validate --input scene.mp4` |
| LinkedIn render plan | Local Python | `atom skill linkedin-render-plan --input scenes.json --output render-plan.json` |

A Skill receives an input and returns an output. Server Skills run on the Windows node; local Skills run on the Mac. `prompt-to-image` uses CUDA through stable-diffusion.cpp. `motion-image` renders a deterministic frame sequence with Chromium WebGL2/ANGLE on the Windows GPU and reports the renderer in its manifest. It does not generate or encode video. GPU video generation remains deferred. Use `atom skill list` to see each Skill's execution location.

`scene-compose` turns newsletter text into an editable, source-linked storyboard. In a Factory Run, the selected Brand Profile, composition, format, and quality inputs are resolved before composition starts. The brand controls palette, typography, voice, and image direction; composition selects scene order, graphics, effects, and motion; format sets channel, canvas, safe areas, text limits, and target duration; quality sets measurable acceptance checks. A profile is reusable across compatible Lines. The current renderer supports vertical 1080 × 1920 at 30 fps. Premium runs use the pinned HyperFrames renderer and must pass the selected quality checks. Still images are generated only for scenes marked `generated_image`; they use the connected Windows image endpoint and never request GPU video. The Media Factory pauses for image review and final release approval. See [Create channel videos from a newsletter](docs/newsletter-video-workflow.md) for the workflow and [HyperFrames in Atom](docs/hyperframes.md) for runtime and compatibility details.

`script-to-captions`, `linkedin-render-plan`, `audio-inspect`, and `video-validate` run on the Mac. `script-to-captions` reads a JSON object with a `cues` array. Each cue has `start_seconds`, `end_seconds`, and `text`. `linkedin-render-plan` reads a `scenes` array. Each scene has `video` and `duration_seconds`. It writes a 1080 × 1920 plan at 30 fps with safe areas. `image-to-motion`, `audio-inspect`, `video-validate`, and `scene-render` require FFmpeg. Install it with `brew install ffmpeg`.

## Factory runs

The Brand Factory turns supplied identity materials into a versioned candidate. Review it and approve it once. The approved Brand Profile can then be reused by any Media Factory Line.

`brand-brief.json` declares the brand name, typefaces, voice, and image direction. Palette roles may be provided directly or sampled deterministically from SVG/CSS artwork (and raster artwork when Pillow is installed). Put logos, font files, and other approved brand assets in the source directory. Include a `.license` sidecar for each font file, or declare its license in the brief. Review the candidate’s extracted colors and contrast report before approval.

```json
{
  "brand": {"id": "acme", "name": "Acme", "version": "1.0.0"},
  "palette": {"background": "#10131E", "foreground": "#F7F0E4", "accent": "#FF7757"},
  "typography": {"sans": {"family": "Acme Sans", "file": "fonts/acme-sans.ttf", "license": "OFL-1.1"}},
  "voice": {"tone": "clear and confident", "pace_wpm": 145},
  "imagery": {"style": "editorial", "constraints": ["no invented logos"]}
}
```

```bash
atom factory run brand identity-to-profile \
  --brand-source brand-source \
  --brand-brief brand-source/brand-brief.json
```

Review the candidate JSON and its copied assets. Then approve the candidate path printed by the command:

```bash
atom factory approve-brand-profile PATH_TO_CANDIDATE
```

The Media Factory selects brand identity, composition, output format, and quality as independent inputs. `premium` sets acceptance checks. It does not choose a color palette, font, or scene layout.

Use `newsletter-to-storyboard` to create only the source-grounded narrative and editable storyboard from the same inputs. This Line can be used to review the creative plan before choosing a rendering workflow.

List the installed shared options with `atom factory profiles`. Each selector accepts a catalog ID or a JSON profile path, so a team can add its own composition, format, or quality contract without editing the Factory Line or Atom binding. Composition profiles must choose a scene pattern and effects recipe supported by the installed renderer. The format profile sets the target duration; the Line's 35-second duration remains the fallback for older format profiles.

To keep one execution isolated from the definition repository and other Runs, create a dedicated output root. Atom creates a unique Run-ID folder inside it. The default remains Atom's application support directory.

```bash
OUTPUT_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/atom-media-factory.XXXXXX")"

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
  --deliverables examples/media-factory-smoke/deliverables.json \
  --output-dir "$OUTPUT_ROOT"
```

`--format` selects the Run's video master. `--deliverables` adds any requested social copy, blog article, or email to the same Run. The shared source facts and editorial direction run once. The current Line renders one video master per Run; the request can create distinct written adaptations for Instagram, TikTok, YouTube Shorts, LinkedIn, a blog, and email.

The Factory generates narration from the approved script by default. Pass `--voice narration.wav` to use a reviewed recording; pass `--music music.wav` to add licensed music below the narration. Atom mixes the audio, transcribes the final voice track, and validates the video, audio, and captions. The Run pauses for release approval. After approval, Atom creates the delivery package.

The command prints a Run ID. Review the generated assets before you approve them. After you resume the Run, review the final video, audio, captions, and thumbnail. Approve the release only after that review. Atom creates the delivery package after approval.

```bash
atom factory status RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory approve-assets RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory resume RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory approve-release RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory resume RUN_ID --output-dir "$OUTPUT_ROOT"
```

Each Run stores the selected profile versions and hashes in `resolved-media-profile.json`, along with Stage attempts, Artifact instances, quality evidence, the project workspace, and, after release approval, the delivery package. Composition, format, and quality catalogs are shared inputs, not settings embedded in the newsletter Line. The old `--profile` names remain as deprecated aliases for one CLI migration cycle.

`factories/brand/` defines the Brand Factory and its profile-generation Line. `factories/media/` defines the Media Factory and production Lines. Each Stage declares its Artifact inputs and outputs, dependencies, Skills, and approval gates. `factory_bindings/atom-local/newsletter-to-video.json` maps Skills to local implementations; it does not select a brand or style. `factory_runtime/` resolves profile inputs and records each Run.

## Create a LinkedIn video with individual Skills

The commands below are the manual or diagnostic route. Use them when you need to inspect, repair, or rerun one Skill; use `atom factory run` for the complete standard workflow.

Install the local legacy renderer only when you use a non-premium style:

```bash
brew install ffmpeg
python3 -m venv "$HOME/.atom-media"
"$HOME/.atom-media/bin/python" -m pip install playwright==1.57.0
"$HOME/.atom-media/bin/python" -m playwright install chromium
```

The Atom CLI uses HyperFrames 0.10.15 for premium video rendering. Homebrew bundles a pinned Node.js 22 runtime and installs the pinned HyperFrames packages and browser with Atom. The Windows server installer brings its own Node.js runtime. For a source checkout, install the same dependencies once:

```bash
cd hyperframes && npm ci && npx hyperframes browser ensure && HYPERFRAMES_NO_TELEMETRY=1 npx hyperframes doctor
```

The local renderer uses software browser rendering and software video encoding by default. Atom Server rendering is not enabled in this release. Put the Python virtual environment first in `PATH` only when you use the legacy Canvas renderer or local review tools. Create and review the style boards before choosing a profile:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill style-preview --output-dir style-preview
open style-preview/cinematic-editorial/contact-sheet.png
open style-preview/data-newsroom/contact-sheet.png
open style-preview/cinematic-premium-v2/contact-sheet.png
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

### Use the premium v2 standard

Premium v2 creates a video only when the project contains approved portrait assets and a varied set of layouts. Create the project, generate the required assets, inspect each image, and approve the selected set before recomposing:

```bash
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --newsletter newsletter.md --style cinematic-premium-v2 --output-dir premium-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets --input-dir premium-project --generate-missing
open premium-project/asset-review.html
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-assets --input-dir premium-project --mark-reviewed
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-compose --storyboard premium-project/storyboard.json --style cinematic-premium-v2 --output-dir premium-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-effects --input-dir premium-project --recipe premium-v2
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-review --input-dir premium-project
PATH="$HOME/.atom-media/bin:$PATH" atom skill scene-render --input-dir premium-project --output premium-video.mp4
```

Premium v2 generates assets at 1024 × 1536 pixels or larger. Do not approve an image with cropped subjects, unreadable visual intent, logos, or invented text. `scene-review` writes `review/premium-quality.json`. `scene-render` rejects the project if that report finds missing approved assets, too few layouts, repeated transitions, or a generic quote-card fallback.

Install the premium renderer once before the first premium render:

```bash
cd hyperframes
npm ci
```

Newsletter drafting and still-image generation need a connected Atom server. Local style previews, storyboard edits, effects, rendering, narration, transcription, audio mix, and review run on the Mac CPU. Install the pinned Kokoro and faster-whisper models with `atom voice install`; check readiness with `atom voice status`. `voice-generate` defaults to English; use `--language es` for Spanish. Pass `--voice` to a Factory Run to use a reviewed recording instead, and pass `--music` for licensed music. `scene-review` marks deterministic source checks separately from human aesthetic review.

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

The installer replaces the server with the current release and preserves the node identity and downloaded files. It installs an isolated, pinned Playwright and Chromium runtime for GPU graphics. When it finishes, run the `atom start` command it prints. Atom downloads or verifies the configured models, runtime, and required CUDA files. GPU video generation remains outside the node’s validated capacity. Do not copy DLLs manually. `atom start` prints the Windows IP and a pairing code.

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

Release tags: `cli-v0.5.43` and `server-v0.4.35`. The Mac client and Windows server have separate version numbers and release tags. Run `atom --version` on each machine to see the installed package version. Updating the Homebrew client does not update the Windows server. To install a Server release, run the Windows PowerShell installer again on the Windows host, then run `atom start` there. `atom status` reports whether text inference actually offloads model layers to CUDA; a detected RTX alone does not count as proof.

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

For a GPU resource profile, run `atom test gpu --runs 1`. It measures text, code, scene composition, decision, extraction, and five fixed-seed 512 × 512 image prompts in sequence. It captures before/after server snapshots, request latency, token rates when llama.cpp reports them, GPU/VRAM samples, process attribution when Windows provides it, image files, a manifest, and an OTLP trace. It sends no video workload. Run it from the agents workspace or pass `--output-dir` outside the Atom checkout.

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
