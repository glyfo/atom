# Atom Server HyperFrames Reliability Implementation Plan

> **For agentic workers:** Implement each task in order and record validation evidence.

**Goal:** Fix Windows Producer recovery and select an MP4 encoder supported by the installed FFmpeg before publishing Atom Server 0.4.27.

**Architecture:** Keep Atom as the only network-facing service and retain HyperFrames Producer 0.10.15. Detect Windows process exit state using Win32 process handles. Choose software H.264 when `libx264` is installed, otherwise use NVENC when available, independently of Chromium's CPU or WebGL rendering mode.

**Tech Stack:** Python standard library, PowerShell installer, HyperFrames Producer 0.10.15, FFmpeg, unittest, Git tags and GitHub Releases.

## Global constraints

- Do not change the CLI package or its version.
- Keep FFmpeg on the pinned LGPL build.
- Do not terminate a live process unless Atom can verify ownership.
- Keep browser WebGL selection independent of MP4 encoding.
- Install the Server from the `server-v0.4.27` tag.

---

### Task 1: Correct Windows process liveness

**Files:** `atom.py`, `tests/test_atom.py`

- [x] Add Win32-based PID liveness checks that distinguish exited processes from access-denied live processes.
- [x] Preserve the POSIX `os.kill(pid, 0)` behavior.
- [x] Test absent, running, and unqueryable Windows process handles.

### Task 2: Select compatible video encoders

**Files:** `server_hyperframes.py`, `tests/test_server_hyperframes.py`

- [x] Detect `libx264` and `h264_nvenc` independently from FFmpeg's encoder list.
- [x] Prefer `libx264` for remote CPU and NVENC for remote GPU. If the LGPL FFmpeg lacks `libx264`, allow remote CPU browser rendering with NVENC encoding.
- [x] Report browser renderer and MP4 encoder as separate status fields.
- [x] Reject rendering before job submission when neither supported H.264 encoder exists.
- [x] Test encoder selection without hardware dependencies.

### Task 3: Version, document, and release

**Files:** `atom.py`, `install.ps1`, `README.md`, `tests/test_atom.py`

- [x] Bump the Server version to 0.4.27 and pin the Windows installer to `server-v0.4.27`.
- [x] Document that a Windows install/update is required to apply a Server release.
- [x] Run the focused Server/API tests: `python3 -m unittest tests.test_atom tests.test_server_hyperframes -q` (79 passed).
- [ ] Resolve unrelated full-suite failures before claiming the entire repository suite passes. Current failures are in Factory runtime/doctor tests; the Server/API tests pass.
- [ ] Commit, push `main`, publish `server-v0.4.27`, and verify the public release and installer default.

The full suite was run with `python3 -m unittest discover -s tests -q`: 196 tests ran, with five failures and one error in Factory runtime/doctor paths. The focused Server/API suite passed separately. The Qodo review skill could not run because the Qodo CLI is not installed in this environment.
