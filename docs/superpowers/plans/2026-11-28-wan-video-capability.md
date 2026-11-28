# Wan Video Capability Implementation Plan

> **For agentic workers:** Implement this plan inline because the user explicitly requested implementation.

**Goal:** Make Wan 2.1 T2V 1.3B and its public companion files download and validate during Windows `atom start`, then expose text-to-video through the paired Mac CLI.

**Architecture:** Pin the video model artifacts by immutable Hugging Face revisions, expected sizes, and SHA-256 checksums in `atom.json`. Extend the existing stable-diffusion.cpp deployment and authenticated Atom API, using its native asynchronous video job endpoint; expose the result as a saved WebM through `atom video`.

**Tech Stack:** Python standard library, PowerShell package, stable-diffusion.cpp native HTTP API, Hugging Face public artifacts.

## Global Constraints

- `atom start` provisions every configured capability without an account or token.
- The node verifies each download against a pinned SHA-256 checksum.
- Video generation uses Wan 2.1 T2V 1.3B Q4 and does not accept a source image.
- Keep the existing stable-diffusion.cpp image runtime and public CLI behavior.

---

### Task 1: Register and download the video profile

**Files:**
- Modify: `atom.json`
- Modify: `atom.py`

- [ ] Add pinned generator, UMT5 encoder, and Wan VAE components.
- [ ] Add `DeploymentManager.deploy_video_stack()` with path, checksum, size, disk-space, and GGUF validation.
- [ ] Call video deployment from `prepare_services()` and record readiness in bootstrap state and logs.

### Task 2: Expose authenticated video generation

**Files:**
- Modify: `atom.py`

- [ ] Add `/video` route using the native asynchronous video job API.
- [ ] Select recipe `wan21-t2v` and pinned local component paths.
- [ ] Poll the runtime job and return validated WebM Base64 with model and frame metadata.

### Task 3: Add Mac CLI and documentation

**Files:**
- Modify: `atom_client.py`
- Modify: `README.md`

- [ ] Add `atom video PROMPT --output FILE` with short default 480p settings.
- [ ] Enlarge response limits and timeout for encoded video.
- [ ] Document the fifth capability, disk use, public model sources, and command.

### Task 4: Validate implementation

**Files:**
- Inspect: changed files and working tree

- [ ] Check Python syntax and JSON parsing.
- [ ] Review diff for accurate pinning and no accidental changes.
