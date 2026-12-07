# Atom HyperFrames GPU Service Implementation Plan

> **For agentic workers:** Follow the tasks in order. Preserve Atom's existing API, skill registry, Factory line, and artifact contract.

**Goal:** Run HyperFrames compositions on the Windows Atom Server through managed HyperFrames Producer services, using CPU or GPU execution as selected.

**Architecture:** Package the pinned `@hyperframes/producer` alongside the existing HyperFrames CLI and run its official HTTP servers on loopback as Atom-owned CPU and GPU services. Atom's authenticated `/skills/run` endpoint accepts a bounded portable project archive, stages it in the Producer's confined project directory, submits it to the selected Producer, verifies the returned MP4, and returns it through the existing remote skill client. The CPU Producer forces software rendering; the GPU Producer forces hardware browser rendering and requests hardware video encoding only when NVENC is detected. Keep Factory stage and artifact names stable.

**Tech Stack:** Node.js 22.20.0, HyperFrames 0.10.15, `@hyperframes/producer` 0.10.15, Chromium, FFmpeg, Python 3.10+, PowerShell 5.1+, existing Atom bearer-authenticated HTTP API.

## Global Constraints

- Reuse HyperFrames Producer's official render service; do not create a second render engine or cloud dependency.
- Keep the Producer listener on `127.0.0.1`; public access goes only through Atom's authenticated API.
- Keep local CPU, remote CPU, browser GPU, and FFmpeg hardware encoding independently selectable and reported.
- Do not report Three.js, WebGL, shader rendering, or NVENC as ready unless the relevant Producer render probe confirms it.
- Do not introduce any Remotion runtime or rendering code on the Atom Server.
- Keep `newsletter-to-video`, `scene-render`, and `rendered-video` identifiers unchanged.

---

### Task 1: Pin the official Producer runtime

**Files:**
- Modify: `hyperframes/package.json`
- Modify: `hyperframes/package-lock.json`

- [ ] Add exact dependency `@hyperframes/producer: 0.10.15` and regenerate the lock.
- [ ] Run `npm ci --prefix hyperframes` and verify the CLI and Producer resolve at 0.10.15.

### Task 2: Add the managed local Producer service

**Files:**
- Create: `hyperframes/server.mjs`
- Create: `server_hyperframes.py`
- Modify: `atom.py`
- Test: `tests/test_atom.py`

- [ ] Start CPU and GPU Producer instances through the official `startServer()` API on loopback with bearer auth, one concurrent render each, confined temporary project/render directories, and explicit software/hardware browser modes.
- [ ] Add readiness and shutdown management to Atom's existing server lifecycle; report software render, browser GPU, and NVENC separately.
- [ ] Expose a single `hyperframes.render` skill with `remote.cpu` and `remote.gpu` providers through `/skills` and `/skills/run`; reject a GPU selection if hardware WebGL is unavailable.
- [ ] Bound archive size, file count, expanded size, paths, output size, duration, and render timeout; verify MP4 metadata before returning it.
- [ ] Test service lifecycle, invalid archives, hardware unavailable, successful render response handling, timeout cleanup, and authorization using mocks.

### Task 3: Install server runtime and browser

**Files:**
- Modify: `install.ps1`
- Modify: `atom.json`
- Modify: `atom.py`
- Modify: server version checks in `atom_client.py`

- [ ] Download Node.js 22.20.0 Windows x64 with its pinned SHA-256 into Atom's private runtime directory.
- [ ] Install the lockfile-pinned npm packages, install the matching HyperFrames browser, and configure the Producer service on loopback.
- [ ] Preserve the existing Playwright Chromium installation used by `motion.image`.
- [ ] Bump the server version and make the client fail clearly when an older server lacks this service.

### Task 4: Route explicit remote rendering through the service

**Files:**
- Modify: `media_hyperframes.py`
- Modify: `media_render.py`
- Modify: `atom_client.py`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json` only if the existing invocation cannot pass an explicit provider.
- Test: `tests/test_media_hyperframes.py`, `tests/test_media_render.py`, `tests/test_factory_cli.py`

- [ ] Add explicit `local.cpu` and `remote.gpu` selection without changing Factory line, stage, or artifact identifiers.
- [ ] Reuse the existing scene-render project adapter; zip only portable project files, and send the archive through Atom's authenticated remote skill contract.
- [ ] Keep local CPU rendering available; never silently fall back from a requested GPU render.
- [ ] Return execution location, HyperFrames version, browser renderer, encoder, duration, and resource measurements with the existing rendered-video manifest.

### Task 5: Validate against the Windows GPU node

**Files:**
- Modify: `docs/hyperframes.md`
- Modify: `docs/superpowers/plans/2026-12-04-hyperframes-gpu-service.md`

- [ ] Verify `GET /skills` reports the Producer service and hardware probes accurately.
- [ ] Render a portable composition containing Three.js/WebGL shader content on the Windows GPU, inspect actual output frames, and independently verify GPU utilization.
- [ ] Test NVENC separately; do not infer encoding acceleration from browser GPU rendering.
- [ ] Run the existing CPU render path and full Factory definition checks to confirm backwards compatibility.
- [ ] Record tested and unsupported GPU features; do not claim the service ready until Windows evidence exists.
