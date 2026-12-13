# Where the folders live: the layout of the repositories

Status: steps 1 and 2 are done; steps 3 and 4 and the move of the data folders are not. It follows [skills-structure-plan.md](skills-structure-plan.md) and [atom-server-separation-plan.md](atom-server-separation-plan.md).

## Today (measured)

`atom` has 60 entries at its root. Three kinds of thing are mixed there:

```
atom/                          (glyfo/atom)
|- atom.py  server_*.py  install.ps1  atom.json        THE SERVER (leaves for atom-server)
|- atom_client.py  atom_skill_registry.py              the command line, 3,022 lines
|- atom_skill/  atom_media/                            the protocol of a Skill and the media libraries (new)
|- factory_core/  factory_adapters/                    the kernel of the runtime, and produce.py
|- media_*.py  scene_assets.py  newsletter_*.py        media libraries, flat at the root
|  local_skills.py  voice_runtime.py  brand_factory.py  motion_image.py
|- definitions/                  the newsletter video: factories/ skills/ artifacts/ examples/
|- definitions-short-video/      the short video:      factories/ skills/ artifacts/ examples/
|- factories/ skills/ artifacts/ the Brand Factory (and skills/upstream: third-party notes)
|- hyperframes/  media-blocks/  media_profiles/  style_profiles/  voice/  schemas/
|- tests/  docs/  scripts/  examples/  Formula/
```

## The rule for definitions

**One root of definitions for each Factory.** Core loads a root that has `factories/`, `skills/` and `artifacts/`, and an id is unique inside a root. Four Artifact ids already repeat between the three sets with different contracts (`resolved-media-profile`, `approved-storyboard`, `storyboard`, `brand-profile`), so the sets cannot be merged into one root without renaming Artifacts, and they should not be: each Factory evolves and ships on its own. The shared part is code, not definitions, and that lives in `atom_media`.

## After: the `atom` repository

```
atom/                          (glyfo/atom)
|- atom_cli/                   the command line: parsers and dispatch only
|- atom_capabilities/          ports and providers: atom-server, cloudflare, local
|- atom_media/                 the media libraries (what the flat media_*.py become)
|- atom_skill/                 the protocol of a Skill and the helpers that read a request
|- factory_core/               the kernel of the runtime, stdlib only
|- factory_adapters/           produce.py: start, decide, progress, cost
|- definitions/                one folder for each Factory, each one a root of Core
|    |- newsletter-video/      factories/  skills/<group>/<id>/  artifacts/  examples/
|    |- short-video/           factories/  skills/<group>/<id>/  artifacts/  examples/
|    \- brand/                 factories/  skills/<group>/<id>/  artifacts/
|- assets/                     hyperframes/ (local render)  media-blocks/  media_profiles/  style_profiles/  voice/
|- vendor/                     skills-upstream/ (third-party notes that were skills/upstream)
|- schemas/  tests/  docs/  scripts/  Formula/
```

What moves:

| From | To | Why |
| --- | --- | --- |
| `definitions/` | `definitions/newsletter-video/` | The name says which Factory |
| `definitions-short-video/` | `definitions/short-video/` | One parent for all Factories |
| root `factories/`, `skills/foundation`, `artifacts/` | `definitions/brand/` | The Brand Factory is a Factory like the others |
| root `skills/upstream/` | `vendor/skills-upstream/` | It is third-party text, not a Skill of Atom |
| `media_*.py`, `scene_assets.py`, `newsletter_*.py`, `local_skills.py`, `voice_runtime.py`, `motion_image.py`, `brand_factory.py` | `atom_media/` | One package instead of 14 flat modules |
| `atom_client.py` | `atom_cli/` and `atom_capabilities/atom_server.py` | Stage 3 of the plan of the server |
| `hyperframes/`, `media-blocks/`, `media_profiles/`, `style_profiles/`, `voice/` | `assets/` | Data of the renderer and the voice, not code |

A Skill stays in the `skills/` folder of its Factory: `definitions/newsletter-video/skills/media/voice.synthesis/`. The path of a Skill is always `definitions/<factory>/skills/<group>/<id>/`.

## After: the `atom-server` repository

```
atom-server/                   (glyfo/atom-server)
|- atom.py  server_gpu.py  server_graphics.py  server_hyperframes.py
|- hyperframes/                server.mjs  package.json  package-lock.json   (its own copy)
|- install.ps1  atom.json
|- contract/                   atom-server-api.v1.json    (it owns the contract)
|- tests/                      test_atom.py  test_server_hyperframes.py  contract tests  the GPU test bench
\- .github/workflows/         tests on every push, and the release with a zip and a SHA-256
```

It has no Skills and no Factories. It offers capabilities (images, renders), and `atom` decides what to do with them.

## After: the `ai-factory` repository

Unchanged: the specification of Core and its conformance suite. The three roots of definitions in `atom` are validated by its validator.

## What changes in the code when the folders move

| Place | Change |
| --- | --- |
| `DEFINITION_SETS` in `factory_adapters/produce.py` | The three names point to `definitions/<factory>/` |
| The tests that build a path to a set | One constant for the root of definitions |
| `tests/skills.py` (the loader of a Skill for tests) | Search under `definitions/*/skills/` |
| `Formula/atom.rb`, `tests/test_packaging.py` | Install `definitions/` whole and the new packages |
| The README and the docs | The new paths |
| The Skill folders | Nothing: they are found by their path under a root |

## Order and state

| # | Step | State |
| --- | --- | --- |
| 1 | `definitions/<factory>/` for each Factory (`newsletter-video`, `short-video`, `brand`) and `vendor/skills-upstream/` | **Done.** The Brand Factory is a Factory like the others, and `atom factory list` shows it |
| 2 | The 22 flat media modules become `atom_media/` | **Done.** They also got shorter names, since the prefix is now the package: `media_review` is `atom_media.review`, `scene_assets` is `atom_media.assets`, `voice_runtime` is `atom_media.voice`, `local_skills` is `atom_media.checks`, `brand_factory` is `atom_media.brand` |
| 3 | `atom_client.py` is split into `atom_cli/` and `atom_capabilities/atom_server.py` | Stage 3 of the plan of the server |
| 4 | The server leaves | Stage 2 of the plan of the server |
| 5 | The data folders (`media-blocks`, `media_profiles`, `style_profiles`, `voice`) move to `assets/` | Not done, on purpose: see below |

### What was kept where it is, and why

- **`media_motion.py` stays at the root.** The server imports it (`from media_motion import SKILLS`), and the installer of the server downloads it by that name. It goes when the server leaves.
- **`hyperframes/` stays at the root.** The installer of the server downloads `hyperframes/server.mjs`, `package.json` and `package-lock.json` by that path. It moves when the server has its own copy in `atom-server`.
- **The other data folders stay for now.** They are found from the package with one line each (`Path(__file__).resolve().parents[1] / ...`), so moving them to `assets/` later is six edits and no more than that. It is not worth a step of its own while the server still reads two of the paths.

### What the move did to the code

| Place | Change |
| --- | --- |
| The 22 modules | `git mv` into `atom_media/`, with their history; imports rewritten in 51 files |
| The 6 modules that read a data folder | The path is computed from the root of the repository |
| `DEFINITION_SETS` | `definitions/<factory>/` for the three Factories |
| The brand Skill | No `sys.path` shim: the executor sets the path |
| `Formula/atom.rb` | Installs `atom_media`, `atom_skill`, `definitions` and `vendor` whole, and three files at the root |
| The tests | One constant for the root of each set of definitions, and the patch targets use the new module names |
