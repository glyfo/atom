# Llama CUDA Runtime and Verification Implementation Plan

> **For agentic workers:** This plan is being executed inline because the user authorized implementation and release.

**Goal:** Make Atom install the missing CUDA runtime libraries for llama.cpp, prove that text models offload layers to the RTX, and report the execution device accurately.

**Architecture:** Extend Atom's existing verified runtime deployment mechanism to install llama.cpp's pinned CUDA companion beside `llama-server.exe`. Capture the current process startup log and publish GPU-offload evidence in system diagnostics; retain CPU fallback only when GPU use is disabled or unavailable. Profile existing WebGL metrics without adding unsupported GPU video inference.

**Tech Stack:** Python Atom Server, pinned llama.cpp Windows CUDA release assets, Windows PowerShell installer, OpenTelemetry-ready JSON diagnostics, unittest.

## Global Constraints

- Keep the Mac CLI and Windows server independently versioned.
- Use the existing runtime deployment, inference lock, GPU lock, and status APIs.
- Preserve CPU fallback when NVIDIA hardware is unavailable or GPU use is disabled.
- Do not execute Wan GPU video generation.
- Install only checksum-pinned upstream CUDA artifacts.
- Do not claim text inference uses NVIDIA without per-process offload evidence.

---

### Task 1: Install llama.cpp CUDA companion files

**Files:**
- Modify: `atom.json`
- Modify: `atom.py`
- Test: `tests/test_atom.py`

**Interfaces:**
- Consume runtime `companions` entries with `url`, `sha256`, `size`, `destination`, and `required_files`.
- Ensure companion DLLs next to the resolved `llama-server.exe`, including when the base runtime already exists.

- [ ] Add a checksum-pinned companion archive entry for the pinned llama.cpp Windows CUDA runtime.
- [ ] Cover initial runtime extraction and server upgrades where only the companion is missing.
- [ ] Test checksum verification, safe extraction, missing DLL errors, and reuse of already installed DLLs.

### Task 2: Verify and expose actual llama GPU offload

**Files:**
- Modify: `atom.py`
- Test: `tests/test_atom.py`

**Interfaces:**
- Capture the byte offset where each managed llama-server process begins appending to `logs/llama-server.log`.
- Extract `ggml_cuda_init` device and `offloaded N/M layers to GPU` evidence for that process/model.
- Add an `execution` record to `/system` diagnostics with `backend`, `device`, and `gpu_layers` or an explicit CPU reason.

- [ ] Add tests for CUDA-offload logs, CPU-only logs, unavailable devices, and model restart boundaries.
- [ ] Populate process state from the current startup log only, so old log entries cannot mark a CPU process as GPU accelerated.
- [ ] Keep `/status` capability readiness semantics unchanged; expose device information through `/system`.

### Task 3: Validate the RTX workload and publish the server

**Files:**
- Modify: `atom.py`
- Modify: `README.md`
- Modify: `install.ps1`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Bump `SERVER_VERSION` and the installer default to a new `server-v0.4.x` tag.
- Record independent WebGL metric sampling and llama model-offload evidence in the validation summary.

- [ ] Run the Atom server unit suite and whitespace checks.
- [ ] Publish a server release only after the Windows host confirms CUDA DLL installation, llama layer offload, and all four text paths.
- [ ] Validate WebGL motion renderer and utilization without running Wan GPU video generation.
