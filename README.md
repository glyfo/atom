# Atom 0.1: first scope

Atom 0.1 lets Factory on a Mac verify and use a `llama-server` that already runs on a Windows node.

This first release does not install models, select nodes, create a private connection, or start `llama-server`. Factory owns those jobs. The Windows operator starts `llama-server` with the selected model. Atom only provides an authenticated local HTTP API over that running runtime.

## Boundaries

```text
Mac                                      Windows node
------------------------------------     --------------------------------
Factory and Atom CLI                     llama-server, started manually
- select the node and model              Atom server
- provide the private connection         - listens on 127.0.0.1:8090
- call status and check                  - reads local runtime state
                                           - forwards inference requests
```

Atom listens on `127.0.0.1` only. Factory provides the approved private connection. Atom does not open a firewall port or create a tunnel.

## Atom server API

Every endpoint requires `Authorization: Bearer <token>`.

| Method | Endpoint | Atom 0.1 behavior |
| --- | --- | --- |
| `GET` | `/health` | Reports that Atom server is available. |
| `GET` | `/system` | Reports the Windows node, GPU, disk, and runtime connection. |
| `GET` | `/models` | Lists models reported by the running `llama-server`. |
| `POST` | `/run` | Sends one non-streaming prompt to the running `llama-server`. |

The `POST /run` request body is:

```json
{
  "model": "lfm3-1.7b",
  "input": {"prompt": "Reply with pong", "max_tokens": 16}
}
```

Atom must return JSON for success and errors. It must reject unauthenticated, malformed, and oversized requests without breaking a valid client response.

## Out of scope for Atom 0.1

Do not add these capabilities to the first release:

- Model download, approval, or deployment.
- Runtime download or lifecycle management.
- Node registration, routing, or fleet state.
- A Windows service, automatic startup, or WinGet packaging.
- Tunnel, firewall, VPN, or other private-network configuration.
- A saved connection profile in the Mac CLI.

## Atom CLI on Mac

The Mac CLI has no saved profile in 0.1. Pass the target URL and token environment variable on each command.

```text
atom status --url <private-url> --token-env ATOM_TOKEN
atom check  --url <private-url> --token-env ATOM_TOKEN --model lfm3-1.7b
```

`atom status` calls `/health` and `/system`.

`atom check` calls `/health`, `/models`, and `/run`. It succeeds only if Atom is available, the requested model is listed, and the response has nonempty output text. It prints the node ID, model, latency, output length, and any failing endpoint.

## Start the Windows node

For 0.1, use the current user-scope installer and run the server manually. Do not treat the installer as a finished release mechanism until its repeat-install behavior is fixed.

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP\atom-install.ps1"
& "$env:TEMP\atom-install.ps1"
atom serve
```

Start `llama-server` separately with the model that Factory selected. Read the Atom token from `%LOCALAPPDATA%\GlyfoLabs\Atom\credentials.json`. Do not commit or copy that token into a repository file.

## Atom 0.1 release checks

1. Run `python -m unittest discover -s tests` and require a passing suite.
2. Start `llama-server` manually on the Windows node.
3. Start `atom serve` on the Windows node.
4. Use the Factory-provided private connection from the Mac.
5. Run `atom check` with a known model and prompt.
6. Confirm that Atom returns nonempty output and reports latency.

Atom 0.1 is ready to implement. It is not ready to release until the tests, installer behavior, and Mac-to-Windows check pass.
