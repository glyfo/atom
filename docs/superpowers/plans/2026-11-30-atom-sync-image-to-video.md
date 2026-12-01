# Atom release sync and image-to-video implementation plan

> **For agentic workers:** Execute this plan inline. The user authorized implementation in the current session. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the Atom CLI, Windows server, installer, Homebrew formula, and README aligned while adding GPU image-to-video generation with Wan VACE.

**Architecture:** Preserve text-to-video as the default profile and add a separately provisioned Wan 2.1 VACE profile for requests that include an input image. The CLI sends a validated image as base64 to the Windows server, which selects VACE and stable-diffusion.cpp's native `init_image` field. Bump client and server versions independently, update packaging and documentation, and keep the existing local FFmpeg pan-and-zoom utility distinct from GPU video generation.

**Tech Stack:** Python 3.10+, stable-diffusion.cpp `master-1154-3d0df00`, Wan 2.1 VACE 1.3B Q4_K_M, Hugging Face pinned artifacts, Homebrew Ruby formula, PowerShell installer.

**Workflow skills:** `writing-plans` defined the implementation sequence; `technical-writing` and `unslop` guided the README and trace documentation. The Qodo review skill was checked, but its CLI is not installed in this environment.

## Global Constraints

- Keep CLI and server versions independent because Homebrew and the Windows installer have separate release lifecycles.
- Keep the existing Wan T2V profile and `atom video` behavior when no input image is supplied.
- Do not claim GPU output quality or readiness until the Windows RTX 5060 node runs the image-to-video workload.
- Do not commit generated `atom-smoke/` or `atom-skills-test/` artifacts.
- Preserve pre-existing local work that is unrelated to this task.

---

### Task 1: Synchronize package metadata

**Files:**
- Modify: `atom.py`
- Modify: `atom_client.py`
- Modify: `install.ps1`
- Modify: `Formula/atom.rb`
- Modify: `.gitignore`

**Interfaces:**
- Server reports `atom-server 0.4.22` and installer selects `server-v0.4.22`.
- CLI reports `atom-cli 0.5.26` and Homebrew formula selects `cli-v0.5.26`.
- Homebrew installs every Python module imported by `atom_client.py`.

- [x] Update independent package versions and the Windows installer tag reference.
- [x] Make Homebrew ignore both generated inference-test output directories.
- [x] Update both Homebrew formula copies and verify the downloaded GitHub source archive digest after the CLI tag exists.

### Task 2: Add the pinned GPU image-to-video profile

**Files:**
- Modify: `atom.json`
- Modify: `atom.py`

**Interfaces:**
- `video.image_to_video_profile` names `wan21-vace-1.3b-q4km`.
- The VACE profile uses recipe `wan21-vace`, the pinned Q4_K_M diffusion model, and the already pinned UMT5 encoder and Wan VAE.
- `POST /video` accepts optional `init_image` as base64 PNG or JPEG and uses VACE only when this field is present.
- `GET /video/status` reports readiness for both text-to-video and image-to-video.

- [x] Register the VACE model with immutable Hugging Face revision, SHA-256, byte size, destination, and Apache-2.0 license.
- [x] Provision every registered video profile and retain profile-specific component paths in server state.
- [x] Validate image bytes, format, and encoded request size before native inference.
- [x] Select `wan21-vace` for image-conditioned video and preserve `wan21-t2v` for text-only video.
- [x] Keep legacy server state readable while adding profile-specific readiness.

### Task 3: Expose the image-to-video path in the CLI

**Files:**
- Modify: `atom_client.py`

**Interfaces:**
- `atom video "..." --input-image frame.png --output clip.webm` sends `frame.png` as the initial frame.
- `atom test all --profile benchmark` uses the generated image from the same run as the video input.
- Quick validation remains text-to-video so it stays a short service check.

- [x] Add image-path validation and bounded base64 encoding to `generate_video`.
- [x] Add `--input-image` to `atom video`.
- [x] Feed the per-run benchmark image into the benchmark video request and record its checksum in the trace.
- [x] Keep local FFmpeg pan-and-zoom output labeled as a deterministic local effect, not AI video generation.

### Task 4: Update user guidance

**Files:**
- Modify: `README.md`
- Modify: `docs/test-traces.md`

**Interfaces:**
- README lists the distinct CLI and server versions, text-to-video and image-to-video workflows, and the GPU requirement.
- Trace documentation identifies the initial-image artifact and checksum for benchmark video spans.

- [x] Document the command and the image formats accepted by `--input-image`.
- [x] State the added disk requirement and that image-to-video is a GPU workload.
- [x] Explain that generated trace checks validate files and request flow, not visual quality.

### Task 5: Validate and synchronize release sources

**Files:**
- Review: `atom.py`, `atom_client.py`, `atom.json`, `install.ps1`, `Formula/atom.rb`, `README.md`, `docs/test-traces.md`

- [x] Run Python syntax checks and validate `atom.json`; both passed. The unit suite was not run.
- [ ] On the Windows RTX 5060 node, run `atom video "A climber steps forward as snow blows across the ridge" --input-image frame.png --width 768 --height 432 --frames 49 --fps 16 --steps 20`, then inspect the clip and timing. The node is reachable, but still runs server `0.4.21`; image-to-video is blocked until the server is updated to `0.4.22` and `atom start` provisions VACE.
- [x] Publish the CLI and server tags and update the Homebrew source checksum to the downloaded CLI archive.
- [x] Push the synchronized source and Homebrew tap metadata. GPU quality validation remains a separate hardware-dependent step.

### GPU validation status

The image-to-video path is implemented and released. The Windows node is reachable and reports an NVIDIA GeForce RTX 5060 Laptop GPU with 8,151 MiB VRAM, but the installed Atom server is `0.4.21` and `image-to-video` reports `blocked`. The CLI preflight rejected an image-to-video request before inference with “Image-to-video is not ready. Run atom start on the Windows server.” Update Windows to `server-v0.4.22`, run `atom start`, confirm `atom skill list` reports image-to-video ready, then run the Task 5 workload and inspect the output. Runtime, output quality, and GPU compatibility for VACE are not yet validated.
