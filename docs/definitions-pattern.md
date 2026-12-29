# Definitions own the policy; Atom owns the mechanism

(The four layers, and where each kind of change goes: `docs/architecture-boundaries.md`.)

Atom runs a Factory: it executes Skills, calls the models, keeps the records and the trace. What a Factory *wants* (what its director is told, what a reviewer looks for, how long a scene may last, what a picture
may show) belongs to the Factory and is changed in its definitions. A change of that kind is never a release of Atom.

## Where each kind of thing lives (the places that the AI Factory specification already has)

| What | Where | Changed by |
|---|---|---|
| What an agent or a reviewer is told | the `SKILL.md` of an instructional Skill (`## section` blocks when a Skill needs several texts) | editing the file |
| The shape of an output, which the agent is told | the Artifact: `required_fields` in `artifact.yaml`, and an optional `schema.json` beside it (told to the agent; only the required fields are checked) | editing the file |
| Examples and longer knowledge of a Skill, which the agent can read | `examples/` and `references/` in the Skill folder | editing the files |
| A limit, a list, a pattern, a threshold | the **profiles** that enter a production as Artifacts (`quality` -> `policy`, `composition` -> `imagery`, `format`, `brand`) | editing the profile that is given to `atom factory produce` |
| Whether a Stage result is good enough | the `acceptance` criteria of the Stage (`deterministic`, `semantic` judged by a model, `human`) | editing the Stage |
| What the decision of a person writes into the approved Artifact | `contract.from_decision` of that Artifact: field → `decision`, `role`, `reason` or `decided_at` | editing the file |
| A decision of a person on several documents, or that gives several | a `human` Stage; the person gives each output with `atom factory decide ... --output artifact=FILE` | editing the Stage |
| Which Skills a Stage uses, in which order | the Stage and the Line | editing them |
| How a Skill runs, how the node is called, how time and cost are recorded | the code of Atom (`atom_media`, `factory_adapters`, `atom_skill`) | **a release** |

A Skill that calls a reviewer reads its words from the instructions of a sibling Skill (`atom_skill.instructions.sections_of(__file__, "image.review")`), and its numbers and lists from the profile in its request
(`profile["quality_policy"]`, `profile["imagery"]`). The code keeps the text and the numbers it was written with as the **default**, for a set or a profile that says nothing.

## How to tune without releasing

    atom definitions export newsletter-video ~/work/newsletter-video     # a copy of the set to edit
    # edit a SKILL.md, or the profiles in examples/
    atom factory produce MY-ROUND --definitions ~/work/newsletter-video --recipe newsletter-video --input ...

The production records the digest of the set it ran with, so two rounds with two sets can be compared.

## The rules for a new Skill

1. A text that a model reads is never a string in Python: it is a `SKILL.md`.
2. A number or a list that a person may want to change is never a constant in Python: it is a key of a profile, with the constant as the default.
3. If you catch yourself writing a regular expression of words to refuse, or a prompt, or a threshold, in a file of Atom: stop and put it in the set.
4. A test checks that the default of the code and the shipped file say the same (`tests/test_instructions.py`), so that the two cannot drift.
