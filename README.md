# Atom

Atom 0.4.0 runs five local inference capabilities on a Windows node and serves them to paired Macs on a private network.

| Capability | Model | Mac command | API |
| --- | --- | --- | --- |
| Agent and code generation | Liquid LFM3-1.7B | `atom code` | `POST /v1/chat/completions` |
| Decision making | Liquid d1-3B | `atom decide` | `POST /decide` |
| Information extraction | NuExtract 2.0 2B | `atom extract` | `POST /extract` |
| Image generation | Z-Image-Turbo Q4 | `atom image` | `POST /image` |
| Text-to-video | Wan 2.1 T2V 1.3B Q4 | `atom video` | `POST /video` |

## Start the Windows node

Windows requires PowerShell 5.1 or later, Python 3.10 or later, and an NVIDIA GPU for GPU inference. Install or update Atom, then start the node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
atom start
```

The installer stops Atom-owned services before replacing their files. `atom start` downloads or verifies every model and required component, starts llama.cpp and stable-diffusion.cpp, and checks both local APIs. The full model set uses about 17 GB of disk space, plus runtime files.

The text stack includes LFM3, d1 and its projector, and NuExtract and its projector. Atom loads LFM3 at startup. Decision and extraction requests switch the shared llama.cpp runtime to the selected model. The image and video profiles share stable-diffusion.cpp, which selects the requested profile for each generation job.

The image profile uses Z-Image-Turbo, a Qwen3-4B text encoder, and a VAE. The video profile uses Wan 2.1 T2V 1.3B Q4, a UMT5 encoder, and a Wan VAE. Those video files use about 4.7 GB. They are public Hugging Face artifacts and do not require an account or token. stable-diffusion.cpp uses CPU weight offload to reduce VRAM use.

Use `atom status` to see model and service readiness. Use `atom doctor` to inspect requirements. Use `atom stop` to stop Atom-owned services. Logs are in the Atom workspace under `logs/`, including `bootstrap.log`, `llama-server.log`, and `stable-diffusion.log`.

Allow TCP port `9077` only from trusted devices on the private network. Atom uses bearer tokens over HTTP. Do not expose this port to the public internet.

## Connect a Mac

Install the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom):

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
atom --version
atom connect
```

The current client version is `0.4.0`. To update an installed client, run `brew update` and `brew upgrade glyfo/atom/atom`. Enter the pairing code shown by the Windows node. Atom stores the token in macOS Keychain. `atom connect` checks text and image inference; use the commands below to validate decisions, extraction, and video generation.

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

## Models and licenses

LFM3-1.7B and d1-3B use Liquid's LFM Open License. Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI. NuExtract 2.0 uses MIT. Z-Image-Turbo and Wan 2.1 use Apache-2.0.

The pinned model and runtime sources, revisions, sizes, and SHA-256 checksums are in [`atom.json`](atom.json). Wan's files come from [the T2V model repository](https://huggingface.co/off-grid-ai/Wan2.1-T2V-1.3B-GGUF) and the [public encoder and VAE repository](https://huggingface.co/off-grid-ai/Video-Companions-GGUF).
