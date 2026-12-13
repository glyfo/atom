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

## Decision

Separate the server into its own repository, `atom-server`, in four stages that each stand alone. Each stage can be stopped without leaving a half state.

Why: the server has another runtime (Windows, GPU, model files), another audience (whoever runs the node), another release cadence, a security boundary (it holds tokens and model paths) and no code in common with the client except one module that can be dropped. The client then treats the server as one provider of capabilities among others, as in [the strategy analysis](#): the Cloudflare or any other provider sits beside it behind the same port.

Why not at once: the contract is not written and nothing tests it. Splitting first would freeze the guesses.

## Plan

### Stage 0: a safety net (1 to 2 days)

- A CI workflow that runs the full suite on every push, with `ffmpeg` and without GPU, and a second one that runs the server tests alone.
- A written contract of the four paths the client uses, `contract/atom-server-api.v1.json`: request, response, errors, and the `api_version` and capabilities of `/status`.
- Contract tests on both sides against the same document: the client against a fake server built from it, the server against the same cases.
- Exit: both halves are green in CI, and a change to a path breaks a test on the other side.

### Stage 1: separate inside the repository (2 to 3 days)

- `git mv` the server files, the installer, `atom.json` and the server tests into `server/`. The installer base URL gets the new path.
- Decide `media_motion`: **retire the server motion Skills** (recommended), so that the server shares nothing. The old `atom skill motion-*` through the server stops. If someone uses it, vendor a copy with a test that both copies agree.
- An import-boundary test in each direction, like the one that keeps domain words out of `factory_core`: `server/` imports nothing of the client and the runtime imports nothing of `server/`.
- Exit: `server/` could be copied out and its tests would pass alone. Verify the install on the Windows node (this needs the owner at the machine).

### Stage 2: harden the server (4 to 5 days)

The improvement of the server itself; it also stands without Stage 3.

- **Asynchronous jobs.** `POST /jobs` for an image or a render returns an id at once; `GET /jobs/{id}` says state, progress and estimated time; `GET /jobs/{id}/result` gives the file, with `Range` and a SHA-256 so that a transfer resumes. An idempotency key makes a retry ask for the same job instead of a new one. `DELETE /jobs/{id}` cancels. A response is never one long request again.
- **Leases.** A GPU slot is a lease with a heartbeat and a time limit, so that one that nobody renews is released by itself.
- **Visibility.** `/status` says what is running (kind, start, progress, estimate) and who waits. Every log line has a timestamp and a request id, including the lines of the render service. A response that cannot be delivered is logged with its cause (already in code, not yet deployed).
- **`/health` and `/ready`** with the meaning of each written down.
- Exit: a client that is killed in the middle of a render reconnects and gets the result; a stuck slot frees itself; the cause of a stall is in the log.

### Stage 3: the new repository (1 to 2 days)

- Create `glyfo/atom-server` with its history (`git filter-repo` on the server paths) and archive the paths in `atom` with a pointer. Old tags stay where they are, so installed nodes keep working.
- A release workflow that publishes one zip of the server and its SHA-256 for each tag, and an installer that downloads that asset and verifies the checksum, instead of eight raw files.
- The runtime pins `contract/atom-server-api.v1.json` by tag and states the minimum `api_version` it needs. A compatibility table lives in both READMEs.
- Exit: a clean Windows install from the new repository passes `atom factory doctor`.

### Stage 4: the runtime treats the server as a provider (2 to 3 days)

- Ports `ImageProvider`, `RenderProvider`, `TextProvider`, an adapter for the Atom Server over the contract with submit, poll and download, and configuration that chooses a provider and a fallback.
- A second provider (Cloudflare Workers AI for images) is then a small piece of work, not a change of the Skills.
- Exit: `image.generation` and the GPU render choose their provider from configuration, and a production records which provider made each image.

## Effort

| Stage | Days | Can stand alone |
| --- | --- | --- |
| 0 Safety net | 1 to 2 | yes |
| 1 Separate inside | 2 to 3 | yes |
| 2 Harden the server | 4 to 5 | yes |
| 3 New repository | 1 to 2 | after 0 and 1 |
| 4 Providers | 2 to 3 | after 2 |
| **Total** | **10 to 15** | |

The days are an estimate for one person who knows this code. Stages 0 to 2, 7 to 10 days, give most of the value, and the repository can be split afterwards without more design.

## Risks

- **Installed nodes.** Tags are immutable and the raw URLs stay, so a node installed from `server-v0.4.35` keeps working. The old paths in `atom` are archived, not deleted.
- **Drift between two repositories.** Contract tests on both sides and a compatibility table. Without them the split costs more than it gives; that is why Stage 0 comes first.
- **The Node project is used twice.** The server installs `hyperframes/` with `npm ci`, and the client renders locally with the same project. After the split each side owns its lock file, and their versions have to be checked, not assumed equal.
- **Windows access.** Stages 1 and 3 end with an install on the node, which only its owner can do.
- **Retiring the motion Skills of the server.** It removes a capability for anyone who used it outside the Factory.

## Decisions for the owner

1. Do the split after Stage 2, or start with it? The recommendation is after.
2. Retire the server motion Skills, or keep them and vendor `media_motion`?
3. Who runs the install on the Windows node at the end of Stages 1 and 3, and when.
4. Release assets with a checksum, or keep downloading files by tag?
5. The name of the new repository.
