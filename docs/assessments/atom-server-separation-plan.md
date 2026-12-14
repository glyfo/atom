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
atom_capabilities/   ports (image, render, text) and providers (atom-server, local)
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

### The names

| Name | What it is | Why |
| --- | --- | --- |
| `atom` | the repository, the product, the command and the Homebrew formula | It already is all four. `glyfo/atom` is in the formula (`homepage`, `url`), in the installer (`raw.githubusercontent.com/glyfo/atom`) and in the README of every user. A rename keeps redirects for git and the web, but any new repository that takes the old name breaks them |
| `atom-server` | the new repository, and the service that it holds | Says what it is, and matches the `server-v...` tags that already exist |
| a **node** | a machine that runs `atom-server` | In this project it already means that: `connections.json` has `nodes`, the error says "No Atom node is configured", the formula says "a remote Atom inference node" |

Not `atom-cli`: the repository holds the runtime, the Factories, the Skills and the media libraries, and the command is the thinnest of those layers. Not `atom-node`: in this project that would name the server. "Runtime" and "CLI" are layers inside `atom`, not repositories.

## The plan in one table

### What each repository holds afterwards

| Repository | Holds | Does not hold |
| --- | --- | --- |
| `ai-factory` | The specification of Core and its conformance suite | Unchanged |
| `atom` | `atom_cli/`, `atom_capabilities/`, `atom_media/`, `factory_adapters/`, `factory_core/`, `definitions*/`, `factories/brand`, the voice and local-render code, the Homebrew formula, the local `hyperframes/` project | The server, its installer, its tests |
| `atom-server` | `atom.py`, `server_gpu.py`, `server_graphics.py`, `server_hyperframes.py`, its own `hyperframes/` (`server.mjs`, `package.json`, `package-lock.json`), `install.ps1`, `atom.json`, `tests/test_atom.py`, `tests/test_server_hyperframes.py`, the GPU test bench, `contract/atom-server-api.v1.json` | Anything of the client |

### The changes, by stage

| # | Repo | Change | Exit test | Days | Needs |
| --- | --- | --- | --- | --- | --- |
| 0 | `atom` | CI that runs the full suite; the contract of `/status`, `/skills/run`, `/logs`, `/health`; contract tests on both sides | A change to a path breaks a test on the other side | 1-2 | |
| 1 | `atom` | Retire the server motion Skills; a boundary test between the server files and the client; the list of files that leave | Boundary test green | 1-2 | 0 |
| 2 | `atom-server` (new) | `git filter-repo` of the server files; release workflow with zip and SHA-256; installer that verifies the checksum; the contract moves here; `atom` removes the files and pins the contract by tag | Clean Windows install passes `atom factory doctor` | 1-2 | 0, 1, and the owner at the node |
| 3 | `atom` | Split `atom_client.py` into `atom_cli/`, `atom_capabilities/atom_server.py` and `atom_media/`; `factory_adapters` stops importing `atom_client`; layer boundary test | Cycle gone, suite green, one full production runs | 3-4 | |
| 4 | `atom-server` | Asynchronous jobs with resume, leases for the GPU, `/status` with what runs, timestamps and request ids in every log line, `/health` and `/ready` defined | A killed client reconnects and gets the render; a stuck slot frees itself | 4-5 | 2 |
| 5 | `atom` | Adapter for the job API, a second provider chosen by configuration with a fallback | A production records the provider of each image | 1-2 | 3, 4 |

### The changes, by repository

| Repo | Stages | Days |
| --- | --- | --- |
| `atom` | 0, 1, 3, 5 | 6-10 |
| `atom-server` | 2, 4 | 5-7 |
| Total | | 11-17 |

## Status

| Stage | State |
| --- | --- |
| 0. Safety net | Done in `atom`: CI workflow `.github/workflows/tests.yml`, contract `contract/atom-server-api.v1.json`, contract tests on both sides (`tests/test_contract.py`). |
| 1. Able to leave | Boundary test done (`tests/test_layers.py`: server files, installer list). The server motion Skills are not retired: `media_motion` is the one declared shared module (decision 1 below is still the owner's). |
| 2. New repository | Built locally as `/Users/alex/agents/atom-server` (0.5.0, own tests, contract, release workflow, checksum-verified installer). Not on GitHub yet; the copies in `atom` stay until the client's end-to-end tests stop loading `atom.py`. A clean install on the node needs its owner. |
| 3. Layer the client | Done. |
| 4. Harden the server | Done in code (jobs, leases, watchdog, request ids, `/ready`, timestamps in the render service log). Not deployed: the owner updates the node. |
| 5. Providers | Done: the image port and the Atom Server adapter on the job API. A second provider is one more class. |

## Plan

The end state is the repository `glyfo/atom-server`. There is no intermediate folder: `git filter-repo` takes the server files where they are now, at the root, and in the new repository they stay at the root, which is where the Windows installer already looks for them (`$Repository/$Version/atom.py`). Moving them into a `server/` folder first would be work that is undone the day after.

### Stage 0: a safety net (1 to 2 days)

- A CI workflow that runs the full suite on every push, with `ffmpeg` and without GPU.
- A written contract of the four paths that the client uses, `contract/atom-server-api.v1.json`: request, response, errors, and the `api_version` and capabilities of `/status`.
- Contract tests on both sides against the same document: the client against a fake server built from it, the server against the same cases.
- Exit: both halves are green in CI, and a change to a path breaks a test on the other side.

### Stage 1: make the server able to leave (1 to 2 days)

- Retire the server motion Skills (recommended), the only code that the server shares with the client. If someone uses them, vendor `media_motion` with a test that both copies agree.
- A boundary test, today in this repository: the server files (`atom.py`, `server_*.py`) import nothing of the client, and the client imports nothing of them. The list of files that leave is written in the test.
- Exit: the test passes, and the list of files that go to the new repository is closed.

### Stage 2: the new repository `atom-server` (1 to 2 days)

- Create `glyfo/atom-server` with the history of those files (`git filter-repo`). In `atom`, remove them and leave a pointer in the README. Old tags stay where they are, so a node installed from `server-v0.4.35` keeps working.
- A release workflow in the new repository that publishes one zip of the server and its SHA-256 for each tag, and an installer that downloads that asset and verifies the checksum, instead of eight raw files.
- The contract lives in `atom-server`, which owns it. `atom` pins it by tag and states the minimum `api_version` it needs. A compatibility table lives in both READMEs.
- Exit: a clean Windows install from the new repository passes `atom factory doctor`. This needs the owner at the node.

### Stage 3: layer the client, in `atom` (3 to 4 days)

It does not depend on the server and can run at the same time as Stage 2.

- Split `atom_client.py` into `atom_cli/` (parsers and dispatch), `atom_capabilities/atom_server.py` (the HTTP client, the pairing, the keychain, the generation of images, the remote render), and `atom_media/` (the composition of a video, the assets, the previews). The GPU test bench goes to the server repository, where its subject lives.
- `factory_adapters` stops importing `atom_client`. The cycle goes away.
- An import-boundary test for the layers: each one imports only those below it, `factory_core` imports no media and no server, `atom_media` imports no CLI.
- Exit: the two imports of `atom_client` by `factory_adapters` are gone and the boundary test passes. No change of behavior: the whole suite stays green and one complete production runs.

### Stage 4: harden the server, in `atom-server` (4 to 5 days)

The improvement of the server itself. It is done in its own repository, with its own CI, and published as one of its own releases.

- **Asynchronous jobs.** `POST /jobs` for an image or a render returns an id at once; `GET /jobs/{id}` says state, progress and estimated time; `GET /jobs/{id}/result` gives the file, with `Range` and a SHA-256 so that a transfer resumes. An idempotency key makes a retry ask for the same job instead of a new one. `DELETE /jobs/{id}` cancels. A response is never one long request again.
- **Leases.** A GPU slot is a lease with a heartbeat and a time limit, so that one that nobody renews is released by itself.
- **Visibility.** `/status` says what is running (kind, start, progress, estimate) and who waits. Every log line has a timestamp and a request id, including the lines of the render service. A response that cannot be delivered is logged with its cause (already in code, not yet deployed).
- **`/health` and `/ready`** with the meaning of each written down.
- Exit: a client that is killed in the middle of a render reconnects and gets the result; a stuck slot frees itself; the cause of a stall is in the log.

### Stage 5: providers, in `atom` (1 to 2 days)

The ports exist after Stage 3, so this stage is the adapter for the job API of the server and a second provider chosen by configuration with a fallback.

- Exit: `image.generation` and the GPU render choose their provider from configuration, and a production records which provider made each image.

## Effort

| Stage | Where | Days | Can stand alone |
| --- | --- | --- | --- |
| 0 Safety net | `atom` | 1 to 2 | yes |
| 1 Make the server able to leave | `atom` | 1 to 2 | yes |
| 2 The new repository | `atom-server` | 1 to 2 | after 0 and 1 |
| 3 Layer the client | `atom` | 3 to 4 | yes, and in parallel with 2 |
| 4 Harden the server | `atom-server` | 4 to 5 | after 2 |
| 5 Providers | `atom` | 1 to 2 | after 3 and 4 |
| **Total** | | **11 to 17** | |

The days are an estimate for one person who knows this code. The server is its own repository after 3 to 6 days (Stages 0 to 2), and what is left is done in the repository that owns it. The layering of the client (Stage 3) is worth doing even if the server never left: it removes the cycle that makes every change to the command line a risk for the runtime.

## Risks

- **Installed nodes.** Tags are immutable and the raw URLs stay, so a node installed from `server-v0.4.35` keeps working. The old paths in `atom` are archived, not deleted.
- **Drift between two repositories.** Contract tests on both sides and a compatibility table. Without them the split costs more than it gives; that is why Stage 0 comes first.
- **The Node project is used twice.** The server installs `hyperframes/` with `npm ci`, and the client renders locally with the same project. After the split each side owns its lock file, and their versions have to be checked, not assumed equal.
- **Windows access.** Stages 1 and 3 end with an install on the node, which only its owner can do.
- **Retiring the motion Skills of the server.** It removes a capability for anyone who used it outside the Factory.

## Decisions for the owner

1. Retire the server motion Skills, or keep them and vendor `media_motion`? Retiring them leaves the server with no code in common; it stops serving `atom skill motion-*` through the server, which the Factory does not use.
2. Who runs the install on the Windows node at the end of Stage 2, and when. Only its owner can.
3. Release assets with a checksum (recommended), or keep downloading files by tag?
4. Names: keep `atom` and create `atom-server` (recommended), or rename. A rename of `glyfo/atom` breaks the formula, the installer and the README unless each is updated first.
