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
- `visual_mode` is one of `generated_image`, `supplied_image`, `data_graphic`, `diagram`, `typography`. Use `generated_image` (with `asset_required` true and a text-free `image_prompt` of one subject, framing, light and negative space) only as many times as `quality_policy.minimum_approved_image_scenes` requires, and never more than the quality policy allows typography scenes in total. Use `data_graphic` for a figure copied exactly from a source excerpt, `diagram` (with 2 to 5 `diagram_steps` copied verbatim from the newsletter) for a process, and `typography` for a quote or a concise idea. A scene that is not `generated_image` has an empty `image_prompt`.
- `layout` is one of `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, `closing-frame`, and it is separate from `visual_mode`. Avoid `process-flow` unless the quality policy cannot be met without it: it draws a 3D graphic that only the GPU of an Atom Server can render, about 15 minutes for each render of the video, and the other layouts render here in about a minute. A scene with the layout `process-flow` must have 2 to 5 nonempty `diagram_steps` copied verbatim from the newsletter; a scene with the layout `evidence-card` carries a figure that its `source_quotes` state. Without that material, choose `split-editorial` instead. Count the layouts of the whole video, because the video adds a `hook` scene with the layout `quality_policy.required_hook_layout` and a `cta` scene with `quality_policy.required_closing_layout` to yours: no layout may appear more than `maximum_layout_repetitions` times among all the scenes together, and all of them together must show at least `minimum_distinct_layouts` different layouts. When your scenes are few, give each one a different layout (`split-editorial`, `evidence-card`, `process-flow`) and do not use `hero-image` or `closing-frame` for them, since those are the hook and the closing.
