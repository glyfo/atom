# What is the Core, what is Atom, what is the Factory, what is a Skill

A change goes in exactly one of the four layers below. If it is in the wrong one, a release of Atom is made for something that is not Atom's, and the same prompt is "improved" in a new version again and again.
This page is the rule. `tests/test_atom_holds_no_prompts.py` enforces the part of it that is easiest to break.

## The four layers

| Layer | What it is | Where it lives | Changes by |
|---|---|---|---|
| **1. The AI Factory specification (Core)** | The contract: Definitions, Operations, Business Output, Run states, Stage contract, acceptance criteria and their verification sources. Generic; knows nothing of video, images or newsletters. | the `ai-factory` repository (`spec/`, `reference/`) | a decision about the specification |
| **2. The Atom runtime** | Runs any Factory in the Core format: Coordinator, records, gates, costs, trace, revision of a failed Line, per-Skill time limits, caches. Generic: it must work for a Factory that has nothing to do with media. | `factory_core/` (the Core runtime, untouched) and `factory_adapters/` | **a release of Atom** |
| **3. The Atom capabilities** | What Atom can do on the Mac and on the GPU node: draw a picture, render a video, speak, listen, call a model, measure a file. The mechanism that a Skill uses. | `atom_media/`, `atom_capabilities/`, `atom_skill/`, `atom_cli/`, the Atom Server | **a release of Atom** (and of the Atom Server) |
| **4. The Factory (a set of definitions)** | Everything that says what *this* Factory wants: its Lines and Stages, the Skills (instructional `SKILL.md` and executable `run.py`), the profiles it is given, and the settings of how it runs. | `definitions/<set>/` and the profiles (`media_profiles/`, the `examples/` of the set) | **editing the set**; no release |

A Skill is a unit of layer 4 that *uses* layer 3. Its `run.py` is glue (read the request, call the capability, return verdicts); the words and the numbers are not in it.

## Where does it go? (answers for the cases that came up)

| It is... | It goes in | Not in |
|---|---|---|
| The prompt that the image model is given (suffix against letters, the simpler wording of a retry, the template of a new subject) | `imagery` of the composition profile | `atom_media/assets.py` |
| What the picture reviewer is told (technical, message, repeat) | `## sections` of `skills/media/image.review/SKILL.md` | `atom_media/image_review.py` |
| What the video critic is told | `skills/media/video.critique/SKILL.md` | `atom_media/video_critique.py` |
| What the director is told to write | `skills/media/visual.storytelling/SKILL.md` | a Python check message |
| The list of subjects that are refused, the safe subjects, how many retries before one is kept | `imagery` of the composition profile | a regular expression in a `run.py` |
| Limits of the blueprint (scenes, words, seconds of voice) and of a scene | `quality_policy` of the quality profile | a constant |
| Whether a Stage result is good enough | `acceptance` and `verification` of the Stage | a hard-coded pass in a Skill |
| Where a render runs, how many pictures are asked at once, which model reviews, which caches are on | `environment.json` of the set | an environment variable that a person has to remember |
| How many times a failed Line is made again by itself, how long a Skill may run | `self-repair.json`, `timeouts.json` of the set | a number in the adapter |
| How a failed Line is made again, how a cache works, how a render is sent to the node, how cost and tokens are counted, the trace | Atom (layers 2 and 3) | the definitions |
| A new capability (a new kind of render, a new model of the node) | Atom (layer 3) and a Skill that uses it (layer 4) | only one of them |

## When Atom is released

A release of Atom is for: a new capability, a change in how something **runs** (a cache, parallel requests, retries, traces, costs), a bug. It is **never** for: the wording of a prompt, a list of words, a threshold, a limit, a setting, a profile value.
If a change is of the second kind and you are editing a `.py` file of Atom, stop: the text or number belongs to layer 4. If the place it belongs to does not exist yet, creating that place is the change that needs a release, once; after it, editing the text does not.

Before opening a release, answer:
1. Does the diff change how something runs, or only what a model is told or what a number is? (Only the second: it is not a release.)
2. Does it add a long string that a model reads? (`tests/test_atom_holds_no_prompts.py` fails.)
3. Does a Skill hold a number or a list that a person may tune? Move it to a profile, and keep nothing as a default that a Factory should own.

## How to tune a Factory without releasing

    atom definitions export newsletter-video ~/work/newsletter-video
    # edit SKILL.md files, the profiles in examples/, environment.json
    atom factory produce MY-ROUND --definitions ~/work/newsletter-video --recipe newsletter-video --input ...

The production records the digest of the set that it used: two rounds with two sets are comparable.

## Debt that is known and written down

Not everything is where it should be. These are the places where Atom still holds Factory policy; each one is a task, not a pattern to copy.

- Size and steps of a premium picture (`PREMIUM_*` in `atom_media/assets.py`): they belong in the quality profile.
- The CSS of the layouts (`atom_media/hyperframes.py`): sizes, the band that the captions use, the thresholds of the veil over a photograph. They belong in the composition profile as design tokens.
- The band of the captions (`atom_media/caption_burn.py`).
- The older command `atom skill scene-compose` asks the text model of the node for a storyboard with a prompt written in `atom_media/storyboard.py`; the Factory has the director for that. `KNOWN_DEBT` in `tests/test_atom_holds_no_prompts.py` lists it.
- The Core executor gives an agent a frame (read these Skills, answer with outputs and verdicts). It is the Stage contract and lives in the Core on purpose.

The proposals to give the specification itself a place for parameters, retry with feedback, advisory criteria and revision links are in the issue https://github.com/glyfo/ai-factory/issues/1.
