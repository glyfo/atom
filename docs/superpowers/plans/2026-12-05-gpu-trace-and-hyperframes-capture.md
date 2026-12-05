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
- [ ] Render one short GPU-browser composition with WebGL and NVENC; inspect Producer logs for absence of a `drawElement` failure/fallback and validate the returned MP4 after Windows installs Server 0.4.34.

### Task 3: Version, release, and verify

**Files:**
- Modify: `atom_client.py` client version and `Formula/atom.rb`
- Modify: `atom.py` server version
- Modify: versioned documentation and release metadata as required
- Sync: `glyfo/homebrew-atom` tap from `Formula/atom.rb`

- [x] Select CLI 0.5.40 and Server 0.4.34 from the current release tags.
- [ ] Run all release checks, Homebrew audit, and formula test.
- [x] Publish tags/releases (`cli-v0.5.40`, `server-v0.4.34`). Update the tap from the repository formula after the root formula checksum commit.
- [ ] Install the CLI update locally and verify both published package versions.
- [ ] Run `atom test gpu --runs 1` to verify the new response archive; do not run video diffusion (node currently unreachable at 192.168.1.6:9077).
- [ ] Run a short `remote.gpu` HyperFrames composition and verify actual browser renderer, encoder, capture mode, and decoded MP4 after server installation.
- [ ] Confirm `atom status` returns all expected services and capabilities to ready after a short text request.
