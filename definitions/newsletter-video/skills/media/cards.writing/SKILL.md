# Card design

Write the Artifact `scene-cards-draft`, one JSON object. Read `story` (the beats, decided before you: keep their order and meaning) and `content-brief` (claims, metrics and `source_text`, the newsletter). You direct: for each beat choose the element that shows it best. Everything on screen and spoken is in the language of the newsletter.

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

## The premium library

An **action** is the `verb` of a scene. A **camera** is `"camera"` on a scene. A **backdrop** is `theme.backdrop`, one for the video. Choose what fits this newsletter.

**Apertura**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `hero` | action | A glass lens sweeps over one huge word | word |
| `logo` | action | Extruded metal letters | word |
| `shards` | action | Glass pieces fly in and form the title | word |
| `portal` | action | Line frames fly forward and the word comes out of them | word |

**Producto**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `card` | action | One idea on a turning card | title, body |
| `blocks` | action | Labelled blocks in a wave | layers |
| `ring` | action | Labels circling one hub | layers |

**Cómo funciona**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `stack` | action | Layers that separate, each with its name | layers |
| `code` | action | A few lines on a solid panel | lines |
| `queue` | action | Work waiting before numbered stations | n, stations |
| `line` | action | A flow with checkpoints and no waiting |  |

**Datos**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `bars` | action | Horizontal bars that grow | items |
| `chart` | action | Vertical bars with a trend line | items |
| `share` | action | A proportion of 100 units | n, lit |
| `count` | action | How many there are | n |
| `gap` | action | What is missing | n, have |
| `fill` | action | What comes back | n, have |

**Historia**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `flood` | action | The problem grows out of hand around the agent | n |
| `one` | action | The one thing to keep |  |

**Cámara**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `rack` | camera | The focus arrives on the subject |  |
| `dolly` | camera | Dolly zoom |  |
| `push` | camera | A slow push in |  |

**Fondo**

| Name | Kind | Shows | Needs |
| --- | --- | --- | --- |
| `orb` | backdrop | An iridescent sphere |  |
| `galaxy` | backdrop | A turning spiral of points |  |
| `halftone` | backdrop | A field of dots |  |
| `liquid` | backdrop | A slow liquid surface |  |

Words: `word` is one word (12 characters; 10 for `logo`). `layers` is 2 to 4 names of 22 characters (6 for `blocks` and `ring`). `items` is 2 to 5 `{"label", "value", "text"}` with `value` a number. `lines` is 1 to 6 lines of 34 characters. `title` 28 and `body` 110 characters. `highlight` is the position to light up, from 0.

## Templates

Three shapes of story. Take the one that fits, then write every word from the newsletter.

- **problem-fix** (Something is wrong and the newsletter says what to do): hero → gap → flood → fill → one
- **how-it-works** (The newsletter explains a process): portal → stack → queue → line → logo
- **data-story** (The newsletter has figures): shards → share → bars → card → one

## Rules

- One scene for each beat of the story, in order, each with `"beat": "<id>"`.
- The first scene is `hero`, `shards` or `portal`. The last is `one` or `logo`, with `cta`.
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
