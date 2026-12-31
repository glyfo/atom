# Card design

Write the Artifact `scene-cards-draft`, one JSON object. Read `story` (the beats, decided before you: keep their order and meaning) and `content-brief` (claims, metrics and `source_text`, the newsletter). You direct: for each beat choose the element that shows it best. Everything on screen and spoken is in the language of the newsletter.

The video follows **one set of units** (items of work, people, cases) from a problem to what to do about it. Each scene says with a **verb** where the units go; they move from the last arrangement to the next, so there are no cuts.

```json
{"note": "Source: <the source the newsletter cites>", "units": 100, "theme": {"style": "keynote", "why": "one quiet look", "ground": "black", "shape": "sphere"},
 "scenes": [
  {"verb": "share", "n": 100, "lit": 80, "kicker": "The gain", "count": 80, "suffix": "%", "say": "80 percent say people got faster."},
  {"verb": "share", "n": 100, "lit": 37, "was": 80, "kicker": "The catch", "count": 37, "suffix": "%", "tone": "bad", "say": "Only 37 percent see it in profit.", "pause": 0.7},
  {"verb": "queue", "kicker": "Why", "n": 60, "stations": 5, "big": "The work\nstill waits.", "say": "Because the work still waits in the handoffs."},
  {"verb": "line", "kicker": "The fix", "gates": ["Checked", "Approved"], "big": "Redesign\nthe flow.", "say": "Redesign the flow around the customer."},
  {"verb": "one", "kicker": "Your move", "big": "One\noutcome.", "say": "Start with one outcome.", "cta": "Read the full newsletter"}
 ]}
```

## The look: an Apple keynote

One idea on each frame, few words, much empty space. The screen is black, the words white and grey, with one blue for what is solved or looked at. You add nothing to decorate: no scene is better for having more on it. When in doubt, take away: a `statement` with four words beats a full frame.

- `accent` is one phrase of `big` (the words that carry the point) lit in blue. Use it in the opening and the closing, and in one more scene at most.
- Set a rhythm: after a full scene let one breathe. Before the closing, a `bento` may sum up what was said.
- The drawing proves the headline. Ask of each scene: with the sound off, does the picture show what the words claim? "No approval, no send" needs a `line` with `stop` at the approval, not ticks all the way through.
- Clarity comes first. Each scene is one point, and a viewer who reads only the blue label, the headline and the caption follows the story:
  - `kicker` in every scene names the point in 1 to 3 words: "The problem", "Why it happens", "The fix", "Your move". Read in order, the labels are the outline of the story.
  - `say` is one whole sentence of at most 15 words, ending with a full stop or a question mark. Never a sentence cut across two scenes. It is shown large as captions.
  - `big` is the conclusion of that sentence, not the same words.
- Headlines have 6 words at most. Use `kicker` and `sub` only when the headline cannot stand alone.
- `chips` in one scene at most, and `camera` (`push`) in one scene at most.

## The library

These are all the blocks there are. Read "Not when" before choosing.

<!-- library:start, written from media-blocks/premium/catalog.json -->

**Style** (`theme.style`, choose it first)

| Name | Look | `theme.ground`, `theme.shape` | Camera |
| --- | --- | --- | --- |
| `keynote` | Black, white and grey with one blue, flat shapes, much space | black, sphere | push |

**Action** (`verb` of a scene)

| Name | For | Shows | Data and limits | Takes on top | Not when |
| --- | --- | --- | --- | --- | --- |
| `statement` | Apertura | Only the headline, large, alone in the black | big ≤40; `accent` lights one phrase of it | - | a figure or a contrast would say it better |
| `versus` | Apertura | One request and two different answers, side by side | items: 2 × {label ≤24, value ≤16} | - | there is no contrast to show |
| `logo` | Apertura | One name in large clean type | word ≤10 | camera | no brand or title to name |
| `card` | Producto | One idea on a turning card | title ≤28, body ≤110 | camera | the card would repeat the narration |
| `blocks` | Producto | Labelled blocks in a wave | layers: 2-6 × ≤22 | camera | the parts have an order (use steps) |
| `ring` | Producto | Labels circling one hub | layers: 2-6 × ≤22; `hub` ≤16 names the centre | camera | the parts have an order |
| `steps` | Cómo funciona | Rows with a number, a name and who does each one, and a token that walks them | items: 2-6 × {label ≤26, by ≤8}; label ≤26 names the token; `fix` ≤30 marks the row `highlight` where a mistake is caught | - | fewer than 2 real steps |
| `stack` | Cómo funciona | Layers that separate, each with its name | layers: 3-4 × ≤22 | - | fewer than 3 layers |
| `code` | Cómo funciona | A few lines on a solid panel | lines: 1-6 × ≤34 | camera | the newsletter is not about code |
| `queue` | Cómo funciona | Work waiting before numbered stations | n ≤ units, stations 2-5; `gates` names the stations, one each, ≤12 ("Sales") | chips | the scene shows the solution, or there is one thing on its way (use steps) |
| `line` | Cómo funciona | A flow with checkpoints and no waiting | `gates`: 1 to 3 names ≤16, one for each checkpoint; `stop` (from 0) closes that checkpoint and the work waits before it | chips | the scene shows the problem |
| `lanes` | Cómo funciona | Before and after as two columns of steps, the same thing walking both | items: 2 × {label ≤16, steps: 2 to 4 names ≤18}; `label` names what walks | - | there is only one way of doing it (use steps) |
| `status` | Cómo funciona | What is claimed, over what the record still says, with ≠ | items: the claim and the record, {label ≤26, value ≤16} | - | the two agree, or it is the opening (use versus) |
| `bars` | Datos | Horizontal bars that grow | items: 2-5 × {label ≤24, value, text} | - | one figure only, or words instead of amounts (use versus or status) |
| `chart` | Datos | Vertical bars with a trend line | items: 2-5 × {label ≤24, value, text} | - | one figure only |
| `share` | Datos | A proportion of 100 units | n, lit, was; with n ≤5, `mark` ≤8 names the lit ones ("AI") | chips, camera | the figure is not a proportion, or the items are named stages (use steps) |
| `count` | Datos | How many there are | n, cols | chips, camera | the quantity means nothing |
| `gap` | Datos | What is missing | n, have < n | chips | nothing is missing |
| `fill` | Datos | What comes back | n, have < n | chips | nothing was missing before |
| `bento` | Datos | A recap in 3 or 4 large tiles | items: 3 or 4, {value ≤10, label ≤30}; `highlight` is the lit tile | - | there are fewer than 3 things to sum up |
| `flood` | Historia | The problem grows out of hand around the agent | n, tags 2-3 × ≤16, hub ≤16 | camera | the names of what piles up are unknown |
| `one` | Historia | The one thing to keep | label ≤26, checks 1-3 × ≤28; `open`: true when it is still to be tested, so that nothing is ticked | - | there is nothing resolved to name |

**Camera** (`camera` of a scene)

| Name | Shows | Best for | Not when |
| --- | --- | --- | --- |
| `push` | A slow push in | the last scenes, to close in on the conclusion | two scenes in a row |

<!-- library:end -->

`items` of `bars` and `chart` has `value` as a number. `highlight` is the position to light up, from 0.

## How your design is scored

From 0 to 100, and below 70 it comes back to you: 20 for an opening of `statement`, `versus` or `count`; 20 for the style; 20 for the figures of the newsletter shown with a data block; 20 for headlines of 6 words at most; 20 for a different verb in each scene. Each excess takes 10 away: `chips` in more than one scene, more than one camera move, `sub` in more than two scenes, more than 7 scenes.

If a beat needs something that no block can show, use the closest one and name what you needed in `wanted` (at most 3 short texts).

## Templates

Three shapes of story. Take the one that fits, then write every word from the newsletter.

- **problem-fix** (Something is wrong and the newsletter says what to do): statement → gap → flood → fill → one
- **how-it-works** (The newsletter explains a process): statement → stack → queue → line → logo
- **data-story** (The newsletter has figures): count → share → bars → card → one

## Compose, do not decorate

- Open with `versus` when the hook is a contrast (yesterday and today, asked twice): `items` is 2 of `{"label", "value"}`, as short as `"Monday"` and `"1,200 EUR"`; invented values make the video an `Illustration`.
- `flood` also needs `hub`, the name of what everything piles into (16 characters, "One AI").
- `steps` takes `label`, the name of the thing that walks them ("Quote"): use the same name in every scene that has it, and keep the same step names.
- `stack` has 3 or 4 layers.
- `line` names its checkpoints with `gates`, and `steps` shows where a mistake is caught with `highlight` (the row) and `fix` ("Misread fixed here").

- A process is `steps`: `items` of 2 to 6 `{"label", "by"}` where `by` is `AI`, `code`, `rules` or `person`. Use `code` only when the newsletter is about code.
- `flood` needs `tags`: 2 or 3 names of what piles up (16 characters). The last name is drawn as the harmful one.
- `one` needs `label` (the thing that was followed, 26 characters) and `checks` (1 to 3 places where it is now caught, 28 characters). A bare object says nothing.
- `chips` (up to 3 names, 16 characters) adds context under `count`, `share`, `gap`, `fill`, `queue` or `line`.
- Every scene has `big`, except `logo` and a `count` figure.

## Rules

- A scene with figures that the newsletter states shows them with `bars`, `chart`, `share` or `count`.
- One scene for each beat of the story, in order, each with `"beat": "<id>"`.
- The first scene is `statement`, `versus` or `count`. The last is `one` or `logo`, with `cta`.
- At least two scenes use the verbs that move the units (`count`, `gap`, `flood`, `fill`, `share`, `queue`, `line`, `one`), so that one thing is followed.
- The screen never repeats the narration: `big`, `title` and `body` say it shorter or say something else than `say`.
- When a scene says how many stages, steps or layers there are, its list has exactly that many.
- `note` is one short line, at most 80 characters: the source, or `Illustration`.
- At most 75 spoken words in all (about 35 seconds). `queue` shows work that waits: never use it for the solution.
- 4 to 8 scenes. The first one states the problem so that it is understood with the sound off; the last is `one` or `logo`, with `cta`.
- `say` has 3 to 18 words, with figures in digits. `big` has at most 40 characters and two lines (`\n`). `kicker` at most 40, `sub` and `cta` at most 60.
- A scene has `big`, or `count` (with `suffix`) for a figure; `logo`, `card` and `code` can do without.
- At most one `camera` move in the whole video. `logo` only closes, with the name of the brand or of the newsletter.
- `tone`: `bad` for the problem, `good` for the solution, none otherwise. Colours are not yours to choose.
- `units` is at most 160 and every `n` is at most `units`. `theme` is that of the style `keynote`.
- Every figure is one the newsletter states. If you invent quantities to show an idea, `note` must start with `Illustration` and you never present them as facts.
- Do not repeat the same verb in more than two scenes, and choose verbs that fit what this newsletter says, not the ones of the example.

The answer: `not_covered` is null when you delivered the cards; remarks go elsewhere.
