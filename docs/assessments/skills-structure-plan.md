# Skills: where they are developed and how they are structured

Status: steps 1 to 4 are done. Steps 5 to 7 are the plan.

## The model does not change

A **Skill** is the entity of Core: a capability that a Stage uses, defined by a `skill.yaml` and an entry point that is code or instructions. It keeps that name in the definitions, in the folders, in the tests and in the command line. Nothing in this plan renames it.

An earlier version of this plan proposed to rename the command group `atom skill` to `atom tool`. That was a mistake of reasoning: it answered a problem of the command line by renaming an entity of the model. The problem is real, and the plan below solves it the other way round: the command line follows the model.

### The problem

`atom skill <command>` has 41 commands. They are the **previous generation of Skills**, from when a Skill was a command of the CLI. The Skills of today are folders with a `skill.yaml`. So the same word names two systems that do not know each other:

| | Core Skills | `atom skill <command>` |
| --- | --- | --- |
| What it is | A folder `skills/<group>/<id>/` with `skill.yaml` and `run.py` or `SKILL.md` | A command registered in `atom_client.py` |
| Defined in | The definitions of a Factory | The parser of the CLI |
| Used by | The Stages of the Factories | A person, by hand |
| Count | 42 ids | 41 commands |

## How a Skill is built today

```
skills/<group>/<id>/
    skill.yaml     the definition of Core
    run.py         the handler, `handle(request, workspace)`, and `serve(handle)` at the end
  or SKILL.md      the instructions of an agent
atom_skill/        the protocol of a Skill: request, result, errors, `local`, `serve`, and the helpers that read a request
atom_media/        the libraries: ffmpeg, audio, speech, render, composition, images, projects
```

A Skill does one thing, has one meaning in every set of definitions, calls the libraries in its own process and never the command line, and is covered by a test that runs it with the real tool.

## What was done

| Step | Result |
| --- | --- |
| 1 Each handler lives in the folder of its Skill | 38 `run.py` that are the handler; no `sys.path` shims; the executor sets the path once |
| 2 One meaning for each id | `recording.transcription`, `script.narration` and `storyboard.rendering` in short-video; a test that no id repeats between sets |
| 3 No subprocess to the CLI | The 7 calls use `atom_media`; `invoke` is gone |
| 4 A Skill does one thing | Four Skills that chose by output became eight; `by_output` is gone |
| Guard | `tests/test_skill_sources.py` checks every source for names that are undefined or hidden |

## What is left: make the command line follow the model

| # | Change | Result | Days |
| --- | --- | --- | --- |
| 5a | `atom skill list` | Lists the Skills of every set of definitions: id, kind, the Stages that use it, what it needs | 0.5 |
| 5b | `atom skill run <id> --input <artifact>=<path> [--produced <artifact>=<path>]` | Runs one real Skill alone, as the executor would, and prints its outputs, its verdicts and its cost. It is the diagnostic route that the README describes with the old commands | 1 to 1.5 |
| 5c | `atom skill new <group>/<id> --kind executable\|instructional` | Writes the folder, the definition, the entry point and the test of a new Skill | 1 |
| 5d | `atom skill check` | Loads the definitions, runs the validator of Core, the static checks and the rule that an agent gets every Artifact that its instructions name | 0.5 to 1 |
| 6 | Retire the 19 old commands that a Skill replaced | Each one prints "use `atom skill run <id>`" for one release and then goes, with its parser code and its tests | 1 to 2 |
| 7 | Place the 22 that are not Skills | 16 effect components under `atom effect <name>`, 3 media utilities under `atom media`, 2 server commands under `atom server`, and `list` is replaced by 5a | 0.5 to 1 |
| | **Total** | | **4.5 to 7** |

### The 41 commands, one by one

| Kind | Commands | Where they go |
| --- | --- | --- |
| Replaced by a Skill (19) | `scene-compose` and `scene-plan` (`scene.planning`, `scene.composition`), `scene-components` (`scene.composition`), `scene-assets` (`image.generation`), `scene-effects` (`timeline.composition`), `scene-render` (`video.rendering`), `scene-review` (`video.evaluation`), `video-package` (`delivery.packaging`), `voice-generate` (`voice.synthesis`), `audio-transcribe` (`speech.transcription`), `audio-mix` (`audio.mixing`), `audio-evaluate` (`mix.evaluation`), `video-validate` (`video.validation`), `captions-verify` (`captions.verification`), `thumbnail-generate` (`thumbnail.capture`), `content-extract` (`source.extract`, `brief.verification`), `content-adapt` (`content.adapt`, `content.verification`), `motion-evaluate` (`motion.evaluation`), `release-record` (the Stage `video.approve`) | Retired in step 6 |
| Effect components of the composer (16) | `kinetic-type`, `image-parallax`, `image-motion`, `stat-callout`, `brand-motion-kit`, `editorial-pacing`, `lower-third`, `quote-card`, `kinetic-captions`, `number-counter`, `bar-chart`, `line-chart`, `flow-diagram`, `section-label`, `image-treatment`, `scene-transition` | `atom effect <name>`: blocks that a recipe applies, not Skills |
| Server capabilities by hand (2) | `prompt-to-image`, `motion-image` | `atom server ...` |
| Local media utilities (3) | `image-to-motion`, `style-preview`, `audio-inspect` | `atom media ...` |
| The list (1) | `list` | `atom skill list` |

## What does not change

- The word Skill, in Core, in the definitions, in the folders and in the CLI.
- The rule that a Skill id is a noun capability that differs from every Stage id.
- Where Skills are developed: in `atom`, next to the Factory they serve. Imaging and rendering belong to `atom-server` as capabilities, not as Skills.

## Order

5a to 5d first, since they replace the old route and let step 6 delete it with confidence. Step 7 can be done with the layering of the client in the plan of the server, which moves the same code.
