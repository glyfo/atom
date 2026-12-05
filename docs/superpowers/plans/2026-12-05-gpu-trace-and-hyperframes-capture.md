# GPU Trace and HyperFrames Capture Improvements Implementation Plan

> **For agentic workers:** Implement this plan inline, task by task, and review each change before moving to the next.

**Goal:** Make GPU test evidence easy to inspect and avoid the known failed HyperFrames GPU capture attempt on the Windows node.

**Architecture:** Keep OTLP as the canonical detailed trace and add a compact `responses.json` archive referenced from the GPU manifest. For remote GPU renders, use HyperFrames Producer's supported per-request `forceScreenshot` option while retaining hardware WebGL and NVENC; leave remote CPU render behavior unchanged.

**Tech Stack:** Python 3, unittest, HyperFrames Producer 0.10.15, OTLP JSON, Homebrew formula, GitHub releases.

## Global Constraints

- Use Atom's existing CLI and server packages, contracts, and remote execution path.
- Keep all GPU benchmark artifacts on the CLI machine and outside the Atom checkout.
- Do not request stable-diffusion video generation as part of validation.
- Preserve NVIDIA browser rendering and NVENC for `remote.gpu`.
- Keep the pinned HyperFrames runtime; do not patch vendored Producer code.
- Publish separate CLI and server package versions and synchronize Homebrew from the repo formula.

---

### Task 1: Make GPU benchmark responses directly reviewable

**Files:**
- Modify: `atom_client.py` (`run_gpu_test`, manifest and README generation)
- Test: `tests/test_atom.py` or a focused new `tests/test_gpu_test.py`
- Modify: `docs/test-traces.md`

**Interfaces:**
- `responses.json` uses schema `atom.test.gpu-responses/v1`.
- Each request record contains run number, capability, status, input, complete returned output (with image bytes represented by a local artifact reference), requested/returned model, token usage as reported, and elapsed time.
- `manifest.json` points to `responses.json` and records request count.

- [x] Add tests that cover text, decision, extraction, and image records, including partial token usage and a failed request.
- [x] Run the focused tests; the integration test confirms the archive and manifest links.
- [x] Persist records incrementally so a failed run retains responses collected before failure.
- [x] Keep generated PNG content in existing files; record path, byte size, and SHA-256 in the response archive.
- [x] Update README/docs to describe the relationship between `manifest.json`, `responses.json`, `trace.json`, and PNG artifacts.
- [x] Run focused tests and the full Python suite; focused suites pass, while six unrelated existing Factory tests fail.

### Task 2: Skip the known failing GPU capture route

**Files:**
- Modify: `server_hyperframes.py` (Producer `/render` request and execution manifest)
- Test: `tests/test_server_hyperframes.py`
- Modify: `docs/hyperframes.md`

**Interfaces:**
- For provider `remote.gpu`, send Producer's supported `forceScreenshot: true` option.
- For provider `remote.cpu`, omit `forceScreenshot` and preserve automatic capture selection.
- Record the requested capture mode in the render execution manifest.

- [x] Add tests proving GPU requests force screenshot capture and CPU requests do not.
- [x] Implement the provider-specific request option and manifest field.
- [x] Run the focused HyperFrames tests; all 15 pass.
- [x] Rendered a short GPU-browser composition on Server 0.4.34. Its response manifest reports NVIDIA WebGL, screenshot capture requested, NVENC, a decoded H.264 MP4, and no server-side artifact retention. Producer logs were not returned by the API, so absence of internal fallback warnings was not independently confirmed. Evidence: `/Users/alex/agents/atom-node-validation-20261205/hyperframes-gpu/`.

### Task 3: Version, release, and verify

**Files:**
- Modify: `atom_client.py` client version and `Formula/atom.rb`
- Modify: `atom.py` server version
- Modify: versioned documentation and release metadata as required
- Sync: `glyfo/homebrew-atom` tap from `Formula/atom.rb`

- [x] Select CLI 0.5.40 and Server 0.4.34 from the current release tags.
- [x] Run Homebrew strict audit and formula test. The full Python suite had six unrelated Factory/Media Factory failures, recorded in the release review.
- [x] Publish tags/releases (`cli-v0.5.40`, `server-v0.4.34`). Update the tap from the repository formula after the root formula checksum commit.
- [x] Install the CLI update locally (`atom-cli 0.5.40`) and verify the connected server reports `0.4.34`.
- [x] Run `atom test gpu --runs 1`; the 10 text/image requests passed and wrote response and OTLP trace evidence. No GPU video diffusion was requested.
- [x] Run and inspect a short `remote.gpu` HyperFrames composition; hardware NVIDIA WebGL, screenshot capture, NVENC, and decoded MP4 were confirmed.
- [x] Confirm `atom status` reports all expected services and capabilities as ready after a short text request.
