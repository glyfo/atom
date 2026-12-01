# One-pass Atom upgrade and Skills test plan

> **For agentic workers:** Execute this plan inline. The user authorized implementation. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make one Windows server reinstall and one `atom start` provision every remote inference Skill, then let one CLI command test text, code, decision, extraction, image, text-to-video, and image-to-video.

**Architecture:** Bump the server and CLI independently, publish immutable tags, and update the Windows installer and Homebrew formula. The server reports readiness separately for text-to-video and image-to-video. `atom test all` checks server and Skill readiness before spending GPU time, then runs each inference path and saves both video outputs, a manifest, and an OTLP trace.

**Tech Stack:** Python 3.10+, PowerShell 5.1+, Homebrew Ruby formula, unittest, pinned llama.cpp and stable-diffusion.cpp profiles.

**Skills:** Server inference: text generation, code generation, decision, extraction, prompt-to-image, text-to-video, image-to-video. Workflow skills: `writing-plans`, `technical-writing`, and `unslop`.

## Global constraints

- Keep server and CLI versions independent.
- Preserve the existing node identity, network settings, and downloaded model files during reinstall.
- `atom start` provisions every model and runtime profile needed by the seven inference paths.
- `atom test all` must refuse to start until all seven inference paths are ready.
- Keep each test prompt and response in the trace; save generated image, text-to-video, and image-to-video artifacts per run.
- Do not report visual quality as passed based on file existence alone.

---

### Task 1: Report video Skill readiness independently

**Files:** `atom.py`, `tests/test_atom.py`

- [x] Add a shared server helper that checks a registered video profile's ready state and component files.
- [x] Expose `text_to_video` and `image_to_video` in `/status` and `/video/status`.
- [ ] Keep the top-level `video` readiness mapped to text-to-video for older CLI compatibility.
- [x] Add tests for ready and blocked profiles, including a missing VACE artifact.

### Task 2: Test both video paths and preflight all seven Skills

**Files:** `atom_client.py`, `tests/test_atom.py`

- [x] Preflight text, code, decision, extraction, image, text-to-video, and image-to-video before inference; report an actionable server upgrade or `atom start` message on missing readiness.
- [x] Generate separate text-to-video and image-to-video clips in each run.
- [x] Include both timing results, image and video artifact hashes, prompts, input image metadata, and model profile names in the manifest and OTLP trace.
- [x] Make the quick profile use small workloads for both video paths; retain cinematic sizes in the benchmark profile.
- [x] Update mocked tests for request paths, trace spans, output files, and early preflight rejection.

### Task 3: Publish one coordinated upgrade

**Files:** `atom.py`, `atom_client.py`, `install.ps1`, `Formula/atom.rb`, `README.md`, `docs/test-traces.md`

- [x] Bump to `atom-server 0.4.23` and `atom-cli 0.5.27`.
- [x] Point the Windows installer at `server-v0.4.23`.
- [x] Document the one-time order: reinstall Windows server, run the printed `atom start`, connect the Mac client, then run `atom test all`.
- [x] Publish server and CLI tags from the reviewed source snapshot, then update and publish the Homebrew formula with the downloaded archive checksum.

### Task 4: Validate the one-pass workflow

- [x] Run the unit suite and static checks after implementation. `python3 -m unittest discover -s tests` passed all 57 tests; Python compilation, `atom.json` parsing, and `git diff --check` passed.
- [x] Upgrade the Mac CLI to `0.5.27` with the published Homebrew formula.
- [ ] Reinstall the Windows server once at `0.4.23`, then run `atom start`. Atom's HTTP API does not expose a server installer or remote PowerShell, so this install must run on Windows.
- [ ] Confirm all seven Skills report ready after setup.
- [x] Run `atom test all --runs 1` against the current node. The `0.5.27` client stopped before inference because the node still reports `0.4.21`; it wrote a failed manifest and OTLP root trace.
- [ ] After the reinstall, run `atom test all --runs 1` and inspect both video files, the manifest, and trace on the GPU node.
