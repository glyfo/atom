# Atom 0.1

Atom is a remote Windows inference node controlled from a Mac. Atom installs and operates `llama-server` and approved models on the Windows node. The Atom CLI on the Mac sends the requests and validates the result.

Windows does not need `llama-server` or a model before Atom is installed.

## What must be installed on Windows

Install only these prerequisites before installing Atom:

- PowerShell 5.1 or later.
- Python 3.10 or later.

Atom downloads its own runtime and models after Factory connects. Do not install `llama-server.exe`, copy a GGUF file, or start an inference process by hand.

## How Atom runs

```text
Windows node
  atom serve
    |
    +-- Atom server starts without a model or llama-server.
    +-- Atom listens on 0.0.0.0:9077.
    +-- Atom receives authenticated requests from the Mac.
    +-- Atom downloads verified artifacts, starts llama-server, and runs inference.
                                      |
                                      | network connection from the Mac
                                      v
Mac
  atom CLI connects to the Windows address and sends setup, status, and check requests.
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
atom serve
```

Atom prints the Windows IPv4 address and a pairing code, for example `http://192.168.1.50:9077` and `N7KDP-4XMZ`. Keep this PowerShell window open. The pairing code expires after 10 minutes and works once. When a Mac pairs, Atom prints a timestamped `client paired` event with its name and IP address. It never prints the pairing token. Atom has no runtime or model at this point.

Run `atom doctor` at any time for a local readiness report. It separately shows whether the Atom server is running, whether `llama-server` is installed and its API answers, whether the default model file exists, and the next command to run. A newly installed server normally reports that the runtime and model are not installed. After pairing, run `atom setup` on the Mac to install and start them.

## Update an existing Windows node

Run the installer again to update Atom:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"; & "$env:TEMP\atom-install.ps1"
```

You do not need to delete Atom, its runtime, its models, its credentials, or its configuration. The installer replaces `atom.py`, changes the former default port `8090` to `9077`, and changes the former loopback host to `0.0.0.0`. It adds missing approved runtime and model entries. It keeps a port, host, or registry entry that you changed yourself.

The installer stops only Atom processes launched from its workspace, updates Atom, and starts it again in the background. It preserves `credentials.json`, so the Mac keeps its saved bearer token and does not need `atom connect` again. It also preserves runtime files, models, and configuration.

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

After the first connection, use the default node without a name:

```text
atom setup
```

`atom setup` prepares the selected model for use. It is safe to run again. If Atom already has the runtime and model, it verifies them instead of downloading them again. If `llama-server` is already serving the selected model and its API answers, setup keeps it running and validates it with a short inference request.

The Windows server owns local runtime readiness. Before it reports ready, it checks the configured local port, `GET /health`, and whether `GET /v1/models` contains the requested model. The Mac does not inspect or start `llama-server`; it requests setup from Atom, then performs an end-to-end inference check through Atom.

`atom setup` uses the registered `llama.cpp` runtime and the default `lfm3-1.7b` model. It sends the authenticated API requests and waits for every deployment job. It performs these operations in order:

1. Read `/health` and `/system` to confirm that Atom and the Windows node are available.
2. Deploy the approved `llama.cpp` runtime.
3. Wait for the runtime deployment job to complete.
4. Deploy the approved model.
5. Wait for the model deployment job to complete.
6. Start `llama-server` with that model, or reuse the healthy process already serving it.
7. Confirm that `/models` lists the model and send a small inference request.

The command shows its progress and prints a setup summary. It identifies the runtime and model as available, says whether `llama-server` was started or already running, confirms the local API, and returns the inference validation result. Atom runs the API and inference checks locally on Windows. The Mac only sends authenticated Atom requests. If Atom finds its own process for the selected model but its API does not answer, setup stops that unhealthy process and starts it again. If a different model is already running, Atom stops with a clear message that names that model. Stop the runtime before switching models.

Atom records deployment, local API validation, runtime starts and restarts, and inference completion in `logs/atom.log` when started in the background, or in the `atom serve` PowerShell window when started in the foreground. `llama-server` output is written separately to `logs/llama-server.log`.

The Windows node performs the downloads locally. The Mac does not need a Windows file path for `llama-server.exe` or a GGUF file.

After setup succeeds, Factory checks the node:

```text
atom status
atom check
```

`atom status` reads health and system state. `atom check` reads health and models, sends a short prompt, and fails if Atom returns no text.

## Atom CLI on the Mac

The Atom CLI is a Homebrew package for macOS. Its main commands in Atom 0.1 are:

| Command | Effect |
| --- | --- |
| `atom connect` | Use the Mac name, then prompt for the Windows IP and pairing code. Save the issued token in macOS Keychain. |
| `atom setup` | Deploy the approved runtime and model, then start the runtime. |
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

## Required Atom release configuration

To meet this 0.1 contract, `atom.json` must register both artifacts:

- A `llama.cpp` runtime with an official HTTPS archive URL, version, SHA-256, destination, and extraction settings.
- Each approved model with its HTTPS URL, SHA-256, destination, and GGUF validation.

The current registry includes the `llama.cpp` runtime and the `lfm3-1.7b` model. The default model is `lfm3-1.7b`. Atom verifies each artifact before it installs it.

## What Factory owns

Factory can choose the node and invoke the Atom CLI. The Atom CLI holds each user's saved node connections. Atom executes the requested work on its own Windows node.

## Validation

Atom 0.1 is complete when a Windows machine with only PowerShell, Python, and Atom installed can complete this sequence:

1. `atom serve` starts Atom with no runtime or model present.
2. Atom prints a pairing code, and the Mac user runs `atom connect` once for the Windows node.
3. The Mac user runs `atom setup`.
4. Atom deploys the runtime and model, then starts the runtime.
5. The Mac user runs `atom check` and receives nonempty inference text through Atom.

Run the standard-library suite from the repository root:

```powershell
python -m unittest discover -s tests
```

Run the full suite and the Mac-to-Windows setup flow before release.
