# HyperFrames in Atom

Atom uses HyperFrames as its audiovisual renderer. The existing `newsletter-to-video` Factory line, stage order, and `rendered-video` artifact remain unchanged. At the `scene-render` boundary, Atom creates a portable HyperFrames HTML composition and renders it either on the CLI host or through the paired Atom Server. The server uses HyperFrames Producer, the official upstream render service, behind Atom's authenticated API. Audio mixing and final media checks continue to use Atom's existing media stages.

## Runtime

- HyperFrames CLI: `0.10.15` (pinned in `hyperframes/package-lock.json`)
- Node.js: `22.20.0` on the Windows server; `22.19` or later on `PATH` for local CLI rendering and project packaging
- GSAP: `3.15.0` (pinned)
- Chromium and FFmpeg: required by HyperFrames
- CLI rendering defaults to local CPU/software browser and software encoding
- Factory `video.render` sends its composition to `remote.cpu` on the paired Atom Server
- `remote.gpu` selects hardware WebGL in Chromium; NVENC is detected and selected separately when present

The Homebrew formula bundles a pinned Node.js 22 runtime and installs the pinned HyperFrames packages and browser. The Windows server installer pins Node 22.20.0, HyperFrames Producer 0.10.15, Chromium, and an LGPL FFmpeg build. For a source checkout, run:

```sh
cd hyperframes
npm ci
npx hyperframes browser ensure
HYPERFRAMES_NO_TELEMETRY=1 npx hyperframes doctor
```

Atom sets `HYPERFRAMES_NO_TELEMETRY=1` for its HyperFrames subprocesses. Rendering does not call HyperFrames Cloud, paid services, or external generative APIs.

## Official authoring skills

The compatible official skill files shipped with the pinned upstream source are preserved under [`vendor/skills-upstream/hyperframes/skills`](../vendor/skills-upstream/hyperframes/skills/). They are authoring references for agents and operators; Atom does not execute their scripts or instructions automatically during deterministic rendering. The Remotion migration skill is excluded because Atom no longer uses Remotion.

Use Atom's pinned HyperFrames CLI to search its upstream component catalog and install approved components into the current project when needed:

```sh
atom hyperframes catalog --json
atom hyperframes catalog --query "editorial title transition"
atom hyperframes add <component-id>
```

Atom does not copy the entire catalog into its own registry. Review component source, dependencies, network behavior, assets, and license before importing or executing one. The current Atom adapter does not yet expose arbitrary catalog installation as an Atom skill.

## Remote rendering and temporary data

The CLI sends a bounded ZIP containing the project HTML, scripts, fonts, images, and other local assets, then receives the rendered MP4. Bundle the assets needed by the composition for predictable rendering. HyperFrames' network policy blocks private and loopback destinations but permits public addresses; do not put untrusted executable compositions or secrets in a render project. `remote.cpu` uses software browser rendering and Producer's automatic capture selection. `remote.gpu` is offered only after the HyperFrames Producer's own pinned Puppeteer/Chromium WebGL probe identifies hardware, and requires Atom Server 0.4.35 or later. GPU renders request Producer's supported screenshot capture mode because drawElement capture failed before frame 1 on the tested Windows RTX node; the browser still uses NVIDIA WebGL and FFmpeg still uses NVENC. Browser rendering and MP4 encoding are independent. The render manifest reports the requested capture mode, actual browser renderer, and encoder separately. The Atom Server returns master MP4s up to 256 MiB to the CLI and reports the measured and allowed sizes when a result exceeds that limit.

The server stores project files, frame workdirs, and the MP4 only in its operating-system temporary directory while a render runs. It returns the MP4 to the CLI, then removes the project and render files. Startup and `atom stop` also sweep leftovers from an interrupted run. The server retains the installed runtime and operational logs, but not submitted media assets, prompts, or finished videos. Temporary disk space is still needed during a render and transfer.

The Windows GPU node gives still-image generation priority over text inference, image motion, and HyperFrames GPU rendering. GPU jobs already in progress finish; once an image request is queued, new GPU work waits until the image completes. CPU-only HyperFrames rendering remains available. Before an image starts, Atom stops only its own managed llama.cpp process, waits for its VRAM to be released, and restarts it on the next text request. This trades a text cold start after image generation for more image headroom; image traces record the stop time and free memory before generation. An external or unmanaged runtime is never terminated.

llama.cpp starts after stable-diffusion.cpp and auto-fits its CUDA layers with a 2304 MB reserve. The image request uses a separate 1280 MB minimum-free safety threshold; the reserve is not incorrectly applied as a precondition to the image itself. stable-diffusion.cpp always uses CPU weight offload, and enables `--max-vram 0` and `--vae-tiling` only when the pinned binary's own `--help` confirms support. A request below the minimum free memory returns `gpu_busy` with the measured free memory and threshold. This policy does not interrupt already-running GPU work.

Run `atom status --details` or `atom skill list` to see provider readiness. `atom logs` includes `hyperframes-cpu.log`, `hyperframes-gpu.log`, and the installer log. Example direct render:

```sh
atom skill scene-render --input-dir project --provider remote.cpu --output video.mp4
atom hyperframes remote-render --project-dir native-project --provider remote.gpu --output video.mp4
```

## Compatibility and limits

The current adapter maps Atom's approved scene project, images, bundled fonts, theme, timings, titles, diagrams, and selected image motion into a root-relative HyperFrames composition. Atom still owns the Factory artifacts and stage contracts. The adapter does not yet translate every Atom effect or import registry components automatically; unsupported effects must not be treated as implemented.

Browser GPU rendering and hardware video encoding are separate controls. Atom checks hardware WebGL before enabling `remote.gpu`; it also detects whether FFmpeg supports `libx264` and whether it can use NVIDIA NVENC. The encoder fallback does not change the selected browser renderer. Unsupported execution returns a structured error instead of silently changing providers. HyperFrames Producer is kept on loopback and is reached only through Atom's authenticated API.

## Licensing

HyperFrames is distributed under Apache-2.0; its upstream license, credits, and pinned commit are included under `vendor/skills-upstream/hyperframes/`. Other packages and media assets keep their own terms. GSAP has separate licensing terms, so review the current [GSAP terms](https://webflow.com/legal/product-terms) for the intended commercial deployment. Atom does not automatically import registry assets or enable paid services.
