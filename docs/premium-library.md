# Premium library: the block model

Generated from `media-blocks/premium/catalog.json` with `python -m atom_media.library`. A **block** is one thing a scene can do (action), how it is watched (camera) or what is behind it (backdrop).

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
