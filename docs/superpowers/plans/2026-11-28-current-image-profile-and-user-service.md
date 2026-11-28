# Current Image Profile and User Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run Atom as a per-user background service and provision, expose, and validate a current image-generation profile beside the text runtime.

**Architecture:** `atom start` starts Atom and a detached private bootstrap worker, so PowerShell returns immediately. The public initial profile is `z-image-turbo-q4`: the Q4 diffusion GGUF, Qwen3 4B Q4 text encoder, and Comfy-Org VAE. Every component is versioned, licensed, URL- and SHA-256-pinned. The Mac client waits for an authenticated server-owned ready state and proves text plus image inference.

**Tech Stack:** Python 3.10 standard library, Windows Task Scheduler in user scope, llama.cpp, stable-diffusion.cpp, Z-Image-Turbo GGUF profile, PowerShell 5.1.

## Global Constraints

- Windows only; no administrator privilege and no machine-wide Windows service.
- `atom start` returns immediately and never depends on an open PowerShell window.
- Inference servers bind to loopback; only Atom is exposed on the LAN.
- Default image profile is `z-image-turbo-q4`, never SDXL and never video.
- `atom start` must prepare a verified public image profile without a Hugging Face account. A user-scoped Hugging Face token is required only when the selected profile has gated artifacts.
- Each binary or model artifact uses HTTPS, SHA-256 verification, a version, license, and a workspace-contained destination.
- A registry refresh can add new profiles but cannot silently replace the selected one.
- Readiness, status, and inference require the existing Atom bearer token.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `atom.json` | Pinned text/image runtime and profile registry. |
| `atom.py` | Deployment, detached bootstrap, process lifecycle, probes, status, image proxy. |
| `atom_client.py` | Pairing readiness wait and text/image validation. |
| `install.ps1` | Current-user scheduled task registration and registry merge. |
| `tests/test_atom.py` | Unit/API lifecycle coverage. |
| `README.md` | Actual commands, limits, storage, GPU, and licensing explanation. |

### Task 1: Add a verified current image profile

**Files:** Modify `atom.json`, `atom.py:DEFAULT_CONFIG`, `atom.py:DeploymentManager`; test `tests/test_atom.py`.

**Interfaces:** Produce `config["image"]["profiles"][profile_id]` and `state["image_models"][profile_id]`. Add `validate_profile(definition: dict) -> None` and `profile_components(workspace: Path, config: dict, profile_id: str) -> dict[str, Path]`.

- [ ] **Step 1: Write the failing tests.** Add `test_image_profile_requires_three_verified_components`, asserting `validate_profile({"components": [{"id": "diffusion_model"}]})` raises `AtomError` containing `verified HTTPS artifact`; `test_image_start_requires_huggingface_authorization`, asserting the service reports the missing authorization before deployment; and `test_profile_components_returns_verified_paths`, asserting a fixture profile returns exactly `diffusion_model`, `vae`, and `llm`.
- [ ] **Step 2: Verify failure.** Run `python3 -m unittest tests.test_atom.AtomTestCase.test_image_profile_requires_three_verified_components -v`. Expected: FAIL because `validate_profile` is absent.
- [ ] **Step 3: Implement public defaults, authorization, and profiles.** Add a public default image profile that `atom start` downloads and validates without a Hugging Face token. Add `atom authorize-huggingface`, which stores a scoped token in the Windows user credential store and verifies access to gated artifacts without logging the token. When the selected profile is gated and authorization is missing, `atom start` must report the exact authorization command. Add `image.default_profile`, a loopback endpoint, and `image.profiles`. Reject duplicate/missing component slots, non-HTTPS URLs, malformed SHA-256 values, and destinations outside `models/`. Refactor `_download_model` into a shared verified artifact downloader, retaining GGUF magic validation.
- [ ] **Step 4: Pin verified public artifacts.** Register `https://huggingface.co/leejet/Z-Image-Turbo-GGUF/resolve/main/z_image_turbo-Q4_0.gguf` with SHA-256 `2bc57986874c84f7ec6d02d9d7070a53b0029954a0e38a6e1342eb91095572f5`; `https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf` with SHA-256 `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597`; and `https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors` with SHA-256 `afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38`. All three links returned HTTP 200 without an authorization token. Record their sizes and licenses in `atom.json`.
- [ ] **Step 5: Verify and commit.** Run `python3 -m unittest discover -s tests -v`; expected PASS. Then run `git add atom.json atom.py tests/test_atom.py` and `git commit -m "feat: add pinned image profile registry"`.

### Task 2: Make `atom start` a detached, observable user service

**Files:** Modify `atom.py:initialize_workspace`, `prepare_default_runtime`, `cli_start`, `cli_stop`, `cli_status`, and `main`; modify `install.ps1`; test `tests/test_atom.py`.

**Interfaces:** Produce `state["services"]` records for `atom`, `llama`, and `image` with `starting|ready|failed|stopped`, `updated_at`, `detail`, and a log path. Add `start_background(argv: list[str], log_path: Path) -> int`, `prepare_services(workspace: Path, config: dict) -> None`, `image_probe(config: dict) -> dict[str, Any]`, and `start_image_runtime(workspace: Path, config: dict, profile_id: str) -> dict`.

- [ ] **Step 1: Write failing lifecycle tests.** `test_start_detaches_bootstrap_and_marks_services_starting` patches `start_background` with PIDs 101 and 102, runs `cli_start`, and asserts the image state is `starting`. `test_image_probe_requires_port_and_model_api` mocks a model response and asserts `image_probe` reports models true.
- [ ] **Step 2: Verify failure.** Run `python3 -m unittest tests.test_atom.AtomTestCase.test_start_detaches_bootstrap_and_marks_services_starting -v`. Expected: FAIL because `cli_start` provisions synchronously.
- [ ] **Step 3: Implement the worker.** Add private `__serve` and `__prepare` commands, hidden from help. Use `Popen` with `CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS` on Windows, disabled stdin, and named log files. `cli_start` starts Atom when absent, writes `starting` state, launches one active bootstrap worker, prints a pairing code, and returns. The worker deploys/verifies llama.cpp, its text model, stable-diffusion.cpp, and the chosen image profile. Mark `ready` only after port plus model API probing succeeds.
- [ ] **Step 4: Implement service truth.** Bind llama to `127.0.0.1:8080` and sd-server to `127.0.0.1:7861`. `atom status` independently shows port, health, model API, selected profile, and failure log. `atom stop` only terminates owned bootstrap/runtime processes and keeps model files and tokens.
- [ ] **Step 5: Register the user task.** In `install.ps1`, create/update `GlyfoLabs\Atom` with `schtasks /Create /TN "GlyfoLabs\Atom" /SC ONLOGON /RL LIMITED /TR "<absolute atom.cmd path> start" /F`. The installer does not run `atom start` and preserves credentials/configuration.
- [ ] **Step 6: Verify and commit.** Run `python3 -m unittest discover -s tests -v && python3 -m py_compile atom.py`; expected PASS. Commit `atom.py`, `install.ps1`, and tests with `feat: start Atom inference services in background`.

### Task 3: Validate image inference from macOS

**Files:** Modify `atom.py:AtomHandler`, `atom_client.py`, `tests/test_atom.py`, and `README.md`.

**Interfaces:** Authenticated `GET /ready` and `POST /image`; client functions `wait_until_ready(client: AtomClient, timeout_seconds: int) -> dict` and `check_image(client: AtomClient) -> dict`.

- [ ] **Step 1: Write failing tests.** Add `test_image_returns_unavailable_when_image_runtime_is_not_ready`, asserting `POST /image` gets `(503, "image_runtime_unavailable")`, and `test_client_image_check_requires_nonempty_image_data`, asserting a mock `b64_json` response passes.
- [ ] **Step 2: Verify failure.** Run `python3 -m unittest tests.test_atom.AtomTestCase.test_image_returns_unavailable_when_image_runtime_is_not_ready -v`. Expected: FAIL because `/image` is absent.
- [ ] **Step 3: Implement a bounded image proxy.** `/image` accepts a prompt up to 2,000 characters, 256–2048 dimensions divisible by 64, and 1–30 steps. It forwards only allowlisted fields to stable-diffusion.cpp `POST /v1/images/generations`, never logs prompts, and verifies nonempty returned image data. `/ready` returns service states.
- [ ] **Step 4: Implement client proof.** After pairing, the client polls `/ready`, reports the actual bootstrap state, fails on a server-recorded failure with its Windows log, then runs both text `check` and a fixed harmless 256×256 `check_image`. Add `atom image-check` for later validation.
- [ ] **Step 5: Document and package.** Document immediate return from `atom start`, detailed `atom status`, validation during `atom connect`, preservation under `atom stop`, Z-Image-Turbo license/hardware/storage prerequisites, and no video capability. Run `python3 -m unittest discover -s tests -v && python3 -m py_compile atom.py atom_client.py`; expected PASS. Commit, push `main`, then update the Homebrew formula with the pushed source archive SHA and revision.

## Self-Review

- Tasks cover current-model selection, provenance, user-service lifecycle, local evidence, and Mac-side proof.
- The design never relies on a generic `running` PID as a readiness claim.
- The same names are used throughout: `image.profiles`, `state.services`, `__prepare`, `/ready`, and `/image`.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-11-28-current-image-profile-and-user-service.md`. Two execution options:

1. Subagent-Driven (recommended) — dispatch a fresh subagent per task, review between tasks.
2. Inline Execution — execute tasks in this session with checkpoints.
