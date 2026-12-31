# Card design

Write the Artifact `scene-cards-draft`, one JSON object. Read `story` (the beats, decided before you: keep their order and meaning) and `content-brief` (claims, metrics and `source_text`, the newsletter). You direct: for each beat choose the element that shows it best. Everything on screen and spoken is in the language of the newsletter.

The video follows **one set of units** (items of work, people, cases) from a problem to what to do about it. Each scene says with a **verb** where the units go; they move from the last arrangement to the next, so there are no cuts.

```json
{"note": "Source: <the source the newsletter cites>", "units": 100, "theme": {"style": "signal", "why": "AI work piling up faster than it is closed", "ground": "navy", "shape": "sphere", "backdrop": "galaxy"},
 "scenes": [
  {"verb": "share", "n": 100, "lit": 80, "kicker": "Got faster", "count": 80, "suffix": "%", "say": "80 percent say people got faster."},
  {"verb": "share", "n": 100, "lit": 37, "was": 80, "kicker": "Reached profit", "count": 37, "suffix": "%", "tone": "bad", "say": "Only 37 percent see it in profit.", "pause": 0.7},
  {"verb": "queue", "n": 60, "stations": 5, "big": "The work\nstill waits.", "say": "Because the work still waits in the handoffs."},
  {"verb": "line", "gates": ["Checked", "Approved"], "big": "Redesign\nthe flow.", "say": "Redesign the flow around the customer."},
  {"verb": "one", "big": "One\noutcome.", "say": "Start with one outcome.", "cta": "Read the full newsletter"}
 ]}
```

## The premium library

These are all the blocks there are. Compose a video from them: an action in every scene, one backdrop behind the whole video, a camera where it helps, and `chips` on the actions that take them. Read "Not when" before choosing.

<!-- library:start, written from media-blocks/premium/catalog.json -->

**Style** (`theme.style`, choose it first)

| Name | Look | `theme.ground`, `theme.backdrop` | Cameras that suit it | Best for | Not when |
| --- | --- | --- | --- | --- | --- |
| `signal` | Navy, galaxy behind, focus and depth moves | navy, galaxy | rack, dolly | AI, scale, a warning about where things are going | a sober financial or legal story |
| `editorial` | Black, a field of dots, slow push | black, halftone | push | figures, studies, analysis | a product or a person is the subject |
| `flow` | Navy, a slow liquid surface, push | navy, liquid | push, rack | a process, a change, operations that improve | figures must be compared |
| `keynote` | Black, one iridescent sphere, focus moves | black, orb | rack, push | one product, people, one big idea | the opening is a word on glass (hero) |

**Action** (`verb` of a scene)

| Name | For | Shows | Data and limits | Takes on top | Not when |
| --- | --- | --- | --- | --- | --- |
| `versus` | Apertura | One request and two different answers, side by side | items: 2 × {label ≤24, value ≤16} | - | there is no contrast to show |
| `hero` | Apertura | A glass lens sweeps over one huge word | word ≤12 | camera | the hook is a contrast (use versus) |
| `logo` | Apertura | Extruded metal letters | word ≤10 | camera | no brand or title to name |
| `shards` | Apertura | Glass pieces fly in and form the title | word ≤12 | camera | the hook is a contrast (use versus) |
| `portal` | Apertura | Line frames fly forward and the word comes out of them | word ≤12 | camera | the hook is a contrast (use versus) |
| `card` | Producto | One idea on a turning card | title ≤28, body ≤110 | camera | the card would repeat the narration |
| `blocks` | Producto | Labelled blocks in a wave | layers: 2-6 × ≤22 | camera | the parts have an order (use steps) |
| `ring` | Producto | Labels circling one hub | layers: 2-6 × ≤22; `hub` ≤16 names the centre | camera | the parts have an order |
| `steps` | Cómo funciona | Rows with a number, a name and who does each one, and a token that walks them | items: 2-6 × {label ≤26, by ≤8}; label ≤26 names the token; `fix` ≤30 marks the row `highlight` where a mistake is caught | - | fewer than 2 real steps |
| `stack` | Cómo funciona | Layers that separate, each with its name | layers: 3-4 × ≤22 | - | fewer than 3 layers |
| `code` | Cómo funciona | A few lines on a solid panel | lines: 1-6 × ≤34 | camera | the newsletter is not about code |
| `queue` | Cómo funciona | Work waiting before numbered stations | n ≤ units, stations 2-5; `gates` names the stations, one each, ≤12 ("Sales") | chips | the scene shows the solution |
| `line` | Cómo funciona | A flow with checkpoints and no waiting | `gates`: 1 to 3 names ≤16, one for each checkpoint | chips | the scene shows the problem |
| `lanes` | Cómo funciona | Before and after as two columns of steps, the same thing walking both | items: 2 × {label ≤16, steps: 2 to 4 names ≤18}; `label` names what walks | - | there is only one way of doing it (use steps) |
| `status` | Cómo funciona | What is claimed, over what the record still says, with ≠ | items: the claim and the record, {label ≤26, value ≤16} | - | the two agree, or it is the opening (use versus) |
| `bars` | Datos | Horizontal bars that grow | items: 2-5 × {label ≤24, value, text} | - | one figure only |
| `chart` | Datos | Vertical bars with a trend line | items: 2-5 × {label ≤24, value, text} | - | one figure only |
| `share` | Datos | A proportion of 100 units | n, lit, was; with n ≤5, `mark` ≤8 names the lit ones ("AI") | chips, camera | the figure is not a proportion, or the items are named stages (use steps) |
| `count` | Datos | How many there are | n, cols | chips, camera | the quantity means nothing |
| `gap` | Datos | What is missing | n, have < n | chips | nothing is missing |
| `fill` | Datos | What comes back | n, have < n | chips | nothing was missing before |
| `flood` | Historia | The problem grows out of hand around the agent | n, tags 2-3 × ≤16, hub ≤16 | camera | the names of what piles up are unknown |
| `one` | Historia | The one thing to keep | label ≤26, checks 1-3 × ≤28; `open`: true when it is still to be tested, so that nothing is ticked | - | there is nothing resolved to name |

**Camera** (`camera` of a scene)

| Name | Shows | Best for | Not when |
| --- | --- | --- | --- |
| `rack` | The focus arrives on the subject | the scene where the answer appears | the words must be read at once |
| `dolly` | Dolly zoom | the one figure or word that matters most | a scene with several labels |
| `push` | A slow push in | the last scenes, to close in on the conclusion | two scenes in a row |

**Backdrop** (`theme.backdrop`, one for the video)

| Name | Shows | Best for | Not when |
| --- | --- | --- | --- |
| `orb` | An iridescent sphere | people, service, one product | the opening is a word on glass (hero) |
| `galaxy` | A turning spiral of points | scale, AI, many things at once | a sober financial or legal story |
| `halftone` | A field of dots | data stories and editorial pieces | the story is about motion or change (use liquid) |
| `liquid` | A slow liquid surface | change, flow, a process that improves | figures that must be compared |

<!-- library:end -->

`items` of `bars` and `chart` has `value` as a number. `highlight` is the position to light up, from 0.

## How your design is scored

The video is scored from 0 to 100 on the use it makes of the library, and below 70 it comes back to you. Aim for 90 or more. A block earns points only when it has a reason in this newsletter.

| Points | For |
| --- | --- |
| 20 | Variety: a different verb in each scene |
| 15 | An opening action in the first scene |
| 15 | A style, with its backdrop |
| 15 | Figures of the newsletter shown with `bars`, `chart`, `share` or `count` |
| 15 | Actions from 4 of the groups |
| 10 | 1 to 3 camera moves, of the style |
| 10 | `chips` in a scene that takes them |

Each excess takes 10 away: more than 2 scenes with `chips`, more than 3 camera moves, one verb in more than 2 scenes.

First decide the style, then the block of each beat, then look at what the video still lacks. If a beat needs something that no block can show, use the closest one and name what you needed in `wanted` (at most 3 short texts, for example "a map with two routes"). That is how the library grows.

## Templates

Three shapes of story. Take the one that fits, then write every word from the newsletter.

- **problem-fix** (Something is wrong and the newsletter says what to do): hero → gap → flood → fill → one, style `signal`
- **how-it-works** (The newsletter explains a process): portal → stack → queue → line → logo, style `flow`
- **data-story** (The newsletter has figures): shards → share → bars → card → one, style `editorial`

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
- Every scene has `big`, except `hero`, `shards`, `portal`, `logo` and a `count` figure.

## Rules

- `theme.backdrop` is always one of the backdrops: the one whose "Best for" fits this newsletter. A scene with figures that the newsletter states shows them with `bars`, `chart`, `share` or `count`.
- One scene for each beat of the story, in order, each with `"beat": "<id>"`.
- The first scene is `versus`, `hero`, `shards` or `portal`. The last is `one` or `logo`, with `cta`.
- At least two scenes use the verbs that move the units (`count`, `gap`, `flood`, `fill`, `share`, `queue`, `line`, `one`), so that one thing is followed.
- The screen never repeats the narration: `big`, `title` and `body` say it shorter or say something else than `say`.
- When a scene says how many stages, steps or layers there are, its list has exactly that many.
- `camera` has no effect on `queue`, `line`, `stack`, `bars`, `chart`, `gap` and `fill`: their labels stay on the screen.
- `note` is one short line, at most 80 characters: the source, or `Illustration`.
- At most 75 spoken words in all (about 35 seconds). `queue` shows work that waits: never use it for the solution.
- 4 to 8 scenes. The first one states the problem so that it is understood with the sound off; the last is `one` or `logo`, with `cta`.
- `say` has 3 to 18 words, with figures in digits. `big` has at most 40 characters and two lines (`\n`). `kicker` at most 40, `sub` and `cta` at most 60.
- A scene has `big`, or `count` (with `suffix`) for a figure; `hero`, `shards`, `portal`, `logo`, `card` and `code` can do without.
- At most one opening action (`hero`, `shards`, `portal`), in the first scene. At most one `camera` move in two scenes in a row. `logo` only closes, with the name of the brand or of the newsletter.
- `tone`: `bad` for the problem, `good` for the solution, none otherwise. Colours are not yours to choose.
- `units` is at most 160 and every `n` is at most `units`. `theme.ground` is `black` or `navy`; `theme.shape` is `box` (things) or `sphere` (people, cases).
- Every figure is one the newsletter states. If you invent quantities to show an idea, `note` must start with `Illustration` and you never present them as facts.
- Do not repeat the same verb in more than two scenes, and choose verbs that fit what this newsletter says, not the ones of the example.

The answer: `not_covered` is null when you delivered the cards; remarks go elsewhere.
