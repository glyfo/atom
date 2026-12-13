# Separating the Atom Server from the Atom repository: analysis and plan

Status: plan. Nothing in this document is built. It follows [media-factory-plan.md](media-factory-plan.md), whose newsletter video runs end to end on the new runtime, and it is based on what was measured in the repository and in the runs of 13 December 2026.

## What the repository holds today

| Part | Files | Lines |
| --- | --- | --- |
| Server | `atom.py` 2,186, `server_hyperframes.py` 619, `server_graphics.py` 131, `server_gpu.py` 98, `hyperframes/server.mjs` 52 | 3,086 |
| Server deployment | `install.ps1` 303, `atom.json` 143 | 446 |
| Server tests | `tests/test_atom.py` 1,276, `tests/test_server_hyperframes.py` 136 | 1,412 |
| Shared by both | `media_motion.py` | 427 |
| Client and runtime | `atom_client.py` 3,022 and 24 more modules that it needs, `factory_core/`, `factory_adapters/`, `definitions*/` | the rest |

## Findings

1. **The server is already a closed unit.** `atom.py` imports only the three `server_*` modules and `media_motion`. The client needs 25 modules and never imports `atom.py`. The only module that both need is `media_motion`.
2. **It already has its own release line.** The Windows installer is pinned to a tag (`server-v0.4.35`) and downloads the server files from this repository at that tag. The client has its own version (0.5.43), a minimum server version (0.4.26) and a stricter minimum for GPU rendering (0.4.35). Two release trains live in one repository.
3. **The contract is implicit.** The server answers 22 paths. The runtime uses four: `/status`, `/skills/run` (for `image.generate` and `hyperframes.render`), `/logs` and `/health`. Server tests call the handler, client tests use mocks, and nothing checks that the two agree.
4. **No test runs in CI.** The only workflow validates the Homebrew link. A regression in the server cannot be caught before a release.
5. **The installer trusts files by tag, without a checksum.** It downloads five Python files and three Node files with `Invoke-WebRequest` and installs them. Node and FFmpeg are verified by SHA-256; the server code is not.
6. **What failed on 13 December was operational, not structural.** A response of several MB could not be delivered and nothing recorded it; the state of a GPU render was invisible (`/status` shows `active_background_gpu_jobs: 1` and nothing else); render lines in the log carry no timestamp; a request has no id; there is no cancel and no resume. The client slept on a laptop on battery and the server could not tell.
7. **The server's motion Skills are only used by the old path.** The Factory plans motion locally. `media_motion` is on the server for `atom skill motion-*` without `factory_execution`. If those server Skills are retired, the server shares nothing with the client.

## The model

Three repositories, one for each thing that is installed and released on its own, and five layers inside the one that the operator installs.

```
ai-factory     the specification of Core and its conformance suite            (exists)
atom           what runs on the operator's machine: the command `atom`,
               the runtime of the Factories, the Factories and their Skills,
               the media libraries and the providers of capabilities          (this repository)
atom-server    what runs on the GPU node: the service, its installer and its
               render service                                                 (new)
```

Inside `atom`, each layer imports only the ones below it:

```
atom_cli/            the command line: parsers and dispatch, nothing else
factory_adapters/    the Skills of the Factories and the commands that produce
definitions*/        the Factories: Lines, Stages, Skills, Artifacts, recipes
atom_media/          media libraries: compose, effects, motion, render, audio, review, package, profiles
atom_capabilities/   ports (image, render, text) and providers (atom-server, cloudflare, local)
factory_core/        the kernel of the runtime: stdlib only, no media, no server
```

`atom_client.py` is the file that breaks this today. It is the command line, the HTTP client of the server (about 534 lines), the composition of a video (about 510 lines that have nothing to do with the server) and the GPU test bench (about 352 lines), all in 3,022 lines. Because of that `factory_adapters` imports `atom_client` in four places and `atom_client` imports `factory_adapters` in two: a cycle between the command line and the runtime.

### The options that were weighed

| Model | Repositories | In favor | Against |
| --- | --- | --- | --- |
| **A. Three repositories, layered `atom` (chosen)** | `ai-factory`, `atom`, `atom-server` | Each repository is one thing that is installed and released. A change to a Skill is one change in one place. The layers are enforced by tests, not by repositories | Needs the layering work inside `atom` |
| B. Four repositories | the above with the runtime and the command line apart | A second consumer could embed the runtime | One installer and one consumer, so every Factory change would be two changes in two repositories, released in order. Definitions, Skills and tests change together |
| C. One repository for everything | no split | Nothing to do | The server (Windows, GPU, tokens) keeps sharing a release line, history and CI with the operator's tools |

Why not apart, runtime and command line: there is no second consumer. They share one installer (the Homebrew formula copies files, there is no `pyproject.toml`), they change together (a Skill touches its definition, its adapter and its test), and the kernel is already stdlib-only with a boundary test. The day that a second consumer exists, `factory_core` can be published alone at the cost of a `pyproject.toml`: that door stays open without paying for it now.

Why the server apart: another runtime, another audience, another release cadence, a security boundary, and no code in common once its motion Skills go.

The names: `atom` stays the name of the product and of the command. "Runtime" and "CLI" are layers inside it, not repositories.

## Plan

### Stage 0: a safety net (1 to 2 days)

- A CI workflow that runs the full suite on every push, with `ffmpeg` and without GPU, and a second one that runs the server tests alone.
- A written contract of the four paths that the client uses, `contract/atom-server-api.v1.json`: request, response, errors, and the `api_version` and capabilities of `/status`.
- Contract tests on both sides against the same document: the client against a fake server built from it, the server against the same cases.
- Exit: both halves are green in CI, and a change to a path breaks a test on the other side.

### Stage 1: separate the server inside the repository (2 to 3 days)

- `git mv` the server files, the installer, `atom.json` and the server tests into `server/`, and update the installer base URL.
- Retire the server motion Skills (recommended) so that the server shares nothing. If someone uses them, vendor `media_motion` with a test that both copies agree.
- An import-boundary test in each direction: `server/` imports nothing of the client, and the client imports nothing of `server/`.
- Exit: `server/` could be copied out and its tests would pass alone. Verify the install on the Windows node (this needs its owner).

### Stage 2: layer the client (3 to 4 days)

- Split `atom_client.py` into `atom_cli/` (parsers and dispatch), `atom_capabilities/atom_server.py` (the HTTP client, the pairing, the keychain, the generation of images, the remote render), and `atom_media/` (the composition of a video, the assets, the previews). The GPU test bench goes with the server tests or to a `tools/` directory.
- `factory_adapters` stops importing `atom_client`. The cycle goes away.
- An import-boundary test for the layers above: each one imports only those below it, `factory_core` imports no media and no server, `atom_media` imports no CLI.
- Exit: the two imports of `atom_client` by `factory_adapters` are gone and the boundary test passes. No change of behavior: the whole suite stays green, and one complete production runs.

### Stage 3: harden the server (4 to 5 days)

The improvement of the server itself; it also stands without the rest.

- **Asynchronous jobs.** `POST /jobs` for an image or a render returns an id at once; `GET /jobs/{id}` says state, progress and estimated time; `GET /jobs/{id}/result` gives the file, with `Range` and a SHA-256 so that a transfer resumes. An idempotency key makes a retry ask for the same job instead of a new one. `DELETE /jobs/{id}` cancels. A response is never one long request again.
- **Leases.** A GPU slot is a lease with a heartbeat and a time limit, so that one that nobody renews is released by itself.
- **Visibility.** `/status` says what is running (kind, start, progress, estimate) and who waits. Every log line has a timestamp and a request id, including the lines of the render service. A response that cannot be delivered is logged with its cause (already in code, not yet deployed).
- **`/health` and `/ready`** with the meaning of each written down.
- Exit: a client that is killed in the middle of a render reconnects and gets the result; a stuck slot frees itself; the cause of a stall is in the log.

### Stage 4: the new repository (1 to 2 days)

- Create `glyfo/atom-server` with its history (`git filter-repo` on the server paths) and archive the paths in `atom` with a pointer. Old tags stay where they are, so installed nodes keep working.
- A release workflow that publishes one zip of the server and its SHA-256 for each tag, and an installer that downloads that asset and verifies the checksum, instead of eight raw files.
- `atom` pins `contract/atom-server-api.v1.json` by tag and states the minimum `api_version` it needs. A compatibility table lives in both READMEs.
- Exit: a clean Windows install from the new repository passes `atom factory doctor`.

### Stage 5: providers (1 to 2 days)

The ports exist after Stage 2, so this stage is the adapter for the new job API of the server and a second provider (Cloudflare Workers AI for images), chosen by configuration with a fallback.

- Exit: `image.generation` and the GPU render choose their provider from configuration, and a production records which provider made each image.

## Effort

| Stage | Days | Can stand alone |
| --- | --- | --- |
| 0 Safety net | 1 to 2 | yes |
| 1 Separate the server inside | 2 to 3 | yes |
| 2 Layer the client | 3 to 4 | yes |
| 3 Harden the server | 4 to 5 | yes |
| 4 New repository | 1 to 2 | after 0 and 1 |
| 5 Providers | 1 to 2 | after 2 and 3 |
| **Total** | **12 to 18** | |

The days are an estimate for one person who knows this code. Stages 0 to 3 (10 to 14 days) give most of the value, and the repository can be split afterwards without more design. The layering of the client (Stage 2) is worth doing even if the server never leaves: it removes the cycle that makes every change to the command line a risk for the runtime.

## Risks

- **Installed nodes.** Tags are immutable and the raw URLs stay, so a node installed from `server-v0.4.35` keeps working. The old paths in `atom` are archived, not deleted.
- **Drift between two repositories.** Contract tests on both sides and a compatibility table. Without them the split costs more than it gives; that is why Stage 0 comes first.
- **The Node project is used twice.** The server installs `hyperframes/` with `npm ci`, and the client renders locally with the same project. After the split each side owns its lock file, and their versions have to be checked, not assumed equal.
- **Windows access.** Stages 1 and 3 end with an install on the node, which only its owner can do.
- **Retiring the motion Skills of the server.** It removes a capability for anyone who used it outside the Factory.

## Decisions for the owner

1. Do the split of the repository (Stage 4) after Stage 3, or start with it? The recommendation is after.
2. Retire the server motion Skills, or keep them and vendor `media_motion`?
3. Who runs the install on the Windows node at the end of Stages 1 and 3, and when.
4. Release assets with a checksum, or keep downloading files by tag?
5. The name of the new repository.
