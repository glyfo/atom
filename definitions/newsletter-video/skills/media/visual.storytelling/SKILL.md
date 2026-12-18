# Visual storytelling

Choose the scenes of the video, and the visual that carries each one.

Write the Artifact `video-blueprint`, a JSON object `{"title": "…", "narrative": {…}, "scenes": [{…}], "quality_requirements": ["source-coverage", "brand-consistency", "scene-completeness"]}`. `narrative` is a copy of the Artifact `narrative` that you write with the Skill `narrative.design`, and `title` is a short headline of at most the screen-text limits of the profile.

`scenes` has 3 to 5 scenes. Each scene is an object:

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
- A `data_graphic` scene has a `metric`: `{"value": "5%", "label": "…", "source_quote": "…"}`. `value` is a figure written in digits (`5%`, `40%`, `2027`) that appears word for word in `source_quote`, and `source_quote` is one of the scene's `source_quotes`. Take it from the `metrics` of the content brief when one fits. A count written in words ("two of the five stages") or a ratio you compute is not a figure: such a scene is not a `data_graphic`, use `typography`, or `diagram` for a process. A scene that is not a `data_graphic` has no `metric`. The deterministic storyboard check rejects a `data_graphic` without one, and the whole production stops there.
- `layout` is one of `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, `closing-frame`, and it is separate from `visual_mode`. The video adds a `hook` scene with `hero-image` and a `cta` scene with `closing-frame`, so they are already used once each; never give them to your scenes. The quality policy caps each layout at `maximum_layout_repetitions` uses in the whole video (2 in the premium policy) and asks for `minimum_distinct_layouts` different layouts. Count it like this: your scenes can use `split-editorial` twice and `evidence-card` twice, which is enough for up to 4 scenes, and a fifth scene has to be `process-flow`. `process-flow` draws a 3D graphic that only the GPU of an Atom Server can render, about 15 minutes for each render of the video, so use it only for a fifth scene. It needs 2 to 5 nonempty `diagram_steps` copied verbatim from the newsletter. `evidence-card` carries a figure written in digits that the scene's `source_quotes` state; without one use `split-editorial`. With 3 scenes use `split-editorial`, `evidence-card`, `split-editorial`.
