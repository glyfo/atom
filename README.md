# Atom

Atom has two packages: a Windows inference server and a macOS client.

## Packages and releases

| Package | Version | Release tag | Lifecycle |
| --- | --- | --- | --- |
| `atom-cli` | `0.5.0` | [`cli-v0.5.0`](https://github.com/glyfo/atom/releases/tag/cli-v0.5.0) | Homebrew distributes and updates the macOS client. |
| `atom-server` | `0.4.5` | [`server-v0.4.5`](https://github.com/glyfo/atom/releases/tag/server-v0.4.5) | The Windows installer downloads and updates the inference server. |

The packages can release independently. Update the client with Homebrew. Update the server with its Windows installer.

| Capability | Model | Mac command | API |
| --- | --- | --- | --- |
| Agent and code generation | Liquid LFM3-1.7B | `atom code` | `POST /v1/chat/completions` |
| Decision making | Liquid d1-3B | `atom decide` | `POST /decide` |
| Information extraction | NuExtract 2.0 2B | `atom extract` | `POST /extract` |
| Image generation | Z-Image-Turbo Q4 | `atom image` | `POST /image` |
| Text-to-video | Wan 2.1 T2V 1.3B Q4 | `atom video` | `POST /video` |

## Start the Windows node

On Windows, install Python 3.10 or later. An NVIDIA GPU is required for GPU inference.

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
atom start
```

The installer downloads the current bootstrap from `main`, then installs the pinned server release. `atom start` prepares the required models and services in the background. Use `atom status` to see whether code, decision, extraction, image, and video are ready. The only address for Macs is Atom's address on port `9077`; llama.cpp stays internal to the Windows node. Use `atom --version` to confirm `atom-server 0.4.5`. Keep port `9077` on your private network.

## Troubleshoot startup

If a service is blocked or `atom connect` reports that llama-server did not become ready, copy these logs from Windows:

```powershell
Get-Content "$env:LOCALAPPDATA\GlyfoLabs\Atom\logs\bootstrap.log" -Tail 120
Get-Content "$env:LOCALAPPDATA\GlyfoLabs\Atom\logs\llama-server.log" -Tail 120
```

`bootstrap.log` shows model and service preparation. `llama-server.log` shows why text inference did not start.

## Connect a Mac

Install the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom):

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
atom --version
atom connect
```

The current client version is `0.5.0`. To update it, run `brew update` and `brew upgrade glyfo/atom/atom`. `atom --version` prints `atom-cli 0.5.0`. Enter the pairing code shown by the Windows node. Atom stores the token in macOS Keychain.

To validate a node after setup, run:

```bash
atom smoke
```

`atom smoke` runs all five capabilities three times. It saves each image and video under `atom-smoke/run-1/` through `atom-smoke/run-3/`, then prints the time for every request and the minimum, median, and maximum for each capability. The first run includes initial model loading; the report is a baseline for that node, not a universal speed benchmark. The command exits with code 2 if a check fails.

## Use the capabilities

```bash
atom code "Write a Python function that parses an ISO-8601 date"
atom decide "A customer reports a duplicate charge." --questions '{"refund":{"type":"noul","instructions":"Is the customer asking for a refund?"}}'
atom extract "Invoice 1042 from Acme, total $85.00." --template '{"invoice_number":"string","vendor":"string","total":"number"}'
atom image "A cinematic mountain landscape at sunrise" --output sunrise.png
atom video "A cinematic mountain landscape at sunrise, clouds drifting slowly" --output sunrise.webm
```

`atom video` creates an about 2-second 832 × 480 WebM by default. Use `--frames`, `--fps`, `--width`, `--height`, and `--steps` to change the output. Wan T2V creates video from text; it does not animate an input image.

For Fabric, use `http://WINDOWS-IP:9077/v1` as the OpenAI-compatible base URL and the paired Atom bearer token as the API key. Use the Atom endpoints in the table for typed decisions, extraction, images, and videos.

## Model licenses

| Model | License |
| --- | --- |
| LFM3-1.7B and d1-3B | Liquid LFM Open License |
| NuExtract 2.0 | MIT |
| Z-Image-Turbo and Wan 2.1 | Apache-2.0 |

Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI to use LFM3-1.7B or d1-3B.

## Pinned downloads

[`atom.json`](atom.json) lists every model, model component, and runtime that Atom downloads. Each entry pins the source URL and revision, expected file size, and SHA-256 checksum. `atom start` uses this data to download the specified file and verify that the download has not changed or been corrupted.

Wan needs three files: the T2V model, a UMT5 text encoder, and a VAE. The model comes from [the T2V model repository](https://huggingface.co/off-grid-ai/Wan2.1-T2V-1.3B-GGUF). The encoder and VAE come from [the companion repository](https://huggingface.co/off-grid-ai/Video-Companions-GGUF).

## Resources

Atom's mission is to build an intelligence organization. [Organizing Intelligence](https://storage.googleapis.com/deepmind-media/papers/organizing-intelligence.pdf) is a research resource on competence, coordination, and organization design.
