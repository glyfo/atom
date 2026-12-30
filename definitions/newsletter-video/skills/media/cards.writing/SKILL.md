# Card design

Write the Artifact `scene-cards-draft`, one JSON object. Read `content-brief` (claims, metrics and `source_text`, the newsletter). Everything on screen and spoken is in the language of the newsletter.

The video follows **one set of units** (items of work, people, cases) from a problem to what to do about it. Each scene says with a **verb** where the units go; they move from the last arrangement to the next, so there are no cuts.

```json
{"note": "Source: <the source the newsletter cites>", "units": 100, "theme": {"ground": "navy", "shape": "sphere"},
 "scenes": [
  {"verb": "share", "n": 100, "lit": 80, "kicker": "Got faster", "count": 80, "suffix": "%", "say": "80 percent say people got faster."},
  {"verb": "share", "n": 100, "lit": 37, "was": 80, "kicker": "Reached profit", "count": 37, "suffix": "%", "tone": "bad", "say": "Only 37 percent see it in profit.", "pause": 0.7},
  {"verb": "queue", "n": 60, "stations": 5, "big": "The work\nstill waits.", "say": "Because the work still waits in the handoffs."},
  {"verb": "line", "big": "Redesign\nthe flow.", "say": "Redesign the flow around the customer."},
  {"verb": "one", "big": "One\noutcome.", "say": "Start with one outcome.", "cta": "Read the full newsletter"}
 ]}
```

## Verbs

| Verb | Shows | Needs |
| --- | --- | --- |
| `count` | how many there are | `n` |
| `gap` | some are missing (empty outlines) | `n`, `have` |
| `flood` | the problem grows out of hand | `n` |
| `fill` | the missing ones come back | `n`, `have` |
| `share` | a proportion of 100; `was` keeps the earlier one visible as the gap | `n`, `lit` |
| `queue` | work waiting before each of 2 to 5 stations | `n`, `stations` |
| `line` | a flow with no waiting | |
| `one` | the one thing to keep | |

## Rules

- At most 75 spoken words in all (about 35 seconds). `queue` shows work that waits: never use it for the solution.
- 4 to 8 scenes. The first one states the problem so that it is understood with the sound off; the last is `one`, with `cta`.
- `say` has 3 to 18 words, with figures in digits. `big` has at most 40 characters and two lines (`\n`). `kicker` at most 40, `sub` and `cta` at most 60.
- A scene has `big`, or `count` (with `suffix`) for a figure.
- `tone`: `bad` for the problem, `good` for the solution, none otherwise. Colours are not yours to choose.
- `units` is at most 160 and every `n` is at most `units`. `theme.ground` is `black` or `navy`; `theme.shape` is `box` (things) or `sphere` (people, cases).
- Every figure is one the newsletter states. If you invent quantities to show an idea, `note` must start with `Illustration` and you never present them as facts.
- Do not repeat the same verb in more than two scenes, and choose verbs that fit what this newsletter says, not the ones of the example.

The answer: `not_covered` is null when you delivered the cards; remarks go elsewhere.
