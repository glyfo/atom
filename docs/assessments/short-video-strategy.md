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

## Open points, not applied

- The intake Lines end at an agent's output with no person's approval. A cut made by an agent probably needs a `track.approve` gate, and the final `short-video` an approval too. Adding them changes the strategy, so the decision is yours.
- No brand or format profile enters the strategy. `storyboard.design` has only the `base-track`; brand voice appears only in `script.write`. A `resolved-media-profile` input to the design Stage would let overlays follow the brand.
- `base-track` has no checked contract for audio content (only `manifest.json` is required).

## Validation

Core validator `validate_definitions.py` passes. Both recipe options plan and run to `short-video` with stand-in executors; each runs only its own Stages. Mutation: giving the review gate two inputs is rejected.
