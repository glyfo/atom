# Atom smoke check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one client command that runs every Atom capability and saves proof that image and video generation worked.

**Architecture:** Add a `smoke` subcommand to the macOS client. Its helper calls the existing code, decision, extraction, image, and video helpers with small deterministic requests, validates their existing response contracts, writes the media files, and prints one JSON report. The command stops at the first failed capability and exits with the client's existing error status.

**Tech Stack:** Python standard library, `argparse`, `unittest`, existing Atom HTTP API.

## Global Constraints

- Keep the existing `atom code`, `atom decide`, `atom extract`, `atom image`, and `atom video` commands and README examples.
- Run all five capabilities in this order: code, decision, extraction, image, video.
- Write generated files only below a directory selected by `--output-dir`.
- Use the existing media validation in `generate_image` and `generate_video`.
- Do not add third-party dependencies.

---

### Task 1: Add the smoke-check helper and command

**Files:**
- Modify: `atom_client.py:205-311`
- Test: `tests/test_atom.py`

**Interfaces:**
- Consumes: `AtomClient`, `generate_code`, `decide`, `extract`, `generate_image`, and `generate_video`.
- Produces: `run_smoke_check(client: AtomClient, output_dir: Path) -> dict[str, Any]`.
- Produces: `atom smoke [--name NAME] [--output-dir PATH]`.

- [ ] **Step 1: Write the failing tests**

Add a fake client that returns a valid chat completion, decision response, extraction response, base64 PNG, and base64 WebM. Add this test:

```python
def test_smoke_check_runs_every_capability_and_saves_media(self):
    report = atom_client.run_smoke_check(self.client, self.workspace / "smoke")
    self.assertEqual(report["result"], "passed")
    self.assertEqual(list(report["checks"]), ["code", "decision", "extraction", "image", "video"])
    self.assertTrue((self.workspace / "smoke" / "image.png").is_file())
    self.assertTrue((self.workspace / "smoke" / "video.webm").is_file())
```

Add a command test that patches `client_for` to return the fake client and asserts that `main(["smoke", "--output-dir", str(output_dir)])` returns `0` and prints JSON with `"result": "passed"`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python3 -m unittest tests.test_atom.AtomTestCase.test_smoke_check_runs_every_capability_and_saves_media -v`

Expected: FAIL because `run_smoke_check` does not exist.

- [ ] **Step 3: Implement the helper**

Add this function after `extract`:

```python
def run_smoke_check(client: AtomClient, output_dir: Path) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    checks = {
        "code": generate_code(client, "Reply with the word: ready"),
        "decision": decide(client, "A customer reports a duplicate charge.", {
            "refund": {"type": "bool", "instructions": "Is the customer asking for a refund?"},
        }),
        "extraction": extract(client, "Invoice 1042 from Acme, total $85.00.", {
            "invoice_number": "string", "vendor": "string", "total": "number",
        }),
        "image": generate_image(client, "A simple blue square on a clean white background", output_dir / "image.png", 256, 256, 4),
        "video": generate_video(client, "A blue square moving slowly on a white background", output_dir / "video.webm", 256, 256, 5, 5, 1),
    }
    return {"result": "passed", "output_dir": str(output_dir), "checks": checks}
```

Validate that the code result has nonempty `output.text`, that the decision result has `status == "completed"`, and that extraction has `status == "completed"` and an object in `output.data`. Raise `AtomClientError` with the failed capability name if a response does not meet its contract.

Add the parser entry:

```python
smoke = sub.add_parser("smoke", help="Run every Atom capability and save generated media")
smoke.add_argument("--name")
smoke.add_argument("--output-dir", type=Path, default=Path("atom-smoke"))
```

Dispatch it before the existing image branch:

```python
elif args.command == "smoke":
    output = run_smoke_check(client, args.output_dir)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python3 -m unittest tests.test_atom -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add atom_client.py tests/test_atom.py
git commit -m "Add Atom smoke check command"
```

### Task 2: Document the one-command validation

**Files:**
- Modify: `README.md:38-47`
- Test: `tests/test_atom.py`

**Interfaces:**
- Consumes: `atom smoke --output-dir atom-smoke`.
- Produces: a README smoke-check command and a description of its report and media files.

- [ ] **Step 1: Write the failing README assertion**

Add these assertions to `test_installer_safety_and_concise_readme`:

```python
self.assertIn("atom smoke --output-dir atom-smoke", readme)
self.assertIn("runs all five capabilities", readme)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python3 -m unittest tests.test_atom.AtomTestCase.test_installer_safety_and_concise_readme -v`

Expected: FAIL because the README has no smoke-check documentation.

- [ ] **Step 3: Document the command**

Add this paragraph before the individual command examples. Keep those examples unchanged:

```md
To validate a node after setup, run:

```bash
atom smoke --output-dir atom-smoke
```

`atom smoke` runs all five capabilities and writes `image.png` and `video.webm` to the output directory. It prints a JSON report and exits with code 2 if any check fails.
```

- [ ] **Step 4: Run the full test suite**

Run: `python3 -m unittest tests.test_atom -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add README.md tests/test_atom.py
git commit -m "Document Atom smoke check"
```

## Self-review

- The plan preserves every individual command and adds one command that exercises all five.
- It writes both generated media outputs to a user-selected directory.
- It uses existing response and binary-file validation.
- It contains no new dependency, placeholder, or unspecified API.
