# Atom Server GPU Graphics and Motion Implementation Plan

> **For agentic workers:** Implement one priority group at a time. Do not start the next group until the current group passes its acceptance gate. Keep all capabilities inside the existing Atom Server and use the current Atom API and registry.

**Goal:** Add measured, reusable GPU graphics and motion capabilities to the existing Atom Server and make their artifacts composable in Remotion.

**Architecture:** GPU-capable skills execute on the existing Atom Server. The Mac client submits a validated skill request and receives a versioned artifact/result; it does not perform the GPU work locally. Remotion remains the final audiovisual compositor only after a server-side Remotion runtime is installed and its GPU path is measured. CPU-efficient skills may execute on the server CPU. Plan A routes work through existing server APIs and adds remote skills incrementally. Plan B adds a server-managed GPU job coordinator before exposing multiple render backends.

**Tech Stack:** Existing Atom Server runtime and capability registry; Remotion 4.0.548; Chrome/ANGLE or Vulkan where the actual host supports them; NVENC only when present and measured; SVG, Canvas, WebGL/WebGPU, Three.js and React Three Fiber as later optional backends.

## Implementation status — 2026-12-04

The first remote execution slice is implemented in the working tree: authenticated `GET /skills`, `POST /skills/run`, and `GET /graphics/status`; server-owned CPU motion-plan Skills; CUDA-backed image generation with GPU telemetry; and `motion.image`, which uses pinned Playwright/Chromium WebGL2 with ANGLE/D3D11 to return bounded, reusable PNG frame sequences. The Windows installer provisions the isolated runtime on the node. GPU video generation and final Remotion rendering on Windows remain out of scope for this slice.

The Atom Server currently connected at `192.168.1.6` is still version `0.4.24`. Therefore the new runtime has **not** been installed or hardware-validated on that server. Do not report `motion.image` as ready until `GET /graphics/status` identifies a hardware renderer and a real request returns GPU telemetry. The 0.4.25 server release and installation on Windows are deployment steps still required.

## Global Constraints

- All skills and services belong exclusively to Atom.
- Reuse the existing Atom Server GPU node.
- Preserve the existing runtime, API, registry, schemas, and CLI.
- Do not modify Media Factory.
- Do not create a separate server.
- Use Remotion for audiovisual composition.
- Use GPU acceleration where beneficial and CPU where more efficient.
- Build reusable capabilities, not video-specific implementations.
- Do not add paid services.
- Record actual GPU utilization, VRAM, latency, and throughput; do not infer acceleration from configuration alone.
- Keep model inference operational and prevent graphics jobs from exhausting its GPU memory.
- Keep WebGL, WebGPU, 3D, shader, and cinematic capabilities disabled until their own quality and performance gates pass.

---

## Decision: Plan A or Plan B

### Plan A — Execute skills on the existing server (recommended)

The client becomes a request/result interface. Atom Server owns skill registration, input validation, execution, resource admission, traces, and artifact storage. First reuse the server's existing stable-diffusion.cpp CUDA image path for GPU image skills and run declarative motion/graphics planning on the server CPU. Add GPU rendering only after installing a supported renderer on Windows and measuring it against CPU rendering. Model inference retains priority when VRAM is constrained.

**Advantages:** Uses the actual GPU node; one owner for skill status, execution traces, artifacts, and resource limits; the client no longer falsely reports local execution for server skills.

**Trade-offs:** Remotion is not currently part of the Windows server runtime. Server deployment and renderer installation must be completed before claiming GPU-accelerated Remotion.

### Plan B — Add a server-managed graphics job coordinator first

Atom Server adds a bounded GPU job coordinator and a long-lived renderer worker managed by the existing server process. The existing authenticated API accepts versioned skill requests; the coordinator selects installed server-side backends and serializes GPU work against inference. It adds no server, listener, or port.

**Advantages:** Clear place to manage GPU contention, reusable rendering primitives, consistent traces and lifecycle across backends; better foundation if the node later serves many concurrent clients.

**Trade-offs:** Larger first change; adds worker lifecycle and recovery concerns before there is evidence the current single-node workload needs them; more code to diagnose on Windows.

### Recommendation

Choose **Plan A** for this node. The connected server reports an RTX 5060 Laptop GPU with roughly 8 GB VRAM and already runs stable-diffusion.cpp with CUDA. Existing image generation is remote; the newly added motion-plan and Remotion skills are currently local to the Mac. Route server-owned skills through Atom Server first. Do not describe local Remotion rendering as using the Windows GPU. Keep GPU video generation disabled. Move to Plan B only if measurements show the basic serialized admission policy cannot handle contention or multiple clients.

## Repository and source mapping

The Atom Server source is in this same repository. Current ownership map:

- `atom.py`: HTTP API, bearer-token auth, capability/status reporting, CUDA hardware probe, image and video execution.
- `atom.json`: pinned runtimes and model profiles.
- `install.ps1`: Windows server deployment; currently downloads `atom.py` and `atom.json`.
- `atom_client.py`: CLI client; currently calls `/image` remotely but registers new motion skills as local Mac execution.
- `media_motion.py`: local declarative motion-plan implementation; it currently reads and writes local project files.
- `tests/test_atom.py` and `tests/test_factory_cli.py`: API and client behavior coverage.

Do not add a second server or a parallel registry. Any module needed at runtime must be included in the Windows installer/release artifact.

## Shared contract and acceptance gates

All backends consume a versioned render specification and return a versioned artifact manifest. The initial contract must identify the backend and device, frame size/rate, duration, deterministic seed, input hashes, output files and hashes, elapsed time, peak sampled VRAM, GPU utilization samples, CPU time, and fallback reason. Every capability reports a structured status through the existing API and contributes spans/events to the existing OpenTelemetry trace.

**P0 gate — hardware and isolation:** The server identifies the adapter, driver, total/free VRAM, supported graphics API, and encoder when available. A short render demonstrates the selected hardware path in process evidence. When inference owns or needs the configured VRAM reserve, a graphics job waits or uses CPU; the server remains responsive and inference stays healthy. A missing GPU or driver yields a clear CPU status and a usable server.

**P1 gate — reusable 2D graphics:** Independently executable skills produce schema-valid, deterministic SVG/Canvas/Remotion artifacts. Rendered comparisons use the same project, resolution, frame rate, and quality settings on CPU and GPU. Accept GPU mode only when it preserves visual output and improves an agreed latency/throughput measure or enables a visual operation unavailable in CPU mode.

**P2/P3 gates — procedural and 3D:** Every new backend must render reusable examples, be consumed by Remotion without per-video React generation, pass deterministic repeat renders, report GPU and VRAM evidence, and preserve CPU/unsupported-device fallback behavior.

**P4/P5 gates — advanced effects/cinematic:** Add these only after a representative visual shows a clear improvement and sustained rendering fits the node's VRAM and latency budget. Do not claim production support based on import, compilation, or a single still.

## Plan A — remote-first skill implementation

### Task 1: Define the remote execution contract and establish a GPU baseline

**Files:** `atom.py`, `atom.json`, `atom_client.py`, `install.ps1`, server/client tests, and a versioned skill request/result schema.

- [ ] Add an authenticated server skill catalog and execution route using the existing HTTP server and existing auth; preserve `/status` compatibility.
- [ ] Accept structured JSON artifacts rather than client filesystem paths. Validate schema, size, operation, dimensions, and time/resource bounds before execution.
- [ ] Return skill id/version, execution host/backend, timings, trace id, artifact manifest, hashes, and bounded artifact bytes or server artifact references.
- [ ] Capture the existing CUDA image path as baseline. Record GPU/VRAM utilization and confirm that motion-plan/Remotion still run on the Mac.
- [ ] Add server and CLI tests for auth, invalid requests, output provenance, and remote location reporting.

**Gate:** A GPU skill request is demonstrably executed by Atom Server and the client receives its result; no local fallback is silently reported as remote success.

### Task 2: Register remote GPU and CPU skills (P0/P1)

**Files:** Existing server hardware probe, status response schema, capability status mapper, status tests, and server status documentation.

- [ ] Implement a read-only GPU inventory adapter using the host-supported driver interface (`nvidia-smi` on NVIDIA, with a safe unavailable result when missing). Collect adapter name, driver, total/free memory, utilization, and encoder availability; never fail server startup because a probe is unavailable.
- [ ] Register `graphics.image` on the server using its existing CUDA-backed stable-diffusion.cpp profile; do not duplicate the model runtime or expose GPU video.
- [ ] Move declarative motion-plan generation to a server-callable function that consumes/returns JSON; preserve local CLI compatibility only where explicitly needed.
- [ ] Add a concise remote skill catalog endpoint and have `atom skill list` report `windows-gpu` or `windows-cpu` from the server catalog, instead of inferring location locally.
- [ ] Report detailed GPU samples in traces/logs, and concise readiness in status.
- [ ] Add tests for valid probe data, missing executable, malformed output, and zero-GPU hosts.
- [ ] Verify status reads do not start or stop model/runtime processes.

**Gate:** Existing status/API consumers remain compatible; all failure cases report a useful state and Atom Server remains running.

### Task 3: Add GPU resource admission and inference protection (P0)

**Files:** Existing server job scheduler or inference lifecycle coordinator, new internal GPU resource policy only if no equivalent exists, and concurrency/timeout tests.

- [ ] Define one server-owned GPU admission policy with `max_gpu_graphics_jobs=1`, a configurable VRAM reserve for inference, job timeout, cancellation, and cleanup behavior. Default to serialized graphics jobs.
- [ ] Sample free VRAM before admission and during execution. Wait or fall back to CPU when the reserve would be violated; do not terminate an inference service to make room.
- [ ] Ensure crashed renderer processes release their GPU context and temporary files; the Atom Server process must continue serving health/status requests.
- [ ] Expose queue/wait/fallback reason through the normal job result and trace attributes.
- [ ] Test concurrent requests, cancellation, timeout, stale worker, missing GPU, and simulated low VRAM.

**Gate:** A graphics request cannot starve an active inference request in a controlled contention test; a rejected/queued render leaves the server healthy.

### Task 4: Install and validate a server-side render backend (P0, gated)

**Files:** Existing Remotion bridge/renderer options, a deterministic GPU diagnostic composition, renderer tests, and GPU setup documentation.

- [ ] Determine whether pinned Node, Remotion 4.0.548, and Chromium can be installed and supervised by the existing Windows Atom installer without creating another service.
- [ ] If installed, probe the actual Windows Chrome mode and supported GL renderer before selecting any backend. Until then, keep final Remotion rendering on the client CPU and label it accurately.
- [ ] Compare the default CPU-compatible browser path with the supported ANGLE path for a fixed CSS/SVG composition. Add Vulkan only if the actual Windows stack reports it as supported.
- [ ] Separately probe Remotion/FFmpeg hardware encoding. Enable NVENC only when encoder discovery and a short encode both pass. Keep software encoding as fallback.
- [ ] Record render-composition time separately from final video encode time so an NVENC gain is not misreported as faster motion rendering.
- [ ] Check the output frames against a CPU reference with image-difference tolerance and inspect the contact sheet for visual defects.
- [ ] Add an opt-in backend selector and `auto` policy in the existing server settings; default to current behavior until the benchmark and contention gates pass.

**Gate:** The server trace records the renderer and encoder actually used; the visual output remains valid; measured speed, image difference, and peak VRAM are included in the acceptance report.

### Task 5: Register reusable 2D graphics skills (P1)

**Files:** Existing Atom capability registry, shared graphics artifact schema, SVG/Canvas artifact handlers, examples, schemas, and capability tests.

- [ ] Define a renderer-neutral `atom.graphics-scene/v1` artifact with reusable layers, vector paths, gradients, masks, image references, text-safe areas, frame timing, deterministic seed, and declared resource requirements.
- [ ] Register `graphics.vector` for deterministic SVG paths/masks/gradients and `graphics.image` for layered image/canvas composition. Keep each skill independently callable through the existing server capability interface.
- [ ] Make each output artifact include source/input hashes, renderer backend, dimensions, duration/frame timing, output hashes, and performance sample references.
- [ ] Validate input schema before resource admission; reject external file paths, unsupported sizes, invalid colors, and unbounded layer counts.
- [ ] Add unit tests for schemas and deterministic artifacts, then render at least three examples: editorial lower-third, source-backed chart, and masked image composition.
- [ ] Verify Remotion can consume the generated artifacts in one final composition render.

**Gate:** Each 2D skill can execute alone and in combination; a repeated run with the same input and seed produces the same scene artifact and comparable rendered frames.

### Task 6: Add reusable typography, transition, composition, and render capabilities (P1)

**Files:** Existing motion capability implementations, artifact adapters, capability registry, Remotion bridge, and tests.

- [ ] Extend existing `motion.typography`, `motion.transition`, and `motion.composition` instead of registering duplicate names. Define typed element/timeline inputs and frame-based outputs.
- [ ] Support reusable title, label, source citation, diagram, and image elements with declared safe areas and stable element IDs. A skill may accept scene-specific overrides but must not hard-code newsletter/video content.
- [ ] Compose all generated tracks into one frame timeline and render the final audiovisual composition once through Remotion whenever practical.
- [ ] Register `motion.render` as an Atom capability only if the existing renderer cannot be invoked through the current capability interface; have it report the selected GPU/CPU path and actual encoder.
- [ ] Test independent skill invocation, multiple-skill composition, deterministic seeds, bad/oversized input, render failure cleanup, and CPU fallback.

**Gate:** An Atom client can request an SVG/image/text/motion artifact through the unchanged server API and pass that artifact into Remotion without generated React source.

### Task 7: Add measured P1 quality and throughput evidence

**Files:** GPU benchmark fixture, server integration tests, trace/manifest schema tests, and capability guide.

- [ ] Run a small deterministic suite of vector, layered image, kinetic title, and transition workloads on CPU and GPU.
- [ ] For each workload, report median and P95 latency over at least 5 runs, frames/second, peak VRAM, GPU utilization, CPU time, artifact hash, and image-difference score against CPU output.
- [ ] Run the suite while one inference request is active; report inference latency impact and prove the VRAM reserve is respected.
- [ ] Add only the backend modes that passed the P1 gates to server capability status and documentation.

**Gate:** Performance claims have reproducible measurements on the actual node; all inference and output-integrity checks pass.

### Task 8: Add procedural graphics and spatial 2.5D (P2)

**Files:** Graphics artifact schema extension, procedural skill handlers, Remotion artifact adapter, seeded-render tests, and examples.

- [ ] Add `graphics.procedural` for bounded seeded patterns and `graphics.texture` for deterministic textures/surfaces. Inputs declare complexity limits and frame ranges.
- [ ] Extend `motion.camera` with bounded parallax/depth layers while preserving its existing 2D transform interface.
- [ ] Extend `motion.choreography` to coordinate reusable objects over a shared frame clock and across scene boundaries.
- [ ] Test a parallax editorial still, a data visualization, and a texture reveal at the target output size. Measure peak VRAM and render speed against P1.

**Gate:** Every feature degrades to an explicit supported 2D fallback; no nondeterministic random source or unbounded particle/layer creation.

### Task 9: Add optional 3D scenes (P3)

**Files:** New graphics backend package, Atom capability registrations, Remotion adapter, pinned JS dependencies, licensing notices, GPU examples, and backend tests.

- [ ] Prototype Three.js WebGL first; use React Three Fiber only if it composes more simply with Remotion and does not require generating new project code for each render.
- [ ] Add `graphics.3d`, `graphics.material`, `graphics.lighting`, and `motion.scene` as validated capability implementations over a shared scene artifact, not as independent render services.
- [ ] Register WebGPU only after confirming it is available in the exact Windows Chrome/driver configuration; provide WebGL2 or 2D fallback.
- [ ] Render two reference scenes (a product object and a layered data object) with deterministic camera/light seeds; record GPU utilization, VRAM, timing, and visual contact sheets.
- [ ] Verify third-party licenses and notices before pinning dependencies; current project requirements prohibit paid services.

**Gate:** 3D is reported `ready` only on validated hosts; unsupported machines keep using P1/P2 skills without startup errors.

### Task 10: Add advanced shaders/particles and evaluate cinematic rendering (P4/P5)

**Files:** New optional effect modules, capability schemas, GPU regression fixtures, resource limits, and technical decision record.

- [ ] Evaluate GLSL/WebGL effects first for specific reusable operations such as bloom, displacement, blur, and particles; expose each as a bounded artifact operator.
- [ ] Keep shader source as reviewed/pinned Atom implementation, not user-provided executable code. Set pixel, layer, frame, and timeout ceilings.
- [ ] Compare each effect with a CPU fallback and measure VRAM/inference impact; remove experiments that fail the visual or performance gate.
- [ ] Evaluate Blender/CUDA/OptiX only as a separate documented feasibility experiment after P3. Do not register it as a production skill unless cold start, deployment size, Windows lifecycle, licensing, and measured output justify it.

**Gate:** Every registered P4/P5 operation has rendered evidence and sustained-run measurements; unverified operations remain clearly `unavailable`.

## Plan B — coordinator-first renderer architecture

Plan B implements the same capability set and gates but moves common resource/lifecycle work ahead of individual renderers. Use it if the intended server workload includes multiple clients, simultaneous inference and graphics requests, or multiple rendering backends in the near term.

### Task 1: Map Atom Server contracts and establish the same fixed CPU baseline

Follow Plan A Task 1. Record the exact current server file map before any code changes. Do not modify the public API or Media Factory.

### Task 2: Define one server-managed GPU job contract and coordinator

**Files:** Existing server job/capability executor, internal resource manager, job/result schema, lifecycle tests, and OTEL instrumentation.

- [ ] Define internal `GpuJobRequest` and `GpuJobResult` types with renderer, memory estimate, timeout, deterministic input artifact, output manifest, actual device, sampled VRAM/utilization, fallback, and trace context.
- [ ] Implement a single bounded queue with one GPU graphics slot, one inference reserve, cancellation, process cleanup, and CPU fallback. The coordinator is an internal server module/process only; it has no new listener, port, or public API.
- [ ] Add admission tests for low VRAM, running inference, queue saturation, timeout, cancellation, renderer crash, missing NVIDIA driver, and host shutdown.
- [ ] Add one job span and child spans for admission, render, encode, validation, and cleanup, using the existing trace exporter.

**Gate:** Test jobs cannot make the server unavailable, leak a worker, or displace inference.

### Task 3: Implement a long-lived renderer worker with the current Remotion backend

**Files:** Renderer worker lifecycle, Remotion adapter, health/readiness integration, startup/shutdown tests, and a diagnostic composition.

- [ ] Run the renderer as an Atom Server-managed child process with pinned Remotion/Chrome versions and clean stdin/stdout/error handling. Restart only that child on a recoverable worker fault.
- [ ] Verify Windows Chrome GPU backend selection on startup without treating successful context creation as proof of accelerated drawing. Save `remotion gpu`/browser backend evidence for diagnostic logs.
- [ ] Render fixed CPU, GPU-browser, and NVENC samples independently. Report composition and encode timings separately.
- [ ] Keep `auto` on the CPU-compatible path until measured results pass Plan A Task 4's visual and resource gates.

**Gate:** Renderer restart does not restart Atom Server or model services; each render record identifies actual hardware use.

### Task 4: Introduce renderer-neutral graphics artifacts

**Files:** Shared graphics schema package, artifact validator, deterministic serializer, examples, schema tests, and trace manifest mapping.

- [ ] Define `atom.graphics-scene/v1` independent of Remotion or Three.js, with layers, source references, paths, masks, fills, typography zones, timing, z-order, seed, output geometry, and capability requirements.
- [ ] Keep renderer-specific settings in a namespaced `backend_options` object, validate it against a backend schema, and reject unknown operations.
- [ ] Add artifact validation for deterministic serialization, path containment, trusted font/image sources, resource ceilings, and frame bounds.
- [ ] Add stable artifact hashes and output lineage to the coordinator trace.

**Gate:** The same artifact validates before any backend is selected and has no backend-only required fields in its core schema.

### Task 5: Implement vector, image, text, and motion backends (P1)

**Files:** Capability registry adapters, SVG renderer, image composition backend, Remotion motion adapter, sample scenes, and tests.

- [ ] Implement and register `graphics.vector`, `graphics.image`, existing `motion.typography`, `motion.transition`, and `motion.composition` through the shared artifact contract.
- [ ] Execute each capability independently through the existing Atom request path; compose them through a single job request and one final Remotion render.
- [ ] Use a CPU artifact path for operations where GPU does not improve latency or quality. Use the coordinator only when the renderer requests GPU resources.
- [ ] Test layer ordering, text bounds, path validity, deterministic transitions, repeated outputs, and Remotion handoff.

**Gate:** The P1 artifact suite runs as independent and composed requests; output evidence and traces expose the same input-to-output lineage.

### Task 6: Validate GPU performance, inference isolation, and worker stability (P1)

**Files:** Coordinator stress tests, benchmark runner, status capability mapping, operational guide, and comparison report.

- [ ] Run the same minimum 5-run CPU/GPU benchmark and active-inference contention test specified in Plan A Task 7.
- [ ] Add a repeated-render test that checks stable memory after worker warm-up, bounded memory growth, crash recovery, and no stale temporary outputs.
- [ ] Configure per-node worker concurrency and memory reserve from measurements; use conservative defaults for the RTX 5060 8 GB class.
- [ ] Publish only backend states and performance claims supported by those runs.

**Gate:** Worker is stable over repeated workloads and inference remains within the measured latency budget.

### Task 7: Add P2 procedural graphics and spatial motion

Follow Plan A Task 8, executing all work through the coordinator and shared artifact format. Add exact capability/version metadata to every artifact and measure queue wait separately from execution time.

### Task 8: Add P3 3D backend

Follow Plan A Task 9. Treat Three.js WebGL as the first experiment and WebGPU as optional. Confirm Chrome/driver support and preserve WebGL2/2D fallback. The 3D backend must not add a new server or alter the external Atom API.

### Task 9: Add P4/P5 only after the coordinator proves resource controls

Follow Plan A Task 10. Enable shader or cinematic capabilities only after workload admission, memory ceilings, worker recovery, visual evidence, and license review all pass.

## Research and compatibility notes

- The repository's renderer pins Remotion 4.0.548. Remotion documents GPU selection through `--gl`; for Remotion 4, ANGLE is the desktop recommendation for WebGL/WebGPU work, while the default path is preferred when a composition does not use those APIs. Linux cloud examples use a different Chrome/GL setup, so do not copy them to this Windows node. Verify the actual Chrome/driver path first: [Remotion GL options](https://www.remotion.dev/docs/gl-options), [Chrome mode](https://www.remotion.dev/docs/options/chrome-mode).
- Remotion's hardware-acceleration option selects a hardware video encoder where available; it does not prove that the composition itself rendered faster on the GPU. Measure render and encode phases separately: [Remotion hardware acceleration](https://www.remotion.dev/docs/options/hardware-acceleration).
- The current Remotion package has a special license rather than an OSI license. Remotion's current license terms distinguish free use for individuals/small companies from paid company licensing and describe automated rendering terms. Before production use by GLYFO LABS LLC or offering the renderer to other Atom users, verify the terms that apply to the pinned version and deployment model: [Remotion license](https://www.remotion.dev/docs/license), [license pricing](https://www.remotion.dev/docs/license/pricing), [terms](https://www.remotion.dev/docs/terms). This is a dependency gate because the requirements prohibit adding paid services.
- Three.js and React Three Fiber are currently MIT-licensed; Skia Canvas is MIT-licensed. Verify exact pinned versions, transitive dependencies, and notices before adoption: [Three.js](https://github.com/mrdoob/three.js), [React Three Fiber](https://github.com/pmndrs/react-three-fiber), [Skia Canvas](https://github.com/samizdatco/skia-canvas).
- Three.js describes WebGPU as its next-generation renderer with a WebGL 2 fallback. Treat that fallback as a compatibility route to validate on the actual machine, not as proof that WebGPU is available: [Three.js WebGPU renderer](https://threejs.org/manual/pages/webgpurenderer).

## Recommendation and implementation order

Start with **Plan A**, Tasks 1–7. It tests if a GPU path improves Atom's actual graphics workload while keeping server/model behavior safe. If the measurements show concurrent demand or unacceptable queue wait, switch to Plan B before P2. Continue through P2, P3, and P4/P5 one group at a time; leave any group unregistered if its acceptance gate fails.

## Out of scope for this implementation plan

- Changes to Media Factory or newsletter production stages.
- A second server or a new public port/API.
- GPU video generation models; this plan is for reusable graphics and motion artifacts.
- Unmeasured claims that Remotion CSS/SVG is GPU accelerated.
- WebGPU/3D/shaders/Blender as enabled production capabilities before their gates pass.
- Any paid service or license purchase without a separate decision.
