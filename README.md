# Atom 0.2

Atom is a remote Windows inference node controlled from a Mac. Atom installs and operates `llama-server` and approved models on the Windows node. The Atom CLI on the Mac sends the requests and validates the result.

Windows does not need `llama-server` or a model before Atom is installed.

## What must be installed on Windows

Install only these prerequisites before installing Atom:

- PowerShell 5.1 or later.
- Python 3.10 or later.

Atom downloads its own runtime and model after `atom start`. Do not install `llama-server.exe`, copy a GGUF file, or start an inference process by hand.

## How Atom runs

```text
Windows node
  atom start
    |
    +-- Atom verifies or downloads the runtime and default model.
    +-- Atom listens on 0.0.0.0:9077.
    +-- Atom receives authenticated requests from the Mac.
    +-- Atom downloads verified artifacts, starts llama-server, and runs inference.
                                      |
                                      | network connection from the Mac
                                      v
Mac
  atom CLI connects to the Windows address and sends validation and inference requests.
```

Atom listens on every Windows network interface. The Windows firewall must allow TCP port 9077 only from the Mac addresses that need access. Atom requires a bearer token on every request.

## Start an empty Windows node

Install Atom in the current Windows user profile:

Paste this single line into PowerShell:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"; & "$env:TEMP\atom-install.ps1"
```

Start the Atom server:

```powershell
atom start
```

`atom start` starts the Atom HTTP process in the background, then starts a separate preparation worker. The command returns after it prints the pairing code and current status. The worker verifies or downloads `llama-server` and the default model, then starts and probes the local API. The code expires after 10 minutes and works once. When a Mac pairs, Atom logs a timestamped `client paired` event with its name and IP address. It never logs the pairing token.

While preparation runs, `atom status` reports `bootstrap: starting`. When the local API has passed the port, health, and model checks, it reports `bootstrap: ready`. If preparation fails, the status includes the failure and `logs/bootstrap.log` contains the worker output.

Run `atom doctor` at any time for a local readiness report. It separately shows whether the Atom server is running, whether `llama-server` is installed and its API answers, and whether the default model file exists.

## Update an existing Windows node

Run the installer again to update Atom:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"; & "$env:TEMP\atom-install.ps1"
```

You do not need to delete Atom, its runtime, its models, its credentials, or its configuration. The installer replaces `atom.py`, changes the former default port `8090` to `9077`, and changes the former loopback host to `0.0.0.0`. It adds missing approved runtime and model entries. It keeps a port, host, or registry entry that you changed yourself.

The installer only updates Atom files. It preserves `credentials.json`, so the Mac keeps its saved bearer token and does not need `atom connect` again. It also preserves runtime files, models, and configuration. Use this lifecycle after an update:

```powershell
atom stop
atom status
atom start
```

`atom status` reports Atom, the preparation worker, and llama-server separately.

## Prepare the node from the Mac

The release publishes the Atom CLI formula from `Formula/atom.rb` in the `glyfo/homebrew-atom` tap. Install the Mac client with:

```bash
brew install glyfo/atom/atom
```

This command installs only the Mac client. It does not install a Windows server, `llama-server`, or a model.

To update an installed CLI, run:

```bash
brew update
brew upgrade glyfo/atom/atom
```

Connect the CLI to one Atom server. Run the command with no arguments. It uses the Mac name automatically, then prompts for the Windows server IP shown by Atom and the pairing code. Atom uses `http` and port `9077` by default. It stores the URL and default node in `~/Library/Application Support/Atom/connections.json`. It stores the issued token only in macOS Keychain.

```bash
atom connect
```

For example, enter `192.168.1.50` and the current pairing code when Atom asks. The CLI saves `http://192.168.1.50:9077`. If Atom uses a different port, use `atom connect --host 192.168.1.50 --port 9000`.

To connect another Mac or replace an expired code, keep Atom running and run this command in Windows:

```powershell
atom pair
```

To revoke a lost or retired Mac, run this command in Windows with its name or client ID:

```powershell
atom revoke alex-mac
```

`atom connect` exchanges the one-time code, stores the issued token in macOS Keychain, waits for the Windows preparation worker, and runs an end-to-end inference validation through Atom. A successful connection means the Atom server, local `llama-server`, and default model are ready.

The Windows server owns local runtime readiness. Before it accepts this validation, it checks the configured local port, `GET /health`, and whether `GET /v1/models` contains the default model. The Mac never starts or inspects `llama-server` directly.

Atom records deployment, local API validation, runtime starts and restarts, and inference completion in `logs/atom.log`. `llama-server` output is written separately to `logs/llama-server.log`.

The Windows node performs the downloads locally. The Mac does not need a Windows file path for `llama-server.exe` or a GGUF file.

After connection succeeds, check the node at any time:

```text
atom status
atom check
```

`atom status` reads health and system state. `atom check` reads health and models, sends a short prompt, and fails if Atom returns no text.

## Atom CLI on the Mac

The Atom CLI is a Homebrew package for macOS. Its main commands in Atom 0.1 are:

| Command | Effect |
| --- | --- |
| `atom connect` | Use the Mac name, then prompt for the Windows IP and pairing code. Save the issued token in macOS Keychain and validate an inference. |
| `atom status` | Report Atom, Windows, GPU, and runtime state. |
| `atom check` | Run a short inference test and report text length and latency. |
| `atom --version` | Print the installed CLI version. |

The CLI sends only the runtime and model IDs. Atom reads the approved URLs and SHA-256 values from its local registry. This prevents the Mac client from making Atom download an arbitrary executable or model.

## Atom server API

Every endpoint except `POST /pair` requires `Authorization: Bearer <token>`. `POST /pair` accepts an active pairing code once and returns a token for the Mac client. Atom stores only token hashes in `credentials.json`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Confirm that Atom server is available. |
| `POST` | `/pair` | Exchange a current one-time pairing code for a Mac client token. |
| `GET` | `/system` | Read Windows, GPU, disk, Python, and runtime status. |
| `POST` | `/deploy` | Start deployment of an approved runtime or model. |
| `GET` | `/jobs/{id}` | Read deployment progress and result. |
| `POST` | `/runtime` | Start or stop the Atom-managed runtime. |
| `GET` | `/models` | List installed models and models reported by the runtime. |
| `POST` | `/run` | Run one non-streaming prompt. |

Factory starts a deployment with a registered target:

```json
{"type":"runtime","target":"llama.cpp"}
```

```json
{"type":"model","target":"lfm3-1.7b"}
```

After both jobs succeed, Factory starts inference:

```json
{"action":"start","model":"lfm3-1.7b"}
```

Factory validates the node with a small request:

```json
{
  "model": "lfm3-1.7b",
  "input": {"prompt": "Reply with pong", "max_tokens": 16}
}
```

Atom verifies the checksum of every downloaded artifact. It writes incomplete downloads to a temporary file and validates the artifact before it becomes available to the runtime.

## Pairing security in Atom 0.1

Pairing removes the need to copy a permanent token. Atom uses HTTP in Atom 0.1, so it does not encrypt the pairing code or the issued client token. Run Atom only on a trusted private network. Configure Windows Firewall to allow port `9077` only from the approved Mac addresses. [GitHub issue 1](https://github.com/glyfo/atom/issues/1) tracks transport encryption for the next version.

## Image generation status

Atom 0.2 provides text inference with llama.cpp. It does not yet install or expose stable-diffusion.cpp, Z-Image-Turbo, or video generation. Do not expect `atom start` to generate images in this release.

The image-node release will use a Hugging Face account as the first setup requirement. Before starting an image node, you will do the following:

1. Create a Hugging Face account.
2. Open the model page and accept the license or access terms for each gated artifact.
3. Create a read token with access to the accepted repositories.
4. Save the token with the future `atom authorize-huggingface` command. Atom will verify access without writing the token to `atom.json`, command history, or logs.
5. Run `atom start`. Atom will download only the selected, verified image profile and then start stable-diffusion.cpp on the Windows node.
6. Run `atom connect` on the Mac. The client will wait for Atom to validate the image API and run a small image request before it reports success.

The first image profile will target [Z-Image-Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) with stable-diffusion.cpp. It uses a diffusion model, a VAE, and a text encoder. Atom will pin every component to an upstream URL, version, SHA-256 value, license, disk size, and GPU requirement. It will not replace a configured profile with a newer model without your selection.

## Use current image models safely

Image models change often. Atom will treat a model as a versioned profile, not as a permanent default. A profile can become available only when it meets all of these conditions:

- The model is supported by the installed stable-diffusion.cpp release.
- The upstream source and license are known.
- Atom can verify every downloaded artifact with SHA-256.
- The Windows node has the profile's required disk space and GPU memory.
- The Hugging Face account has accepted any gated artifact terms.

When a newer profile passes these checks, Atom can add it to the registry. You choose the profile explicitly. Existing nodes keep their selected profile until you change it. This lets you use current Hugging Face models without silently changing image quality, hardware use, or license terms.

The official Z-Image-Turbo VAE is gated. Atom will not substitute an unverified third-party copy to bypass that access requirement. The implementation work is tracked in `docs/superpowers/plans/2026-11-28-current-image-profile-and-user-service.md`.

## Required Atom release configuration

To meet this 0.1 contract, `atom.json` must register both artifacts:

- A `llama.cpp` runtime with an official HTTPS archive URL, version, SHA-256, destination, and extraction settings.
- Each approved model with its HTTPS URL, SHA-256, destination, and GGUF validation.

The current registry includes the `llama.cpp` runtime and the `lfm3-1.7b` model. The default model is `lfm3-1.7b`. Atom verifies each artifact before it installs it.

## What Factory owns

Factory can choose the node and invoke the Atom CLI. The Atom CLI holds each user's saved node connections. Atom executes the requested work on its own Windows node.

## Validation

Atom 0.1 is complete when a Windows machine with only PowerShell, Python, and Atom installed can complete this sequence:

1. `atom start` provisions the runtime and model, then starts and validates the runtime.
2. Atom prints a pairing code, and the Mac user runs `atom connect` once for the Windows node.
3. `atom connect` returns a successful inference validation.
4. The Mac user runs `atom check` and receives nonempty inference text through Atom.

Run the standard-library suite from the repository root:

```powershell
python -m unittest discover -s tests
```

Run the full suite and the Mac-to-Windows setup flow before release.
