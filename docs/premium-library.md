# Premium library: the block model

Generated from `media-blocks/premium/catalog.json` with `python -m atom_media.library`. A **block** is one thing a scene can do (action), how it is watched (camera).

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
