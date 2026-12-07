# Atom Server resource tuning and GPU evidence

## Goal

Use the Windows RTX 5060 Laptop (8 GB) effectively for text, still-image generation, and HyperFrames while keeping image generation reliable. Record enough evidence to compare server versions without treating a successful HTTP response as proof of good performance or visual quality.

## Baseline already observed

- On server 0.4.32, text, code, decision, and extraction requests completed.
- An image request failed when stable-diffusion.cpp reported about 205 MB free and needed about 1,082 MB for the next allocation.
- Earlier llama.cpp logs showed high token throughput, but text CUDA status remained `unknown` because the server did not emit current-process layer-placement evidence.
- No GPU video workload is part of this plan.

## Resource policy

1. GPU still-image generation has priority. An image waits for an already-running GPU operation to finish; once queued, new GPU inference, image-motion, and HyperFrames GPU work waits. CPU-only HyperFrames rendering remains independent.
2. Start stable-diffusion.cpp before llama.cpp. Before a queued image starts, stop only an Atom-owned llama.cpp process, wait for its VRAM to be released, and reload it on the next text request. Never terminate an unowned process.
3. Keep the image text encoder and overflow weights on CPU, and let stable-diffusion.cpp size GPU allocations from live free VRAM.
4. Do not use an idle timer. Unload llama.cpp only when an image request passes the admission gate; the next text request starts it on demand. The image trace records stop latency and free VRAM before generation so this tradeoff can be measured.
5. Do not run GPU video generation.

## Phases

### Phase 0 — Comparable evidence

- Capture the known 0.4.32 failure as the baseline record and identify missing fields as unavailable rather than zero.
- Add `atom test gpu`: fixed synthetic text/decision/extraction workloads plus five fixed-seed still-image prompts, one run by default and sequential execution.
- Write output only to a user-selected directory outside the Atom source checkout. Include images, `manifest.json`, `trace.json` in OTLP JSON, and a concise `README.txt`.
- Each request span records prompt/template, full text/JSON response or image file/hash, model/profile, requested seed and dimensions, wall/server latency, reported tokens, tokens/sec when supplied, sampled GPU utilization and VRAM, and per-process attribution when Windows exposes it.
- Capture before/after node snapshots: GPU/driver/VRAM, RAM, service versions, CUDA layer-placement evidence, image reserve, queue state, and bootstrap/service startup timings.
- No prompt or generated content is written to Windows operational logs. The local benchmark folder contains synthetic prompts and is retained by the operator.
- Distinguish deterministic contract checks from visual quality review. A valid PNG is not a visual-quality score.

### Phase 1 — Bounded text runtime tuning

- Keep the existing CUDA fit behavior, but apply a per-model profile from `atom.json`: context 8192, one parallel slot, flash attention on, and Q8 KV cache only after the pinned b12835 executable confirms those flags at startup.
- Keep multimodal projector placement explicit per model. Do not disable projector use for d1 or NuExtract.
- Preserve an easy rollback by changing the per-model config without changing the API or model artifacts.
- Record exact effective flags, chosen fit target, current model, actual offloaded layers/device, process PID, startup latency, token counts, prompt/decode rates, and request latency.
- Compare the same synthetic prompts and deterministic checks before/after. Keep Q8/flash settings only if all workloads remain valid and memory or latency improves.

### Phase 2 — Image runtime and request sizing

- Confirm `--max-vram 0`, CPU offload, and VAE tiling against the exact pinned stable-diffusion.cpp binary before enabling each option.
- Keep CPU text-encoder placement. Add explicit seed forwarding and fixed 512 × 512, 8-step diagnostic images; production image dimensions remain caller-controlled within the current API limits.
- Sample GPU and per-process memory through each image job. Record resolved seed if the backend returns it, bytes/hash, elapsed time, and image profile.
- Compare five fixed prompts with a contact sheet. The benchmark reports technical generation evidence; a human reviews composition, detail, and prompt adherence.

### Phase 3 — Shared GPU budget

- Use the server's existing admission gate and runtime locks. Do not add another server or scheduler.
- Keep the image service resident. Unload Atom-managed llama.cpp immediately before image generation, then let the next text request start it on demand.
- Let CPU HyperFrames work overlap. Serialize GPU-intensive HyperFrames and motion against image requests and enforce the configured reserve before starting them.
- Keep the current model-switching behavior for text, decisions, and extraction; serialize model changes and inference through llama.cpp's existing lock.

### Phase 4 — Model allocation decisions

- Compare LFM3, d1, and NuExtract only on their intended tasks with the fixed deterministic checks and captured VRAM/latency.
- Change task-to-model assignments only when an alternative passes the same task checks. Do not infer quality from token speed alone.
- Defer model replacement until these measurements identify a concrete memory bottleneck.

### Phase 5 — Release gate

- Add unit coverage for configuration-to-argv mapping, seed validation, GPU telemetry aggregation, and trace schema.
- Run local CLI/server checks; then install the new server on Windows and run `atom test gpu --runs 1` (no GPU video). Compare its manifest and OTLP trace to the baseline.
- Publish independent CLI and server versions only after the fixed workload completes and the image artifacts are visually reviewed.

## Acceptance

- Image requests are admitted ahead of new lower-priority GPU work and no longer fail merely because a queued Atom text/HyperFrames job starts first.
- Text runtime is fitted after the image service is initialized, preserving a live VRAM reserve.
- Status reports `gpu` only with current-process offload evidence; process-query limitations appear as unavailable, never as fabricated zero usage.
- `atom test gpu` yields a self-contained, comparable manifest and OTLP trace with request timings, token rates where reported, GPU samples, and image artifact hashes.
- No GPU video requests are generated.
- Performance claims are based on before/after measurements; visual quality claims require image review.

## Constraints

- Preserve Atom APIs, model/runtime pins, existing HyperFrames integration, and CLI/server package separation.
- Keep all generated test assets outside the Atom source checkout.
- Do not enable unverified backend flags or silently fall back from a requested GPU path.

## Implementation status (2026-12-05)

- Implemented in server source `0.4.33`; the Windows node has not yet installed this build, so GPU performance improvement is not yet measured.
- Implemented image-priority admission, safe unload of Atom-managed llama.cpp before image work, lazy text restart, and separate memory thresholds for text reserve (2304 MB) and image admission (1280 MB).
- Implemented version-specific flag checks using each pinned runtime's `--help`; unsupported options are skipped and recorded. VAE tiling is enabled only when the pinned stable-diffusion.cpp exposes it.
- Implemented request GPU samples, process attribution when available, resource-policy data in OTLP spans, and `atom test gpu` outputs outside the checkout.
- Server/HyperFrames unit suite: 100 tests passed. No GPU inference or GPU video run was made from this development host.
- Next measurement: install Server 0.4.33 and CLI 0.5.39, then run `atom test gpu --runs 1 --output-dir /Users/alex/agents/atom-gpu-0.4.33`. Compare the trace and five image files to the 0.4.32 baseline; run no GPU video.
