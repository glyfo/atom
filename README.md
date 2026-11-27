# Atom

Atom is a Windows-first, user-scope management server for llama.cpp. It provides hardware discovery, approved model deployment, managed llama-server lifecycle commands, and an authenticated HTTP API.

## Install on Windows

Run this command in PowerShell. It does not change the execution policy or request elevation.

```powershell
irm https://raw.githubusercontent.com/glyfolabs/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"; & "$env:TEMP\atom-install.ps1"
```

For a release, pass a release tag to the downloaded script:

```powershell
& "$env:TEMP\atom-install.ps1" -Version v0.1.0
```

The installer uses `%LOCALAPPDATA%\GlyfoLabs\Atom`. It preserves existing `atom.json`, `credentials.json`, models, and state. It adds that directory to the user `PATH` and updates the current PowerShell session.

## Operate Atom

```powershell
atom doctor
atom start
atom status
atom stop
```

`atom serve` runs Atom in the foreground. Atom listens on `127.0.0.1:8090` by default. Configure any encrypted remote connection outside Atom, such as an existing SSH tunnel or approved private network. Atom does not open firewall ports.

Read the token from `%LOCALAPPDATA%\GlyfoLabs\Atom\credentials.json`. Do not put it in a source repository.

```powershell
$credentials = Get-Content "$env:LOCALAPPDATA\GlyfoLabs\Atom\credentials.json" | ConvertFrom-Json
$env:ATOM_TOKEN = $credentials.token
curl.exe http://127.0.0.1:8090/system -H "Authorization: Bearer $env:ATOM_TOKEN"
```

## API reference

Every endpoint requires `Authorization: Bearer <token>`.

| Method | Endpoint | Result |
| --- | --- | --- |
| GET | `/health` | Atom server status |
| GET | `/system` | Windows, GPU, disk, Python, and runtime discovery |
| GET | `/models` | Installed and llama-server models |
| POST | `/deploy` | Starts an approved deployment job |
| GET | `/jobs/{id}` | Reads a deployment job |
| POST | `/runtime` | Starts or stops Atom-managed llama-server |
| POST | `/run` | Runs a non-streaming chat completion |

Deploy the registered model:

```powershell
curl.exe -X POST http://127.0.0.1:8090/deploy -H "Authorization: Bearer $env:ATOM_TOKEN" -H "Content-Type: application/json" -d '{"type":"model","target":"lfm3-1.7b"}'
```

Run inference through an existing compatible llama-server:

```powershell
curl.exe -X POST http://127.0.0.1:8090/run -H "Authorization: Bearer $env:ATOM_TOKEN" -H "Content-Type: application/json" -d '{"model":"lfm3-1.7b","input":{"prompt":"Hello","max_tokens":128}}'
```

## Deployment registry

`atom.json` registers LiquidAI's `LFM3-1.7B-QAD-Q4_0.gguf`, version `b3f2ae5`, with the SHA-256 published by the model host. Atom writes incomplete downloads to a `.part` file, checks the SHA-256, validates the GGUF header, then registers the model.

Atom detects and reuses `llama-server.exe` before it attempts any runtime deployment. The checked-in runtime registry is deliberately empty. The upstream llama.cpp release page provides signed build attestations but no stable, published SHA-256 for a specific Windows ZIP that Atom can independently verify. Add a pinned official URL and SHA-256 only after Glyfo has recorded a trusted checksum. Atom rejects runtime downloads without both values.

## Test

Run the standard-library tests from the repository root:

```powershell
python -m unittest discover -s tests
```

## Windows validation still required

Run this checklist on the reference Windows machine before calling the release complete.

1. Run the installer twice and verify that `atom.json`, `credentials.json`, `models`, and `state.json` remain unchanged.
2. Run `atom doctor` with `nvidia-smi` available and record the RTX 5060 Laptop GPU name, memory, and driver.
3. Put a compatible `llama-server.exe` on `PATH`, start it with the model, then call `/models` and `/run`.
4. Deploy `lfm3-1.7b`, start an Atom-managed runtime, and verify `/run`.
5. Verify that `atom stop` stops Atom and its managed runtime, but does not stop an external llama-server.
6. Verify remote access only through an approved encrypted connection.
