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

Image generation is not yet available in the published runtime. The planned image service uses stable-diffusion.cpp and a current Hugging Face model profile, starting with [Z-Image-Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo). It does not include video generation.

Before Atom can start an image node, you will need to:

1. Create a Hugging Face account.
2. Accept the terms for every gated model artifact.
3. Create a read token.
4. Save that token with the forthcoming `atom authorize-huggingface` command.
5. Run `atom start`.

Atom will keep the token out of `atom.json`, logs, and command history. It will download only approved artifacts with recorded source URLs, versions, licenses, SHA-256 checksums, disk requirements, and GPU requirements. A newer image model becomes a new profile. Atom will not replace your selected profile without your action.

The image design and implementation tasks are in `docs/superpowers/plans/2026-11-28-current-image-profile-and-user-service.md`.

## Commands

| Windows | Purpose |
| --- | --- |
| `atom start` | Start Atom and prepare the configured text service. |
| `atom stop` | Stop Atom-owned processes. |
| `atom status` | Show Atom, worker, and llama-server state. |
| `atom doctor` | Show local prerequisites and runtime readiness. |
| `atom pair` | Create a one-time pairing code. |
| `atom revoke NAME_OR_ID` | Revoke a Mac client token. |

| macOS | Purpose |
| --- | --- |
| `atom connect` | Pair with a Windows node and validate text inference. |
| `atom status` | Read Windows system and runtime state. |
| `atom check` | Run a short text inference test. |

## Test

Run the standard-library test suite from the repository root:

```powershell
python -m unittest discover -s tests
```
