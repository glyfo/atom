# Separate client and server releases Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the macOS client and Windows server independent versions, tags, installers, and release documentation.

**Architecture:** `atom_client.py` owns `CLIENT_VERSION`; `atom.py` owns `SERVER_VERSION`. Homebrew installs a `cli-v*` tag. The Windows installer defaults to a `server-v*` tag. A shared source commit can seed both first tags, but subsequent releases can move independently.

**Tech Stack:** Python standard library, PowerShell, Homebrew formula, GitHub tags and releases, `unittest`.

## Global Constraints

- Keep the `atom` command name for both packages.
- The Windows installer must never default to `main`.
- Homebrew must download only a `cli-v*` tag.
- `atom version`, `atom status`, and `/health` must identify the server package and version.
- Keep existing user connections and model files during Windows updates.

---

### Task 1: Define independent package identities

**Files:**
- Modify: `atom.py`
- Modify: `atom_client.py`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Produces: `SERVER_VERSION = "0.1.0"` and `CLIENT_VERSION = "0.5.0"`.
- Produces: server responses with `package: "atom-server"` and client `--version` output `atom-cli 0.5.0`.

- [ ] Add separate `SERVER_VERSION` and update server startup, version, status, and health output to identify `atom-server`.
- [ ] Change the client version output to `atom-cli <version>`.
- [ ] Add unit tests for server package/version in `atom version`, `atom status`, and `/health`.
- [ ] Run `python3 -m unittest tests.test_atom -v`.

### Task 2: Pin package-specific installers and documentation

**Files:**
- Modify: `install.ps1`
- Modify: `README.md`
- Modify: `tests/test_atom.py`

**Interfaces:**
- Consumes: `server-v0.1.0` as the installer default.
- Produces: README sections named `Client package` and `Server package`.

- [ ] Set the installer default to `server-v0.1.0` and print the installed server tag after the update.
- [ ] Document that Homebrew manages the CLI and the Windows installer manages the server; name their tags and update commands.
- [ ] Add an assertion that `install.ps1` does not default to `main`.
- [ ] Run `python3 -m unittest tests.test_atom -v`.

### Task 3: Publish independently consumable artifacts

**Files:**
- Modify: `Formula/atom.rb` in `glyfo/homebrew-atom`

**Interfaces:**
- Produces: tags `server-v0.1.0` and `cli-v0.5.0`, each with a GitHub Release.
- Produces: a Homebrew formula that downloads `cli-v0.5.0`.

- [ ] Commit source and push `main`.
- [ ] Tag and release `server-v0.1.0` and `cli-v0.5.0` at the validated source commit.
- [ ] Compute the SHA-256 of the `cli-v0.5.0` archive.
- [ ] Update the tap formula to use the CLI tag and checksum; check it with `ruby -c`.
- [ ] Verify both releases, the server installer source, and the formula via public GitHub URLs.
