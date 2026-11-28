# Atom

## Four inference capabilities on one node

An Atom node runs four local inference capabilities on Windows and makes them available to paired Macs over a private network.

| Capability | Model | Request |
| --- | --- | --- |
| Agent and code generation | Liquid LFM3-1.7B | `atom code` or `POST /v1/chat/completions` |
| Decisions | Liquid d1-3B | `atom decide` or `POST /decide` |
| Information extraction | NuExtract 2.0 2B | `atom extract` or `POST /extract` |
| Image generation | Z-Image-Turbo | `atom image` or `POST /image` |

`atom start` prepares LFM3-1.7B and Z-Image-Turbo, then starts the text and image services. The image profile includes the Qwen3-4B text encoder and VAE required by Z-Image-Turbo. Atom downloads d1-3B and NuExtract on their first request, then switches the shared `llama-server` to the selected model.

LFM3-1.7B and d1-3B use Liquid's LFM Open License. Commercial use is free for companies with annual revenue below US$10 million. Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI. NuExtract 2.0 is MIT licensed. Z-Image-Turbo is Apache 2.0.

## Start the Windows node

Windows requires PowerShell 5.1 or later, Python 3.10 or later, and an NVIDIA GPU for GPU inference. Install or update Atom, then start the node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
atom start
```

Atom runs the services in the background. Use `atom status` to check them, `atom doctor` to inspect local readiness, and `atom stop` to stop Atom-owned processes. Logs are in the Atom workspace under `logs/`.

Allow TCP port `9077` only from trusted devices on the private network. Atom uses bearer tokens over HTTP. Do not expose this port to the public internet.

## Connect a Mac

Install the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom):

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
atom connect
```

Enter the pairing code shown by the Windows node. The client stores its token in macOS Keychain and checks inference before it reports a successful connection. Use `atom status` and `atom check` to inspect the paired node.

Use the four capabilities from the Mac:

```bash
atom code "Write a Python function that parses an ISO-8601 date"
atom decide "A customer reports a duplicate charge." --questions '{"refund":{"type":"noul","instructions":"Is the customer asking for a refund?"}}'
atom extract "Invoice 1042 from Acme, total $85.00." --template '{"invoice_number":"string","vendor":"string","total":"number"}'
atom image "A cinematic mountain landscape at sunrise" --output sunrise.png
```

For Fabric, use `http://WINDOWS-IP:9077/v1` as the OpenAI-compatible base URL and the paired Atom bearer token as the API key. Use `/decide` and `/extract` for typed decisions and schema extraction.

The pinned model and runtime sources, versions, and SHA-256 checksums are in [`atom.json`](atom.json).
