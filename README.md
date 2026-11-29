# Atom

Atom is local inference infrastructure for an AI factory. It runs models on a Windows GPU node and delivers private inference services to clients on a private network. Start with a personal node. Grow it into a shared service with clear ownership for models, runtime, and access.

Atom has two packages: `atom-server` runs on Windows, and `atom-cli` runs on macOS.

The Windows node owns model downloads, runtimes, and CUDA dependencies. Macs connect to Atom on port `9077` with a bearer token. llama.cpp and stable-diffusion.cpp stay inside the Windows node.

## Capabilities

| Capability | Model | Command |
| --- | --- | --- |
| Text generation | Liquid LFM3-1.7B | `atom text` |
| Code generation | Liquid LFM3-1.7B | `atom code` |
| Decisions | Liquid d1-3B | `atom decide` |
| Extraction | NuExtract 2.0 | `atom extract` |
| Images | Z-Image-Turbo | `atom image` |
| Text-to-video | Wan 2.1 T2V 1.3B | `atom video` |

## Requirements

- A Windows node with Python 3.10 or later and an NVIDIA GPU.
- A Mac with Homebrew for the client.
- A private network. Do not expose port `9077` to the public internet.

## Install the Windows server

Run this command on the Windows node:

```powershell
irm https://raw.githubusercontent.com/glyfo/atom/main/install.ps1 -OutFile "$env:TEMP/atom-install.ps1"; & "$env:TEMP/atom-install.ps1"
```

Run the same command to install, update, or repair Atom. It preserves the node identity, network settings, and downloaded models in `%LOCALAPPDATA%\Atom`.

When the installer finishes, run the `atom start` command that it prints. Atom downloads or verifies the managed models, runtimes, and CUDA DLLs. Do not install or copy DLLs manually. `atom start` prints the Windows IP and a pairing code.

## Install the Mac client

Install the client from the [Homebrew Atom tap](https://github.com/glyfo/homebrew-atom). Run these commands on the Mac:

```bash
brew tap glyfo/atom
brew install glyfo/atom/atom
atom connect
```

Enter the Windows IP and pairing code from `atom start`. `atom connect` verifies the network connection and authorization.

## Validate the node

```bash
atom smoke
```

`atom smoke` is the only validation command. It runs all six capabilities three times with small verification workloads, shows each result and its request time, then prints a pass or fail summary. It saves each image and video under `atom-smoke/run-1/` through `atom-smoke/run-3/`.

It also writes `manifest.json` and an OTLP JSON trace for automated review. See [Review smoke results](docs/smoke-traces.md).

To measure representative image and video workloads, run:

```bash
atom smoke --profile benchmark --runs 1
```

## Troubleshoot

If `atom smoke` fails, run this command on the Mac:

```bash
atom logs
```

`atom logs` retrieves the recent Windows bootstrap, text, image, and Atom logs through the authenticated connection.

## License

Atom source code uses the [Apache License 2.0](LICENSE). [NOTICE](NOTICE) identifies GLYFO LABS LLC as the copyright holder.

- LFM3-1.7B and d1-3B use the Liquid LFM Open License. Companies with annual revenue of US$10 million or more need a commercial license from Liquid AI.
- NuExtract 2.0 uses MIT.
- Z-Image-Turbo and Wan 2.1 use Apache-2.0.

## Resources

[Organizing Intelligence](https://storage.googleapis.com/deepmind-media/papers/organizing-intelligence.pdf) is a useful reference for building intelligence organizations.
