# Atom

Atom runs local inference services on a Windows node and lets a Mac connect to that node on the private network. Atom owns runtime downloads, local service checks, pairing, and inference validation.

## Requirements

Install on Windows:

- PowerShell 5.1 or later.
- Python 3.10 or later.
- An NVIDIA GPU for GPU inference.

Allow TCP port `9077` only from trusted devices on the private network. Atom uses bearer tokens. The current transport is HTTP, so do not expose the port to the public internet.

## Start the Windows node

Install or update Atom in the current Windows user profile:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"; & "$env:TEMP\atom-install.ps1"
```

Start Atom:

```powershell
atom start
```

`atom start` starts the Atom HTTP service and a separate preparation worker. The worker downloads or verifies llama.cpp and the configured text model, starts `llama-server` on the local machine, and checks its port, health endpoint, and model API.

Use these commands to inspect or stop the node:

```powershell
atom status
atom doctor
atom stop
```

`atom status` shows Atom, the preparation worker, and llama-server separately. When preparation fails, read `logs/bootstrap.log` and `logs/llama-server.log` in the Atom workspace.

## Connect from the Mac

Install the Mac client from the [glyfo/homebrew-atom](https://github.com/glyfo/homebrew-atom) tap:

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
```

To update it later, run `brew update` and `brew upgrade glyfo/atom/atom`.

On Windows, create a pairing code if you need a new one:

```powershell
atom pair
```

On the Mac, connect with the Windows IP address and pairing code:

```bash
atom connect
```

The client stores its token in macOS Keychain. It waits for the Windows preparation worker and runs a small text inference before reporting a successful connection.

After pairing, check the node:

```bash
atom status
atom check
```

## Image generation

Image generation will use stable-diffusion.cpp and an image profile selected by Atom. It does not include video generation.

`atom start` will install and validate a public image profile by default. It will download the runtime and model components, start the local image API, and verify that the API can generate an image. No Hugging Face account or token will be required for that default profile.

Atom will choose the newest public profile that passes these checks:

- It runs on the supported stable-diffusion.cpp release.
- Every required component has a public upstream source and a SHA-256 checksum.
- Its license permits the configured use.
- The Windows node has enough disk space and GPU memory.

Later, you can select a gated Hugging Face profile. In that case, accept the model terms and save a read token with `atom authorize-huggingface`. Atom will keep the token out of `atom.json`, logs, and command history.

The image design and implementation tasks are in `docs/superpowers/plans/2026-11-28-current-image-profile-and-user-service.md`.

## Commands

| Windows | Purpose |
| --- | --- |
| `atom start` | Start Atom and prepare the configured services. |
| `atom stop` | Stop Atom-owned processes. |
| `atom status` | Show Atom and local service state. |
| `atom doctor` | Show local prerequisites and runtime readiness. |
| `atom pair` | Create a one-time pairing code. |
| `atom revoke NAME_OR_ID` | Revoke a Mac client token. |

| macOS | Purpose |
| --- | --- |
| `atom connect` | Pair with a Windows node and validate text inference. |
| `atom status` | Read Windows system and runtime state. |
| `atom check` | Run a short inference test. |
