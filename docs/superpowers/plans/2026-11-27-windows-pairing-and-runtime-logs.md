# Windows pairing and runtime logs implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make successful Mac pairing visible on the Windows server, retain the real runtime startup failure when cleanup cannot identify a process, and document the reinstall path.

**Architecture:** The server records safe operational events through one shared console logger. Process records include a launch marker and executable path, and the Windows ownership check accepts either reliable identity signal before terminating a process. Runtime startup retains its original readiness error even if best-effort cleanup fails.

**Tech Stack:** Python 3 standard library, PowerShell installer, unittest.

## Global Constraints

- Do not log pairing codes, bearer tokens, token hashes, or request bodies.
- A pairing code remains valid for 10 minutes and is consumed once.
- Never terminate a process unless the stored PID and one stored identity marker match it.
- Keep the existing Windows user-scope installation and its data directory.

---

### Task 1: Cover server operational output

**Files:**
- Modify: `tests/test_atom.py`
- Modify: `atom.py`

**Interfaces:**
- Consumes: `AtomHandler._pair(body: dict) -> None`
- Produces: `log_event(event: str, **fields: object) -> None`

- [ ] **Step 1: Write the failing tests**

```python
with patch.object(atom, "log_event") as log:
    status, _ = self.request("POST", "/pair", json.dumps({"code": code, "name": "alex-mac"}), token=False)
self.assertEqual(status, 201)
log.assert_called_once_with("client paired", client="alex-mac", address="127.0.0.1")
```

- [ ] **Step 2: Run the focused test to verify it fails**

Run: `python3 -m unittest tests.test_atom.AtomTests.test_pairing_logs_client_connection -v`

Expected: FAIL because the server does not log a successful pairing.

- [ ] **Step 3: Add safe event logging**

```python
def log_event(event: str, **fields: object) -> None:
    details = " ".join(f"{key}={value}" for key, value in fields.items())
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {event}" + (f" {details}" if details else ""), flush=True)
```

Call it after `consume_pairing` returns, using only the client name and network address.

- [ ] **Step 4: Run the focused test to verify it passes**

Run: `python3 -m unittest tests.test_atom.AtomTests.test_pairing_logs_client_connection -v`

Expected: PASS.

### Task 2: Preserve runtime startup diagnostics

**Files:**
- Modify: `tests/test_atom.py`
- Modify: `atom.py`

**Interfaces:**
- Consumes: `start_managed_runtime(workspace: Path, config: dict, model: str) -> dict`
- Produces: `stop_managed_runtime(workspace: Path, strict: bool = True) -> bool`

- [ ] **Step 1: Write the failing tests**

```python
record = {"pid": 42, "marker": "llama-server.exe", "executable": "C:/Atom/llama-server.exe"}
with patch.object(atom, "pid_alive", return_value=True), patch.object(atom, "command_line", return_value=None):
    self.assertFalse(atom.is_owned_process(record, 42))
```

```python
with patch.object(atom, "stop_managed_runtime", side_effect=atom.AtomError("Cannot verify runtime process ownership")):
    with self.assertRaisesRegex(atom.AtomError, "did not become ready"):
        atom.start_managed_runtime(self.workspace, config, "lfm3-1.7b")
```

- [ ] **Step 2: Run the focused tests to verify they fail**

Run: `python3 -m unittest tests.test_atom.AtomTests.test_process_ownership_uses_executable_identity tests.test_atom.AtomTests.test_runtime_start_keeps_readiness_error -v`

Expected: FAIL because records do not include executable identity and cleanup replaces the readiness error.

- [ ] **Step 3: Implement process identity and best-effort cleanup**

Store `executable` in the runtime record. On Windows, match the marker or normalized executable path in the process command line. When readiness times out, attempt cleanup with `strict=False`, log a cleanup warning if verification fails, and raise `Managed llama-server did not become ready`.

- [ ] **Step 4: Run focused tests to verify they pass**

Run: `python3 -m unittest tests.test_atom.AtomTests.test_process_ownership_uses_executable_identity tests.test_atom.AtomTests.test_runtime_start_keeps_readiness_error -v`

Expected: PASS.

### Task 3: Make the reinstall and server output clear

**Files:**
- Modify: `README.md`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Consumes: `server_message(config: dict, workspace: Path, pairing_code: str | None = None) -> str`
- Produces: concise Windows server startup instructions and reinstall guidance.

- [ ] **Step 1: Update the server-output test**

Assert the startup text gives the Mac command and pairing-code expiration, but does not include an unnecessary bearer-token warning.

- [ ] **Step 2: Update the startup copy**

Print the listening endpoint, Mac connection command, and pairing-code expiration. Keep request authentication internal to the protocol and documentation.

- [ ] **Step 3: Update reinstall instructions**

State that rerunning `install.ps1` updates `atom.py` while preserving credentials, models, runtime files, and config. Instruct the user to stop and restart background mode or stop `atom serve` with Ctrl+C before installing.

- [ ] **Step 4: Run the complete test suite**

Run: `python3 -m unittest discover -s tests -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add atom.py tests/test_atom.py README.md docs/superpowers/plans/2026-11-27-windows-pairing-and-runtime-logs.md
git commit -m "fix: improve Atom runtime diagnostics and pairing logs"
```
