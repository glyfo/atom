# Media Factory: plan to build the model

Status: plan. It follows [media-factory-model.md](media-factory-model.md), which has the design and its validation, and [media-slice-results.md](media-slice-results.md), which measured the cost of the runtime on real data.

## Where it stands

| Piece | State |
| --- | --- |
| The model: thirteen Lines, 26 Stages, 32 Skills, 40 Artifacts, and a recipe | Loads, passes the validator of Core, runs every combination of the recipe with stand-in Skills, and its design rules have tests |
| The runtime core | Runs Factories in the Core format, with a production that chains the Lines of a recipe, and records cost and tokens |
| The delivery Line (`definitions/`) | Real Skills and real contracts. Compared with a finished Run of the old Factory: same package, same subtitles |
| The short-video Factory (`definitions-short-video/`) | Real Skills and agents, from the brief or the recording to the approved video, with three decisions of a person |
| The command line | `atom factory produce`, `decide`, `progress` and `cost` for any Factory in the Core format. The old `atom factory run media` stays for the newsletter video |
| Costs | Skills that run here report a cost of zero, agents report what the CLI reports. The cost per production is `atom factory cost` |

## The sequence and why

The Lines are connected by approved Artifacts, so the first work is what makes a handover cheap, and the last work is the cut-over.

### Phase 0: a store that makes the handover cheap (done)

Built and measured on real data: storage 0.94 times the input, overhead of the core 7.5 to 9.6 percent of the Skill time, and a second Run that adds about 3 KB. The measurements and their limits are in [media-slice-results.md](media-slice-results.md#after-the-shared-store). Left for later: a policy that removes content that nothing uses, and a remembered digest for source files that are imported again.

This is a condition for the Line split, and not an optimization. Nine Artifacts cross from one Line to another, and every approval carries an Artifact forward as a copy. The slice showed 2.3 times the disk and a copy and a hash for every use.

- A store shared by all the Runs, with the content named by its digest, so that the same bytes are kept once.
- A carry-forward that is a reference: the approved Artifact has the same digest as the one it approves, so it costs nothing.
- Hard links or `reflink` where the disk allows, with the stored content read-only.
- A verification that remembers a file it checked while its size, its time and its inode do not change.
- A Run can start from instances of other Runs, with their origin, and not from copies of paths. This is what lets one Line receive what another delivered.

Exit: the delivery slice again, with the storage at most 1.2 times the input and the overhead of the core at most 10 percent of the time of the Skills, and a second Run on the same input adding no copy. If this fails, stop and rethink the split.

### Phase 1: a production that runs the Lines in order (built in `factory_core`, not yet on the command line)

A small piece of Operations, `atom factory produce media`, that reads a recipe, chooses the options from what the operator brings, runs the Lines in the order of their Artifacts, passes the accepted instances from one Run to the next, waits for a person at a gate and resumes. It holds no state of its own: it reads the records. The recipe is resolved and checked by `factory_core/recipe.py`, which exists and is tested.

Exit: the flow test of the model, with real stores and records, runs the eight combinations of the recipe and each can be stopped at any gate and resumed. `atom factory produce media --music song.wav` chooses the music option, and a file that fits two options is refused.

What is built is `factory_core/production.py`, with 13 tests. A production starts from the inputs that the operator brings, chooses the options from them, checks that nothing is missing and that nothing is left over, and records that beginning once. `advance` starts a Run for each Line that has everything it receives, hands over the instances by reference, and stops at the decisions of a person or at a failure. It can be called again in another process and continues from the records, and calling it while it waits changes nothing. `decisions_wanted` says which instance a person is asked to decide on. The Runs have the name of the production and of the Line, and nothing is copied from one to the next. A second production on the same inputs adds no content.

What it does not do yet: the command line `atom factory produce`, which is the work of phase 5; the Lines of a production run one after the other and not at the same time; a Line hands over its results when it is done, and not as soon as each Stage is accepted; there is one trace for each Run and none for the production.

### Phase 2: the contracts

Carry the required fields of the 42 existing contracts into the 41 Artifacts, add the twelve new ones (`approved-*`, `timeline-draft`, `validation-report`, `review-report`, `soundtrack` and the three inputs of the alternatives), and write down which old Artifacts end. Validate each contract against the real outputs of the Run that was kept as a sample.

Exit: every Artifact of the sample Run passes the contract of its new Artifact.

### Phase 3: the Skills, one Line at a time

For each Line, write the adapter of its Skills over the commands of Atom, then compare what it produces with what the old runner produced for the same input. The order follows the cost of being wrong:

| Order | Line | Why in this place |
| --- | --- | --- |
| 1 | `video-delivery` | The slice already has three Skills. Needs subtitles and the review |
| 2 | `master-render` | Local, deterministic, with a render that can be compared byte for byte in its report |
| 3 | `profile-resolution` | Small and pure |
| 4 | `scene-assembly`, `video-composition` | The nine motion techniques and the evaluation of quality |
| 5 | `asset-production` | Needs the image service |
| 6 | `newsletter-intake`, `editorial-development`, `content-adaptation` | They call the language model, so they come when the model service is the thing to measure |

Each Line has a golden comparison: the same input as a finished Run of the old Factory, and a check that the Artifacts of the same kind agree in what the contract says.

Exit for each Line: its comparison passes, a failure of each criterion is tested, and the adapter has no more than about 100 lines.

### Phase 4: what the validation left open

| Work | Where | Done when |
| --- | --- | --- |
| The request of a Skill carries what the Skills before it produced in the same Stage | The runtime core | A check Skill reads the output of a sibling without a file name agreed outside the definitions |
| Skills report their cost: time, API charges, GPU time (done for money and tokens) | Atom | The attempt records carry a cost and `atom factory cost` adds it. GPU time is not reported |
| A person's rejection with a revision request | A finding for Core, then the runtime | A reviewer can ask for a change to one scene, and the Stage runs again with the request |

### Phase 5: the cut-over

Done: the command line for the new runtime (`produce`, `decide`, `progress`, `cost`) and the costs in the Attempt records.

Not done, on purpose: pointing `atom factory run media` to the new production and removing the old runner. Gate G3 asks for a comparison on real work with no worse result and cost, and only one of the thirteen Lines of the newsletter video has real Skills. The old runner is the only thing that makes a newsletter video today, so it stays until the Lines of phase 3 exist. The short-video Factory has no old runner and uses the new runtime only.

When the Lines of phase 3 are done: point `atom factory run media` to the new production, keep the old runner for one release for a comparison on real work, then remove the old runner, the old definitions, the bindings and the two names of the Line fields.

Exit: one runtime, one set of definitions, and the old tests of the Media Factory replaced by the golden comparisons.

### Phase 6: use it to answer the commercial questions

- The cost of a finished and accepted video, from the records of real work.
- Variations of one approved video as new Runs of the composition and the delivery, with the cost of each variation.
- The next kinds of video as intake Lines, starting with the product showcase.

## Decisions and gates

| Gate | After | Decision |
| --- | --- | --- |
| G0 | Phase 0 | If the store does not reach its target, do not split the Lines, and keep the model with fewer handovers |
| G1 | Lines 1 and 2 of phase 3 | If an adapter needs code inside the core, stop: the model failed its own test |
| G2 | Phase 4 | The finding for Core on revision requests is published before more Lines with reviews are built, so that they are not built twice |
| G3 | Before the cut-over | The comparison on real work shows no worse result and no worse cost than the old runner |

## Risks

- **The handover cost.** If the shared store does not remove it, the nine-Line split costs more than it gives, and the answer is fewer, longer Lines.
- **The language-model Stages are the least tested.** The agent adapters were tested with simulated programs, never with a real model. The real ones come last, so that the rest does not wait for them.
- **Recipes grow.** Each new choice doubles the combinations that must be checked. The check is automatic, and a recipe with many choices should be split.
- **Contracts are slow and easy to underestimate.** Forty-odd contracts with fields that were never written as a schema.
- **The old runner keeps changing.** Every change to it in the meantime has to be repeated in the model.

## What does not change

Core has no new requirement for this plan, except one finding: a revision request. No code of media enters `factory_core`, and a test keeps it out.
