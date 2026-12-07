# Server GPU contention and image priority implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep Atom Server image generation responsive on the 8 GB RTX 5060 while retaining GPU acceleration for text and HyperFrames when available.

**Architecture:** Keep the existing Atom API, llama.cpp runtime, stable-diffusion.cpp runtime, and HyperFrames Producer. Let llama.cpp automatically fit its GPU layers while reserving VRAM for image work, let stable-diffusion.cpp use live VRAM and CPU weight offload, and give queued image requests priority over new GPU workloads. Capture CUDA layer-placement and per-process GPU memory evidence in server diagnostics.

**Tech Stack:** Python 3.12, llama.cpp b12835 CUDA runtime, stable-diffusion.cpp master-1154-3d0df00, HyperFrames Producer 0.10.15, NVIDIA `nvidia-smi`.

## Global constraints

- Keep all server changes in Atom Server and preserve its existing API contracts.
- Keep image generation on the RTX when its live memory budget allows it.
- Do not run GPU video tests or add a video generation workload to validation.
- Keep HyperFrames CPU and GPU providers independently available.
- Do not report text CUDA acceleration as active without current-process evidence.
- Keep all generated diagnostics under `/Users/alex/agents/`, outside the Atom repository.

---

### Task 1: Add image-priority GPU admission

**Files:**
- Create: `server_gpu.py`
- Modify: `atom.py: AtomHTTPServer`, `/image`, `/skills/run`, and inference handlers

**Interfaces:**
- `GpuAdmissionGate.image()` admits one image job immediately, including while a lower-priority job is active.
- `GpuAdmissionGate.background()` delays new text and HyperFrames GPU jobs while an image is active or queued.
- Existing `inference_lock`, `graphics_lock`, and `media_render_lock` continue to protect their current responsibilities.

- [x] Add a condition-based gate with image priority. A queued image waits for currently running GPU work; new GPU inference, motion, and HyperFrames work waits until the image completes.
- [x] Wrap registered text, decision, extraction, and code inference in `background()` while preserving `inference_lock` around llama.cpp model switching.
- [x] Wrap only `remote.gpu` HyperFrames renders and `motion.image` in `background()`. Leave `remote.cpu` HyperFrames renders outside the GPU gate.
- [x] Route `/image` and `image.generate` through `image()` and stop acquiring `inference_lock` for image generation.
- [x] Keep stable-diffusion image requests serialized with a dedicated image lock. No GPU video workload was added.

### Task 2: Let llama.cpp use CUDA with an image-memory reserve

**Files:**
- Modify: `atom.py: DEFAULT_CONFIG`, `start_managed_runtime`, and `llama_acceleration_status`
- Modify: `atom.json: gpu policy`

**Interfaces:**
- `gpu.image_reserve_memory_mb` controls the free-memory target llama.cpp preserves for image inference.
- `start_managed_runtime()` leaves `--n-gpu-layers` unset when GPU use is enabled, so llama.cpp auto-fits GPU layers against live hardware.

- [x] Replace hard-coded `--n-gpu-layers 99` with `--fit on --fit-target <image_reserve_memory_mb>` when GPU is enabled.
- [x] Use `--n-gpu-layers 0 --fit off` when GPU inference is disabled.
- [x] Start llama.cpp at verbosity level 4 so the active process log includes layer-placement evidence used by Atom's CUDA status parser.
- [x] Keep the existing log-offset check so old CUDA lines cannot mark a new process as accelerated.
- [x] Store the chosen fit target in runtime process state without storing prompts or request content.

### Task 3: Make stable-diffusion.cpp use live VRAM

**Files:**
- Modify: `atom.py: start_image_runtime`
- Modify: `atom.json: gpu policy`

**Interfaces:**
- `start_image_runtime()` keeps the existing CUDA compute backend and CPU parameter offload, and adds a live device-memory budget.

- [x] Preserve `--offload-to-cpu`, CPU text-encoder placement, and diffusion flash attention.
- [x] Add `--max-vram 0` so the pinned stable-diffusion.cpp runtime sizes allocations from current free VRAM.
- [x] Log the memory policy when Atom starts the image runtime.
- [x] Keep the image API's structured `gpu_busy` error and include available memory and the configured threshold.

### Task 4: Attribute GPU memory to server processes

**Files:**
- Modify: `atom.py: nvidia_info`, `discover_system`, and GPU status output

**Interfaces:**
- `nvidia_info()` returns device totals plus a best-effort list of compute PIDs and memory use. Unsupported WDDM process queries return an explicit unavailable marker.

- [x] Query `nvidia-smi --query-compute-apps=pid,process_name,used_memory` with a short timeout.
- [x] Correlate returned PIDs with Atom's recorded llama.cpp, stable-diffusion.cpp, and HyperFrames processes.
- [x] Add best-effort per-process attribution to `atom status --details`; do not label unattributed memory as an external application.
- [x] Include live free memory, fit target, active image count, queued image count, and background GPU count in operational status.

### Task 5: Document the server's resource policy and package version

**Files:**
- Modify: `atom.py: SERVER_VERSION`
- Modify: `docs/hyperframes.md` or the existing server operations guide
- Modify: `docs/superpowers/plans/2026-12-05-llama-cuda-runtime-and-verification.md`

- [x] Bump the independent Atom Server version to `0.4.33` for this behavior change.
- [x] Document that image work has priority, text auto-fits around reserved image VRAM, and HyperFrames GPU admission waits behind queued image work.
- [x] Document that HyperFrames CPU rendering remains available during image work.
- [x] Record the limitation that an already-running GPU job is allowed to finish before an image request starts; no workload is forcibly terminated.

## Validation commands

Run these after installation on the Windows node. They do not generate video:

```powershell
atom status --details
atom text "Reply with exactly: CUDA check passed."
atom image "A detailed editorial photograph of a vineyard at sunrise" --output C:\Users\Public\atom-image-check.png --width 512 --height 512 --steps 8
```

Expected evidence:

- `text_acceleration.status` is `gpu`, and `offloaded_layers` identifies the current llama.cpp process.
- GPU status attributes memory to known Atom PIDs where Windows exposes the process query.
- The image request succeeds without a CUDA workspace-capacity error.
- The image response and run logs report the selected NVIDIA device and measured GPU memory.
- A new text request succeeds after image generation.

## Self-review

- The unknown status is addressed by enabling the llama.cpp verbosity level that emits layer-offload lines and retaining current-process log offsets.
- The observed image allocation failure is addressed with CPU parameter offload plus live `--max-vram 0` graph budgeting.
- Text and HyperFrames jobs cannot get ahead of queued images. An already-running HyperFrames GPU job cannot be safely interrupted, so it may overlap an image request; live-memory offload and telemetry handle that case.
- This change does not introduce a new renderer, scheduler service, public endpoint, or external runtime.
