# Atom 0.1

Atom is a remote Windows inference node controlled from a Mac. Atom installs and operates `llama-server` and approved models on the Windows node. Factory on the Mac sends the requests and validates the result.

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
    +-- Atom listens on 127.0.0.1:8090.
    +-- Atom receives authenticated requests from Factory.
    +-- Atom downloads verified artifacts, starts llama-server, and runs inference.
                                      |
                                      | private connection managed by Factory
                                      v
Mac
  Factory calls the Atom CLI. The CLI sends setup, status, and check requests to Atom.
```

Atom does not open a firewall port or create a tunnel. Factory provides the approved private connection to Atom's loopback address.

## Start an empty Windows node

Install Atom in the current Windows user profile:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"
& "$env:TEMP\atom-install.ps1"
```

Start the Atom server:

```powershell
atom serve
```

Keep this PowerShell window open. At this point Atom is available for Factory, but no runtime and no model are installed. Factory reads the Atom token from the Atom workspace through the approved secret path.

## Prepare the node from the Mac

Factory uses the Atom CLI on the Mac. Factory does not send artifact URLs, checksums, or Windows paths. It selects approved target IDs only.

```text
atom setup --url <private-url> --token-env ATOM_TOKEN --runtime llama.cpp --model lfm3-1.7b
```

`atom setup` sends the authenticated API requests and waits for every deployment job. It performs these operations in order:

1. Read `/health` and `/system` to confirm that Atom and the Windows node are available.
2. Deploy the approved `llama.cpp` runtime.
3. Wait for the runtime deployment job to complete.
4. Deploy the approved model.
5. Wait for the model deployment job to complete.
6. Start the runtime with that model.
7. Read `/models` and send a small inference request.

The Windows node performs the downloads locally. Factory does not need a Windows file path for `llama-server.exe` or a GGUF file.

After setup succeeds, Factory checks the node:

```text
atom status --url <private-url> --token-env ATOM_TOKEN
atom check --url <private-url> --token-env ATOM_TOKEN --model lfm3-1.7b
```

`atom status` reads health and system state. `atom check` reads health and models, sends a short prompt, and fails if Atom returns no text.

## Atom CLI on the Mac

The Atom CLI is a small authenticated client. It has three commands in Atom 0.1:

| Command | Effect |
| --- | --- |
| `atom setup` | Deploy the approved runtime and model, then start the runtime. |
| `atom status` | Report Atom, Windows, GPU, and runtime state. |
| `atom check` | Run a short inference test and report text length and latency. |

The CLI sends only the runtime and model IDs. Atom reads the approved URLs and SHA-256 values from its local registry. This prevents a Mac client from making Atom download an arbitrary executable or model.

## Atom server API

Every endpoint requires `Authorization: Bearer <token>`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Confirm that Atom server is available. |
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

## Required Atom release configuration

To meet this 0.1 contract, `atom.json` must register both artifacts:

- A `llama.cpp` runtime with an official HTTPS archive URL, version, SHA-256, destination, and extraction settings.
- Each approved model with its HTTPS URL, SHA-256, destination, and GGUF validation.

The current model registry includes `lfm3-1.7b`. The current runtime registry is empty. Atom cannot install `llama-server` until a pinned runtime entry is added and tested. This is a release blocker, not a Windows prerequisite.

## What Factory owns

Factory owns node selection, private connectivity, and when to run `atom setup`, `atom status`, or `atom check`. Atom executes the requested work on its own Windows node.

## Validation

Atom 0.1 is complete when a Windows machine with only PowerShell, Python, and Atom installed can complete this sequence:

1. `atom serve` starts Atom with no runtime or model present.
2. Factory runs `atom setup` from the Mac.
3. Atom deploys the runtime and model, then starts the runtime.
4. Factory runs `atom check` and receives nonempty inference text through Atom.

Run the standard-library suite from the repository root:

```powershell
python -m unittest discover -s tests
```

The current suite has a failing oversized-request test, the runtime registry is empty, and the installer still uses an outdated internal source URL. The installer must also preserve `atom.json` on a second run. The Mac CLI does not exist yet. Implement these five items before release.
