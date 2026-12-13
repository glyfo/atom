# Short-video strategy of the Media Factory

Evaluation of the proposal "one Factory, two Lines (faceless, talking-head) that produce the same `base-track` and then share Stages". Fixture: `tests/fixtures/short_video/`. Tests: `tests/test_short_video.py`. No change to Core.

## What holds

- Two ways in that deliver the same Artifact type, then one production, is the alternative-Lines pattern of this model. The recipe `short-video` offers the two ways in as the alternatives of the slot `source`; the order comes from the Artifacts.
- Every output travels as an `.aifact` instance and the second Line receives the first one's `base-track` by reference.
- Agent Stages keep instructional Skills, logic Stages keep executable ones.

## What changed, and why

| Proposal | Result | Reason |
| --- | --- | --- |
| Two Lines that both list the shared Stages | Three Lines: `faceless-intake`, `talking-head-intake`, `short-video-production` | A Stage listed in two Lines is two definitions of one thing. The shared part is a Line of its own and the recipe chains it after either way in. |
| `storyboard.review` takes `storyboard` and `storyboard-preview` | It takes `storyboard-preview` only, which packages `storyboard.json` with the stills; `approved-storyboard` carries the same content | A human gate has exactly one input and one output (the loader rejects the proposal). |
| Logic Stages `narration.synthesize`, `recording.transcribe` with "ninguno" Skills | Skills `voice.synthesis`, `speech.transcription` | A `logic` Stage runs its listed Skills in order; with none it does nothing. |
| `storyboard.preview` and `video.render` use the instructional `overlay.pieces` | Executable `overlay.rendering` and `video.rendering`; `overlay.pieces` stays on the agent Stage that designs | A Stage runs commands or gets instructions, never both. |
| `base-track` as a type | A directory Artifact with `manifest.json` (duration and timing) | Both producers must satisfy one contract, so a voice synthesized from text and a cut from a recording are interchangeable. |
| Factory outputs `short-video` | Also `base-track` | Core requires the Factory to declare every Line output. |

## Decisions applied

- **A person approves the base track.** The first Stage of `short-video-production` is `track.review` (human: `base-track` in, `approved-base-track` out). The gate lives in the shared Line, so it is defined once for both ways in. Nothing after it reads the unapproved track.
- **A person approves the finished video.** The last Stage is `video.approve` (`short-video` in, `approved-short-video` out). The Line ends at that approval, and the Factory delivers `approved-short-video` and `base-track`.
- **The profile reaches the work.** `resolved-media-profile` is an input of `script.write` (brand voice) and of `storyboard.design` (overlays follow the brand and the format), so both Lines and the production receive it.
- **The base track has audio in its contract.** It requires `manifest.json` and `audio.wav`, the same for both producers.

Not done: the Skills are still stand-ins. `voice.synthesis` and `speech.transcription` have commands in Atom; `overlay.rendering` and `video.rendering` for this short-video format do not exist yet.

## Validation

Core validator `validate_definitions.py` passes. Both recipe options plan and run to `approved-short-video`, through the three human gates, with stand-in executors; each runs only its own Stages. Mutation: giving the review gate two inputs is rejected.
