# Visual storytelling

Choose the scenes of the video, and the visual that carries each one.

Write the Artifact `video-blueprint`, a JSON object `{"title": "…", "narrative": {…}, "scenes": [{…}], "quality_requirements": ["source-coverage", "brand-consistency", "scene-completeness"]}`. `narrative` is a copy of the Artifact `narrative` that you write with the Skill `narrative.design`, and `title` is a short headline of at most the screen-text limits of the profile.

## The arc of the video

The video adds a hook and a closing; your scenes are the middle, in this order: (1) the problem in the words of the reader, (2) the evidence, with its figure as a `data_graphic` when the newsletter gives one in digits, (3) what the newsletter proposes, and (4) what it means for the reader. When the newsletter names the stages of a process (a list or a table of two to five steps), one of your scenes **must** be the `process-flow` scene with those steps copied verbatim: it is the scene that the GPU of the node draws in 3D and the one that shows how the thing works. Two videos made from the same newsletter must have the same arc: choose by these rules and not by taste.

Example of the form (about another subject; never reuse its words):

```json
{"id": "scene-2", "narration": "Every loaf left over was flour bought three days earlier, and that adds up to a fifth of the weekly order.", "on_screen_text": "A fifth of the flour is wasted",
 "visual_mode": "data_graphic", "metric": {"value": "20%", "label": "of the weekly flour order is wasted", "source_quote": "A fifth, 20%, of the weekly flour order ends up in the bin."},
 "visual_direction": "one large figure", "image_prompt": "", "diagram_steps": [], "source_quotes": ["A fifth, 20%, of the weekly flour order ends up in the bin."], "layout": "evidence-card", "asset_required": false}
{"id": "scene-4", "narration": "The bakery now counts at closing, orders at night and bakes the next morning from what is left.", "on_screen_text": "Count, order, bake",
 "visual_mode": "diagram", "visual_direction": "three stations", "image_prompt": "", "diagram_steps": ["Count at closing", "Order at night", "Bake from what is left"],
 "source_quotes": ["The bakery counts at closing, orders at night and bakes the next morning from what is left."], "layout": "process-flow", "asset_required": false}
```

`scenes` has 4 to 6 scenes. Each scene's `narration` is 10 to 15 words, about five to six seconds of speech: a scene that lasts longer than the quality policy allows (7 seconds in the premium policy) is refused, and a picture that stays nine seconds on the screen stops being looked at. When an idea needs more words, make it two scenes. Each scene is an object:

```json
{"id": "scene-1", "narration": "…", "on_screen_text": "…", "visual_mode": "typography",
 "visual_direction": "…", "image_prompt": "", "diagram_steps": [], "source_quotes": ["exact sentence of the newsletter"],
 "layout": "split-editorial", "asset_required": false}
```

- Ids are `scene-1`, `scene-2`, … in order. The video adds its own `hook` and `cta` scenes, so do not write them.
- The `narration` of the scenes, read in order, is the `beats` of the narrative.
- `source_quotes` has one or more sentences copied word for word from `source_text`: the evidence of the scene. Every scene has them. Never write or paraphrase evidence, and never state in the scene what its quotes do not support.
- `on_screen_text` is a short headline, not narration: at most `screen_text.max_characters` characters and `screen_text.max_words` words of the profile. It never contains a design direction or an image description.
- `visual_mode` is one of `generated_image`, `supplied_image`, `data_graphic`, `diagram`, `typography`. Use `generated_image` (with `asset_required` true and a text-free `image_prompt` of one subject, framing, light and negative space) only as many times as `quality_policy.minimum_approved_image_scenes` requires, and never more than the quality policy allows typography scenes in total. Use `data_graphic` for a figure written in digits that appears word for word in a source excerpt (see `metric` below), `diagram` (with 2 to 5 `diagram_steps` copied verbatim from the newsletter) for a process, and `typography` for a quote or a concise idea. A scene that is not `generated_image` has an empty `image_prompt`.
- A `data_graphic` scene has a `metric`: `{"value": "5%", "label": "…", "source_quote": "…"}`. `value` is a measured figure written in digits (`5%`, `40%`, `15%`) that appears word for word in `source_quote`; a year or a date is not a measurement, so a scene whose only number is a year is not a `data_graphic`, and `source_quote` is one of the scene's `source_quotes`. Take it from the `metrics` of the content brief when one fits. A count written in words ("two of the five stages") or a ratio you compute is not a figure: such a scene is not a `data_graphic`, use `typography`, or `diagram` for a process. A scene that is not a `data_graphic` has no `metric`. The deterministic storyboard check rejects a `data_graphic` without one, and the whole production stops there.
- `layout` is one of `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, `closing-frame`, and it is separate from `visual_mode`. The video adds a `hook` scene with `hero-image` and a `cta` scene with `closing-frame`, so they are already used once each; never give them to your scenes. The quality policy caps each layout at `maximum_layout_repetitions` uses in the whole video (2 in the premium policy) and asks for `minimum_distinct_layouts` different layouts. Count it like this: your scenes can use `split-editorial` twice and `evidence-card` twice, which is enough for 4 scenes; a `process-flow` scene is one more. The premium policy allows at most two scenes drawn only in typography, so most scenes carry a generated image. `process-flow` is the scene that explains a process: the GPU of the node draws a 3D line of stations along which artifacts travel (one station for each step), next to the steps. Use it once when the newsletter names the stages of a process (two to five), and not otherwise. It needs 2 to 5 nonempty `diagram_steps` copied verbatim from the newsletter. `evidence-card` carries a figure written in digits that the scene's `source_quotes` state; without one use `split-editorial`. With 4 scenes use `split-editorial`, `evidence-card`, `split-editorial`, `evidence-card`.

Also write `bookend_assets`, the pictures of the two scenes that the video adds, `hook` and `cta`: `"bookend_assets": {"hook": {"visual_direction": "…", "image_prompt": "…"}, "cta": {"visual_direction": "…", "image_prompt": "…"}}`. Each `image_prompt` describes ONE photograph that fills the whole frame, whose subject is clearly visible, in focus and well lit (negative space for the text is wanted, a frame that is mostly black or a subject that is lost in it is not), with one subject, framing, light and negative space, as the prompts of the scenes do. Each stands alone: it never mentions another picture, never says "different from" or "like the scene", and its subject is none of the subjects of your scenes. The hook opens the idea with a wide view; the cta closes it with another place or object of the same world. A prompt that talks about another picture makes the image model draw both, one over the other.
