# Media Factory: the model, diagnosed and redesigned

Status: version 2 of the design, with definitions that load and pass the rules of Core, and that run in turn with stand-in Skills. It is not wired to the Skills of Atom yet. The definitions are in `tests/fixtures/media_model/`, `tests/test_media_model.py` keeps the design rules, and `tests/test_media_model_flow.py` runs the nine Lines one after the other. The plan to build it is in [media-factory-plan.md](media-factory-plan.md).

## What was wrong

The Media Factory has one Line of 27 Stages. The count is a symptom. The model had five defects.

1. **A Stage was a tool call.** Twenty of the 27 Stages use one Skill that has the name of the Stage, and each one wraps one command of Atom. Core says that a Skill that only restates a Stage is not a Skill (DEF-042). A Stage should be a transformation with a result that something consumes or a person approves, and the Skills are the techniques that it uses.
2. **Checks were Stages.** `motion.evaluate`, `audio.evaluate`, `captions.verify`, `quality.evaluate` and `video.validate` exist to check the result of another Stage. A check of an output is acceptance of the Stage that produces it (DEF-012), and a Skill can return the verdicts.
3. **Review material was a Stage.** `scene.preview` and `sequence.preview` only made something a person could look at. That is an extra output of the Stage that has the material.
4. **Decisions were fields.** Six Stages carried a `gate`, and three more existed only to hold a review. In Core a decision of a person is a Stage of its own, with one input and one output.
5. **The Line did not stop at an approval.** Thirteen phases of one production ran as one Line. A Line should end where an approved Artifact can be reused by another Line, such as the storyboard, the asset set or the master.

The old order was also a list of `depends_on`, so independent Stages ran one after another, and `quality-report` and `timeline` had two producers each.

## The design rules

| Rule | What it means |
| --- | --- |
| R1 | A Stage produces an Artifact that another Stage consumes or a person approves. No Stage exists only to call a tool |
| R2 | The check of an output is part of the Stage that produces it, through a Skill that returns verdicts. It is a Stage of its own only when it is reusable alone, expensive, or done by someone else |
| R3 | A decision of a person is a `human` Stage with one input, one output named `approved-...`, and no Skill |
| R4 | Material for review is an output of the Stage that has it |
| R5 | A Line ends where an approved Artifact can be reused. At most seven Stages |
| R6 | A Skill is a capability, named as a noun (`video.rendering`), shared by the Stages that need it. A Stage is named for its transformation (`video.render`) |
| R7 | One producer for each Artifact in the whole Factory |
| R8 | A Stage with an open choice declares a closed set of Skills and a mode that says how much freedom it has |
| R9 | A Stage states its executor. A Stage of commands is `logic` and a Stage of instructions is `agent`, and a Stage does not mix them, because an agent is given instructions only. The default of Core would send every `guided` Stage to an agent |
| R10 | The input of a Line is one kind of document. Another kind of source gets its own intake Line that delivers the same `content-brief`, and the Lines after it do not change |

## The model

Nine Lines, 23 Stages, 30 Skills and 37 Artifacts. The largest Line has six Stages. One Stage is run by an agent, six by a person and sixteen by commands, and each says so.

| Line | Stages | Delivers |
| --- | --- | --- |
| `newsletter-intake` | `source.extract` | the content brief |
| `profile-resolution` | `profile.resolve` | the profile of the production |
| `editorial-development` | `treatment.design`, `treatment.approve`, `narration.produce`, `storyboard.plan`, `storyboard.approve` | approved treatment, approved storyboard, narration, scene plan |
| `content-adaptation` | `content.adapt` | social, article and email versions |
| `asset-production` | `assets.produce`, `assets.approve` | approved asset set |
| `scene-assembly` | `scenes.build`, `scenes.approve` | approved scene components, previews |
| `video-composition` | `timeline.compose`, `motion.design`, `timeline.approve` | approved timeline, motion plan |
| `master-render` | `video.render`, `audio.mix` | master video, motion and audio reports |
| `video-delivery` | `subtitles.generate`, `thumbnail.generate`, `video.validate`, `video.review`, `video.approve`, `deliverables.package` | the video package |

`motion.design` is the Stage that fits the model best: it declares nine motion techniques and the quality evaluation, and chooses among them. Most of the old Stages were the opposite, one command each.

## From the old Stages to the new ones

| Old Stage | Now |
| --- | --- |
| `profile.resolve` | `profile.resolve`, in its own Line that every video Line shares |
| `content.extract` | `source.extract` |
| `video.blueprint.design` | `treatment.design` |
| `content.adapt` | `content.adapt`, in its own Line |
| `voice.generate` with the gate of the treatment | `treatment.approve` and `narration.produce` |
| `scene.plan` | `storyboard.plan` |
| `assets.produce` with the gate of the storyboard | `storyboard.approve` and `assets.produce` |
| `assets.review` | `assets.approve` |
| `scene.component.build` and `scene.preview` | `scenes.build`, which produces the previews |
| `scene.review` | `scenes.approve` |
| `timeline.compose` | `timeline.compose` |
| `motion.design`, `quality.evaluate` and `sequence.preview` | `motion.design`, with the quality evaluation as a Skill and the preview as an output |
| `sequence.review` | `timeline.approve` |
| `video.render` and `motion.evaluate` | `video.render`, with the motion evaluation as a Skill and the report as an output |
| `audio.mix` and `audio.evaluate` | `audio.mix`, with the audio evaluation as a Skill and the report as an output |
| `subtitles.generate` and `captions.verify` | `subtitles.generate`, with the verification as a Skill |
| `thumbnail.generate`, `video.validate`, `video.review` | the same, with `quality.evaluation` shared by two Stages |
| `deliverables.package` with the release gate | `video.approve` and `deliverables.package` |
| `release.approve` | removed: the recorded decision of `video.approve` is the release evidence |

## What improves

- **Parallelism by definition.** Subtitles, still, validation and review no longer wait for each other, and the narration and the storyboard run together. The order comes only from the Artifacts.
- **Reuse.** Approving the storyboard once serves many variations, and one approved asset set serves several formats. A change to the delivery repeats only the delivery.
- **One producer for every Artifact.** `quality-report` and `timeline` are no longer written by two Stages.
- **Skills mean something.** Thirty capabilities, shared (`video.composition` and `quality.evaluation` serve two Stages each), instead of 36 names that mostly echo Stages.
- **Decisions are visible.** Six `human` Stages, one for each decision, each bound to the content it approves.

## What the model does not solve

- **A person who asks for a revision.** Core treats the rejection of a person as a failure of the Run. The review loops of the old Media Factory asked for a change to one scene and ran again. In the new model a revision is a `rerun_stage` of the Stage that produced the result, with the request recorded as evidence. A way to say "rejected with a revision request" inside the definition is not in Core, and it is a candidate for a finding.
- **One result for each element.** Scenes are built in one Stage, and per-scene retries are not modeled. Variations are one Run each.
- **Contracts.** The Artifacts in the fixture have only a format. The required fields of the 42 existing contracts have to be carried over when the Factory is migrated.
- **The cost of the model.** More Lines mean more handovers: nine Artifacts cross from one Line to another. Each crossing is a copy and a check, and the delivery slice measured what that costs.

## Checked

The definitions load with the loader of the runtime core, which checks the rules of Core, and they pass the validator of Core. The test checks the design rules: no Line over seven Stages, one producer for each Artifact, every input of a Line delivered by another Line or external, no cycle between Lines, no Skill with the id of a Stage, six human Stages of the right shape, and checks inside the Stages that produce the result.

## Was the first proposal correct

The direction was right and six details were wrong. Each was found by checking the design against something that could prove it wrong, and the first four are fixed in version 2.

| Found by | What was wrong | Version 2 |
| --- | --- | --- |
| Reading how Core chooses an executor | The default of DEF-017 sends a Stage that does not state its executor to an agent unless it is `deterministic`, and nine Stages that run commands were `guided` or `adaptive` without one | Every Stage states its executor (R9) |
| Trying to run the Stages | Three Stages mixed instructions and commands. An agent is given instructions only, so the command Skill would never have run | The loader refuses the mix, and the Stages were corrected |
| Asking whether another kind of video fits | `editorial-development` required a newsletter, which closes the model to products, data and ads | An intake Line per kind of source (R10) |
| Running the nine Lines in turn | Not a defect: it passes, and it shows that six Artifacts stay inside their Line and that none is produced without being used | Kept as a test |
| Comparing with the old Factory | The four optional inputs of the old runner have no place: operator narration, music, a storyboard seed and a request for content | Open, needs a decision (below) |
| Reading the runtime | A check Skill inside a Stage is called with the inputs of the Stage and not with what a sibling Skill just made. It works only through the shared workspace | Open: the request must carry what was produced so far |
| Comparing with the old Factory | The review of each scene, with its decision and its revision target, was an Artifact, and now only the decision of the gate is recorded | Open, see the limits |

## Open decisions

- **Optional inputs.** Core has no optional input, and the Web use case already ran into it. Media needs it for music and for narration that a person supplies. Options: a finding for Core, or one Line variant for each case. A finding for Core is the better one, because two use cases show the need.
- **Revision requests.** A person who rejects with a request for a change.
