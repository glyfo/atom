# Atom

Atom runs five local inference capabilities on a Windows node and serves them to paired Macs on a private network.

| Capability | Model | Mac command |
| --- | --- | --- |
| Agent and code generation | Liquid LFM3-1.7B | `atom code` |
| Decision making | Liquid d1-3B | `atom decide` |
| Information extraction | NuExtract 2.0 2B | `atom extract` |
| Image generation | Z-Image-Turbo | `atom image` |
| Text-to-video | Wan 2.1 T2V 1.3B Q4 | `atom video` |

## Start the Windows node

Windows requires PowerShell 5.1 or later, Python 3.10 or later, and an NVIDIA GPU for GPU inference. Install or update Atom, then start the node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
atom start
```

`atom start` downloads or verifies all five model profiles and their required components. The model files use about 17 GB of disk space, plus runtime files. It also installs and starts llama.cpp and stable-diffusion.cpp, then checks that both local APIs are ready. The Wan profile uses public Hugging Face files and does not require an account or token. Its three files use about 4.7 GB. The first start downloads the profiles; later starts reuse the verified files. stable-diffusion.cpp uses CPU weight offload to reduce VRAM use.

Use `atom status` to check the node. Use `atom doctor` to inspect local requirements. Use `atom stop` to stop Atom-owned services. Logs are in the Atom workspace under `logs/`.

Allow TCP port `9077` only from trusted devices on the private network. Atom uses bearer tokens over HTTP. Do not expose this port to the public internet.

## Connect a Mac

Install the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom):

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
atom connect
```

To update an installed client, run `brew update` and `brew upgrade glyfo/atom/atom`.

Enter the pairing code shown by the Windows node. The client stores its token in macOS Keychain and checks text and image inference before it reports a successful connection. Use `atom status` and `atom check` to inspect the paired node.

## Use the capabilities

```bash
atom code "Write a Python function that parses an ISO-8601 date"
atom decide "A customer reports a duplicate charge." --questions '{"refund":{"type":"noul","instructions":"Is the customer asking for a refund?"}}'
atom extract "Invoice 1042 from Acme, total $85.00." --template '{"invoice_number":"string","vendor":"string","total":"number"}'
atom image "A cinematic mountain landscape at sunrise" --output sunrise.png
atom video "A cinematic mountain landscape at sunrise, clouds drifting slowly"
```

`atom video` creates an about 2-second 832 × 480 WebM by default. Set `--frames`, `--fps`, `--width`, `--height`, and `--steps` to change the output. Wan T2V generates a clip from text. It does not animate an input image.

For Fabric, use `http://WINDOWS-IP:9077/v1` as the OpenAI-compatible base URL and the paired Atom bearer token as the API key. Use `/decide`, `/extract`, `/image`, and `/video` for Atom capabilities.

The pinned model and runtime sources, versions, and SHA-256 checksums are in [`atom.json`](atom.json). The video weights are [Wan 2.1 T2V 1.3B Q4](https://huggingface.co/off-grid-ai/Wan2.1-T2V-1.3B-GGUF) and its [public UMT5 encoder and VAE files](https://huggingface.co/off-grid-ai/Video-Companions-GGUF). Both repositories list Apache-2.0 licensing.

LFM3-1.7B and d1-3B use Liquid's LFM Open License. Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI. NuExtract 2.0 uses MIT. Z-Image-Turbo and Wan 2.1 use Apache-2.0.
