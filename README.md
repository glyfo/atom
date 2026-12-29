# Atom

Atom is local inference infrastructure for an AI factory. It runs models on a Windows GPU node and delivers private inference services to clients on a private network. Start with a personal node. Grow it into a shared service with clear ownership for models, runtime, and access.

Atom has two packages: `atom-server` runs on Windows, and `atom-cli` runs on macOS.

The Windows node owns model downloads, runtimes, and CUDA dependencies. Macs connect to Atom on port `9077` with a bearer token. llama.cpp and stable-diffusion.cpp stay inside the Windows node.

## What is Atom and what is the Factory

Atom is the mechanism; a Factory's definitions (its Lines, Skills, instructions, profiles and settings) are the policy. A prompt, a list of words, a threshold or a limit is never a reason to release Atom: it lives in the set of definitions, and `atom definitions export` lets you tune it. Read [docs/architecture-boundaries.md](docs/architecture-boundaries.md) before changing either one, and [docs/definitions-pattern.md](docs/definitions-pattern.md) for how.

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
| Factory voice generation and transcription | Kokoro and faster-whisper on Atom Server Windows CPU (Atom Server 0.6.27+) | paired node required |
| Factory procedural soundtrack | Atom Server Windows CPU via `music.generate` (Atom Server 0.6.27+) | paired node required |
| Factory audio mix | Atom Server Windows CPU via `audio.mix` and streamed artifacts (Atom Server 0.6.27+) | paired node required |
| Manual standalone speech captions | Local Whisper model | `atom skill audio-transcribe --input voiceover.wav --output captions.srt --language es` |
| Voiceover and music mix | Local FFmpeg CPU | `atom skill audio-mix --input linkedin-video.mp4 --voice voiceover.wav --output final.mp4` |
| Video validate | Local FFmpeg | `atom skill video-validate --input scene.mp4` |
| LinkedIn render plan | Local Python | `atom skill linkedin-render-plan --input scenes.json --output render-plan.json` |

A Skill receives an input and returns an output. Server Skills run on the Windows node; local Skills run on the Mac. `prompt-to-image` uses CUDA through stable-diffusion.cpp. `motion-image` renders a deterministic frame sequence with Chromium WebGL2/ANGLE on the Windows GPU and reports the renderer in its manifest. It does not generate or encode video. GPU video generation remains deferred. Use `atom skill list` to see each Skill's execution location.

`scene-compose` turns newsletter text into an editable, source-linked storyboard. In a Factory Run, the selected Brand Profile, composition, format, and quality inputs are resolved before composition starts. The brand controls palette, typography, voice, and image direction; composition selects scene order, graphics, effects, and motion; format sets channel, canvas, safe areas, text limits, and target duration; quality sets measurable acceptance checks. A profile is reusable across compatible Lines. The current renderer supports vertical 1080 × 1920 at 30 fps. Premium runs use the pinned HyperFrames renderer and must pass the selected quality checks. Still images are generated only for scenes marked `generated_image`; they use the connected Windows image endpoint and never request GPU video. The soundtrack-generation Stage sends its request to the connected Windows Atom Server and verifies the returned WAV hash and server-side loudness measurements. The Media Factory pauses for image review and final release approval. See [Create channel videos from a newsletter](docs/newsletter-video-workflow.md) for the workflow and [HyperFrames in Atom](docs/hyperframes.md) for runtime and compatibility details.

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

A newsletter video is a production of the Media Factory in `definitions/newsletter-video/`: thirteen Lines that an Artifact-by-Artifact graph orders, and a recipe, `newsletter-video`, that chooses the Lines. A person decides at six points: the treatment, the storyboard, the assets, the scenes, the timeline and the finished video.

```bash
EX=definitions/newsletter-video/examples
atom factory produce my-video --definitions newsletter-video --recipe newsletter-video \
  --input newsletter=$EX/newsletter.md --input brand-profile=$EX/brand-profile.json \
  --input composition-profile=$EX/composition-profile.json --input format-profile=$EX/format-profile.json \
  --input quality-profile=$EX/quality-profile.json --input deliverable-request=$EX/deliverable-request.json
atom factory progress my-video       # what the production waits for, and the path of what to look at
atom factory decide my-video --role editor     # once for each decision, or --reject --reason "…"
atom factory cost my-video           # what the Skills reported
```

What the inputs choose: a `deliverable-request` adds the written deliverables, an `operator-narration` records the narration instead of synthesizing it, and a `music-audio` replaces the silent soundtrack. `atom factory list` shows the Lines and the recipes. A production lives in `<atom-run>/productions/<id>/` and is resumed with the id alone.

A brand profile enters the production as one JSON file, so a brand whose typefaces are font files cannot be used yet: name an installed font family instead, and the production refuses a profile with font files and says so.

Factory media execution uses the paired Windows node for voice synthesis, speech transcription, soundtrack generation, audio mixing, generated still images, and premium HyperFrames rendering. Factory voice models are provisioned in an isolated, versioned server runtime; the Factory Stages have no local model fallback. Binary video and audio artifacts stream to and from the node with SHA-256 checks and a 24-hour cleanup window. Standalone `atom voice` commands remain local CLI utilities. See the [remote voice runtime implementation record](docs/issues/remote-voice-runtime.md) for acceptance checks and Windows validation status. The `premium` quality profile asks for at least three image scenes. `atom factory profiles` lists the composition, format and quality profiles, and each input accepts a profile JSON of your own.

Every Factory has its own folder of definitions: `definitions/brand/` (`atom factory run brand identity-to-profile`), `definitions/newsletter-video/` and `definitions/short-video/` (see its README). Each Stage declares its Artifact inputs and outputs, its Skills and its acceptance criteria, and every Artifact has a contract that the runtime checks.

## Create a LinkedIn video with individual Skills

The commands below are the manual or diagnostic route. Use them when you need to inspect, repair, or rerun one Skill; use `atom factory produce` for the complete standard workflow.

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

Newsletter drafting, still-image generation, Factory voice synthesis and transcription, Factory soundtrack generation and mixing, and premium HyperFrames rendering need a connected Atom Server. The first `atom start` on Server 0.6.27+ provisions pinned Kokoro and faster-whisper models in the server's isolated voice runtime; `atom status --details` and `atom skill list` report their readiness. Standalone `voice-generate` defaults to English; use `--language es` for Spanish. Pass `--voice` to a Factory Run to use a reviewed recording instead, and pass `--music` for licensed music. `scene-review` marks deterministic source checks separately from human aesthetic review.

## Choose the agent of each Stage

Each Stage that an agent runs can run on **Claude Code** or on **Codex**, with a model of your choice. The choice is Atom runtime configuration in an `agents.yaml`; no definition of a Factory says it. One agent can make an Artifact and the other evaluate it in a later Stage.

```yaml
default: {cli: claude}
stages:
  presence.plan:   {cli: claude, model: opus}
  presence.design: {cli: claude, model: opus}
  presence.write:  {cli: claude, model: sonnet}
  presence.test:   {cli: codex}
  release.verify:  {cli: claude, model: haiku}
```

`cli` is `claude` or `codex`, and `model` is optional (the CLI keeps its own default). A Stage that is not listed uses `default`. The file is checked before the production starts: an unknown `cli`, an unknown key, or a Stage that is not an agent Stage of the definitions is an error. The CLIs keep their own permissions: Claude Code reads and writes only, and Codex runs in `workspace-write`; Atom never adds a flag that bypasses either.

Where Atom looks for the file, in this order:

1. `atom factory produce ... --agents PATH`
2. the `ATOM_AGENTS` environment variable
3. `agents.yaml` next to the definitions (for example `definitions/<set>/agents.yaml`)
4. the built-in default, `{cli: claude}`, which is what Atom did before

The routing is read once, when the production starts, and copied into its `production.json`, so `atom factory produce <id>` resumes with the same agents even if the file changed. `atom factory progress <id>` shows the agent of the Stage that waits, and `atom factory cost <id>` shows the CLI and model of each attempt. `atom factory doctor [--agents PATH]` checks that the binary of each CLI in use is installed and prints its version; a CLI that nothing uses is not checked.

### What a Run records

- **Executors.** Every Stage must declare `execution.executor`. The trace shows the declared executor, the one observed, the Skills and, for an agent, the model that answered.
- **Configuration.** Each Run keeps `records/<run>/runtime.json`: definition digest, Atom version, digest of the runtime and Skill code, agent routing and the settings of the set, without secrets. If it differs when the Run is resumed, Atom refuses to continue: restore the same version and settings, or start a new production. Finish productions that wait for a decision before you upgrade Atom.
- **Evidence.** `atom factory evidence <id> [--run R] [--artifact A]` shows the append-only records: decisions of people, the reports that accepted attempts made and each attempt that was rejected or failed.
- **Models.** The newsletter-video set runs the extraction on Haiku, the treatment on Opus (`agents.yaml`), the picture judge on Haiku and the video critic on Sonnet (`environment.json`). The critic is asked once more when its answer cannot be read, and its cost counts in the total.
- **Finishing.** The Line `video-finishing` plans the finishing (`finishing.plan`, an agent), draws and measures the video (`video.finish`) and reviews it (`video.review`); a rejected video is planned again, twice at most (`self-repair.json`). The design is the `design` folder of the Skill `video.finishing` of the definitions: change it there, no Atom release is needed. Text that covers other text, leaves its zone or is under the limit, and empty frames, reject the Attempt; the report is an Artifact (`finishing-report`) with its Evidence. `atom factory variants <id>` draws a finished production in other looks; those files are not Runs.
- **Looks.** `layout.finishing.variants` has three art directions besides the first ones: `editorial` (serif, hairlines), `swiss` (heavy sans on a grid, flat blocks, hard cuts) and `gallery` (framed pictures, light type). A brand chooses one with `finishing.default`; all take their colours from the brand. In all of them a photograph fills the frame. Each has its own letter and composes in its own way (where the words go, how a share and a process are drawn, the closing page), shows one thing at a time with no captions (the subtitles are still delivered), and the scenes with a picture take turns.
- **Pictures.** The reviewer refuses a wrong body and a picture that does not show the action of its sentence. With `imagery.candidates` in the composition profile, each scene makes that many clean pictures and keeps the best one; it takes that many times longer. With `imagery.keep_best`, a scene where no take passes keeps the best one, with what is wrong with it on record for the person who approves, instead of stopping the Line.
- **Correcting a video.** After watching it, say what is wrong and where, by second or scene: `atom factory correct <id> --role editor --fix "5:picture:it does not say the idea" --show "5:a closed gate on a farm track"`. The kinds are `picture`, `script` and `design`; `corrections.json` of the definitions says which Line answers for each. That Line and every Line that used what it delivered are made again as new Runs; the earlier ones keep their records. Pictures that were not named and whose description did not change are kept byte for byte.
- **Several Factories at once.** `atom factory board` shows every Factory, Line and Stage of the productions that are not finished (`--all` for every one), and the command for each that waits. `decide`, `correct` and `revise` take `--factory` and `--line` (and `decide` takes `--stage`): when they do not match, nothing is done. One command at a time works on a production; different productions advance side by side.
- **Drawn scenes.** A scene of the blueprint may carry `drawn` (recipe `accumulate`: notes, mail or boxes that pile up with a flaw, ending in a summary, buried or pulled out). The director writes the data; the storyboard check and the blueprint verification send it back when it breaks the limits; the finishing draws it in 3D. The trace records `blueprint.drawn` and `finishing`.

## Develop a Skill

A Skill lives in `definitions/<set>/skills/<group>/<id>/` (`skill.yaml` plus `run.py` or `SKILL.md`). The commands that work with them:

```bash
atom skill list                                  # every Skill: kind, the Stages that use it
atom skill new util/echo.thing --kind executable # folder, definition, entry point and test
atom skill run audio.mixing --input mix-plan=plan.json --produced base-track=voice.json   # run one Skill alone: outputs, verdicts, cost
atom skill check                                 # core validation, structure of every Skill, entry points
```

The old `atom skill scene-*`, `audio-*`, `video-*`, `content-*`, `motion-evaluate` and similar commands are replaced by Skills; each prints which one until it is removed.

## Atom Server API

The server runs long work as jobs (`POST /jobs`, `GET /jobs/<id>`, `GET /jobs/<id>/result`): see `docs/atom-server-jobs-api.md`. The contract that the client relies on is `contract/atom-server-api.v1.json`, and both sides are tested against it. Image generation chooses its provider with `ATOM_IMAGE_PROVIDERS` (default `atom-server`).

## Requirements

- A Windows node with Python 3.10 or later and an NVIDIA GPU.
- A Mac with Homebrew for the client.
- A private network. Do not expose port `9077` to the public internet.

## Install the Windows server

The server is its own project: [glyfo/atom-server](https://github.com/glyfo/atom-server). One command in PowerShell on the Windows node installs the latest release and starts it:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom-server/main/install.ps1 | iex
```

The same command installs, updates or repairs the node. It checks the SHA-256 of the release, and preserves the node identity, network settings and downloaded models in `%LOCALAPPDATA%\Atom`. It prints the IP of the node and a pairing code. Do not copy DLLs manually.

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

Release tags: `cli-v0.5.117` here and `v0.6.27` in [atom-server](https://github.com/glyfo/atom-server). The Mac client and Windows server have separate version numbers and release tags. Run `atom --version` on each machine to see the installed package version. Updating the Homebrew client does not update the Windows server. To install a Server release, run the installer of atom-server again on the Windows host, then run `atom start` there. `atom status` reports whether text inference actually offloads model layers to CUDA; a detected RTX alone does not count as proof.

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

### Test the video render

`atom test` checks the node without running a Factory. `atom test all` and `atom test gpu` check text, code, decision, extraction and images. **`atom test render`** renders a 4-second 1080x1920 video three ways: a 2D composition on `remote.cpu`, the same on `remote.gpu`, and a Three.js (WebGL) mesh on `remote.gpu`. It checks each result: an MP4 with an H.264 stream, the right size and length, two frames that are not blank, and, for the GPU provider, that the browser really used the GPU. It takes about a minute, and a render that fails does not stop the others. It is a check of the pipeline, not of the quality; together with `atom test all` it covers what Atom uses of the node: text, code, decisions, extraction, images and the HyperFrames render with FFmpeg. Atom does not use the video-generation models of the node.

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
