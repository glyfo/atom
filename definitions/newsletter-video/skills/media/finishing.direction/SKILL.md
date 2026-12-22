# Finishing direction

Write the Artifact `finishing-plan`: how the video is finished. Read only `approved-storyboard` (the scenes and their headlines) and, in `resolved-media-profile`, `composition_rules.layout.finishing` (the variants and the limits).

```json
{"variant": "signature", "transition": null, "figure": null, "scenes": [{"id": "scene-2", "headline": "Demos rarely become work"}], "why": "one sentence"}
```

- `variant` is one of the names in `finishing.variants`. Use `finishing.default` unless a rejection gives a reason to change.
- `transition` (`blur`, `push`, `wipe`) and `figure` (`grid`, `ring`) change one thing of that variant. Leave them null unless a rejection gives a reason.
- `scenes` lists ONLY the scenes whose headline you shorten; it is usually empty. Ids are `hook`, `scene-1`, `scene-2`, … and `cta` (the headlines of `hook` and `cta` are `hook` and `closing_cta` of the storyboard).
- A new headline uses only words of the old one, in the same order, and keeps its meaning: you shorten, you never rewrite, and you never add a fact. It is at most `finishing.limits.headline_characters` characters. Shorten a headline only when it is longer than that, or when a rejection names it.

## When the video was rejected

The reason names each problem with its scene. Change only what answers it: text that covers other text or leaves its zone → shorten the headline of that scene; a problem of a transition or an empty frame → change `transition`; a problem inside a figure → change `figure`. Keep everything else of your previous plan. If nothing in your reach can answer a point, leave the plan as it was and say so in `why`. Writing that plan IS the work done: deliver it and end with success. What a rule or a person says was fixed outside the plan (the design, the profile) is not yours to check, and the measures of the next Stage say if it holds: never fail the Stage because you cannot fix something yourself.

The answer: whenever you deliver the plan, `not_covered` is null. Drawing the video is the work of the next Stage, not yours, so a request to draw it again (a correction of the design) is fully answered by delivering the plan: never write in `not_covered` that you did not draw, render or check anything. What you want to remark goes in `why`.
