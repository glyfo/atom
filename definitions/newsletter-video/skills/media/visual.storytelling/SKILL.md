# Visual storytelling

Choose the scenes of the video, and the visual that carries each one.

Write the Artifact `video-blueprint-draft`, a JSON object `{"title": "…", "narrative": {…}, "scenes": [{…}], "quality_requirements": ["source-coverage", "brand-consistency", "scene-completeness"]}`. `narrative` is a copy of the Artifact `narrative` that you write with the Skill `narrative.design`, and `title` is a short headline of at most the screen-text limits of the profile.

## The arc of the video

The video adds a hook and a closing; your scenes are the middle, in this order: (1) the problem in the words of the reader, (2) the evidence, with its figure as a `data_graphic` when the newsletter gives one in digits, (3) what the newsletter proposes, and (4) what it means for the reader. When the newsletter names the stages of a process (a list or a table of two to five steps), one of your scenes **must** be the `process-flow` scene with those steps copied verbatim: it is the scene that the GPU of the node draws in 3D and the one that shows how the thing works. Two videos made from the same newsletter must have the same arc: choose by these rules and not by taste.

These rules are checked by a program right after you write, before any person sees the treatment, and a draft that breaks one is sent back to you with the list of what to change. It checks that: (a) there are 4 to 6 scenes of 10 to 15 words each; (b) when the `content-brief` has `processes` (the processes that the newsletter names, each with its `steps` copied from it), at least one scene is `visual_mode` `diagram` with `layout` `process-flow`, and its `diagram_steps` are 2 to 5 steps of one of those processes, word for word; (c) when the `content-brief` has `metrics`, at least one scene is a `data_graphic` whose `metric.value` is one of them; (d) every scene has `source_quotes` copied word for word from `source_text`, the scenes pass the storyboard check, and `bookend_assets` has a standalone `image_prompt` for `hook` and for `cta`. Read `processes` and `metrics` of the brief before you choose the scenes, and make those scenes first.

Example of the form (about another subject; never reuse its words):

```json
{"id": "scene-2", "narration": "Every loaf left over was flour bought three days earlier, and that adds up to a fifth of the weekly order.", "on_screen_text": "A fifth of the flour is wasted",
 "visual_mode": "data_graphic", "metric": {"value": "20%", "label": "of the weekly flour order is wasted", "source_quote": "A fifth, 20%, of the weekly flour order ends up in the bin."},
 "visual_direction": "one large figure", "image_prompt": "", "diagram_steps": [], "source_quotes": ["A fifth, 20%, of the weekly flour order ends up in the bin."], "layout": "evidence-card", "asset_required": false}
{"id": "scene-4", "narration": "The bakery now counts at closing, orders at night and bakes the next morning from what is left.", "on_screen_text": "Count, order, bake",
 "visual_mode": "diagram", "visual_direction": "three stations", "image_prompt": "", "diagram_steps": ["Count at closing", "Order at night", "Bake from what is left"],
 "source_quotes": ["The bakery counts at closing, orders at night and bakes the next morning from what is left."], "layout": "process-flow", "asset_required": false}
```

**Voice budget (count it while you write, before the program does).** Measured on the voice of five productions, a word takes 0.32 to 0.58 s (0.41 s on average; a sentence of 13 words with a lead-in phrase and long words took 6.8 s and was refused), so count 0.5 s a word to be safe, and a figure costs far more: every number ("2027", "40%") takes about 1.6 s and a percent adds 0.5 s. A scene may last 6.5 s at most, and you aim at 5.5 s so that the voice never reaches it. So: a scene without figures has at most 12 words (no lead-in phrase such as "In daily operation," or "In the age of AI,", and few long words); a scene with one figure has at most 9 words (the voice needs 7 s for 11 words with a figure and a percent); a scene with two figures has at most 6 words, so say a figure once in the whole video and put the second number in the headline or the card, not in the narration. Add it up for each scene (words × 0.36 + figures × 1.6 + 0.5 per percent) and shorten before you answer.

`scenes` has 4 to 6 scenes. Each scene's `narration` is 10 to 12 words, about five seconds of speech: a scene that lasts longer than the quality policy allows (7 seconds in the premium policy) is refused, and a picture that stays nine seconds on the screen stops being looked at. When an idea needs more words, make it two scenes. Each scene is an object:

```json
{"id": "scene-1", "narration": "…", "on_screen_text": "…", "visual_mode": "typography",
 "visual_direction": "…", "image_prompt": "", "diagram_steps": [], "source_quotes": ["exact sentence of the newsletter"],
 "layout": "split-editorial", "asset_required": false}
```

- Ids are `scene-1`, `scene-2`, … in order. The video adds its own `hook` and `cta` scenes, so do not write them.
- The `narration` of the scenes, read in order, is the `beats` of the narrative.
- `source_quotes` has one or more sentences copied word for word from `source_text`: the evidence of the scene. Every scene has them. Never write or paraphrase evidence, and never state in the scene what its quotes do not support.
- **Space of a frame.** The text, the card and the steps of a scene live in the upper two thirds; the lower band belongs to the captions. A scene carries one message: a headline of at most two short lines, plus at most one of a figure, a list of steps or a button. A figure card says its figure once, so its headline says what the figure means and never repeats the figure or the sentence of the card. What does not fit is made smaller, and small text is not read on a phone: cut words instead.
- `on_screen_text` is a short headline, not narration: at most `screen_text.max_characters` characters and `screen_text.max_words` words of the profile. It never contains a design direction or an image description.
- `visual_mode` is one of `generated_image`, `supplied_image`, `data_graphic`, `diagram`, `typography`. Use `generated_image` (with `asset_required` true and a text-free `image_prompt` of one subject, framing, light and negative space) only as many times as `quality_policy.minimum_approved_image_scenes` requires, and never more than the quality policy allows typography scenes in total. Use `data_graphic` for a figure written in digits that appears word for word in a source excerpt (see `metric` below), `diagram` (with 2 to 5 `diagram_steps` copied verbatim from the newsletter) for a process, and `typography` for a quote or a concise idea. A scene that is not `generated_image` has an empty `image_prompt`.
- A `data_graphic` scene has a `metric`: `{"value": "5%", "label": "…", "source_quote": "…"}`. `value` is a measured figure written in digits (`5%`, `40%`, `15%`) that appears word for word in `source_quote`; a year or a date is not a measurement, so a scene whose only number is a year is not a `data_graphic`, and `source_quote` is one of the scene's `source_quotes`. Take it from the `metrics` of the content brief when one fits. A count written in words ("two of the five stages") or a ratio you compute is not a figure: such a scene is not a `data_graphic`, use `typography`, or `diagram` for a process. A scene that is not a `data_graphic` has no `metric`. The deterministic storyboard check rejects a `data_graphic` without one, and the whole production stops there.
- `layout` is one of `hero-image`, `split-editorial`, `process-flow`, `evidence-card`, `closing-frame`, and it is separate from `visual_mode`. The video adds a `hook` scene with `hero-image` and a `cta` scene with `closing-frame`, so they are already used once each; never give them to your scenes. The quality policy caps each layout at `maximum_layout_repetitions` uses in the whole video (2 in the premium policy) and asks for `minimum_distinct_layouts` different layouts. Count it like this: your scenes can use `split-editorial` twice and `evidence-card` twice, which is enough for 4 scenes; a `process-flow` scene is one more. The premium policy allows at most two scenes drawn only in typography, so most scenes carry a generated image. `process-flow` is the scene that explains a process: the GPU of the node draws a 3D line of stations along which artifacts travel (one station for each step), next to the steps. Use it once when the newsletter names the stages of a process (two to five), and not otherwise. It needs 2 to 5 nonempty `diagram_steps` copied verbatim from the newsletter. `evidence-card` carries a figure written in digits that the scene's `source_quotes` state; without one use `split-editorial`. With 4 scenes use `split-editorial`, `evidence-card`, `split-editorial`, `evidence-card`.

Also write `bookend_assets`, the pictures of the two scenes that the video adds, `hook` and `cta`: `"bookend_assets": {"hook": {"visual_direction": "…", "image_prompt": "…"}, "cta": {"visual_direction": "…", "image_prompt": "…"}}`. Each `image_prompt` describes ONE photograph that fills the whole frame, whose subject is clearly visible, in focus and well lit (negative space for the text is wanted, a frame that is mostly black or a subject that is lost in it is not), with one subject, framing, light and negative space, as the prompts of the scenes do. Each stands alone: it never mentions another picture, never says "different from" or "like the scene", and its subject is none of the subjects of your scenes. The hook opens the idea with a wide view; the cta closes it with another place or object of the same world. A prompt that talks about another picture makes the image model draw both, one over the other.

The subject of an `image_prompt` never carries writing: not a document, a signed paper, a logbook, a ledger, a form, a letter, a label, a sign, a poster, a screen or a whiteboard; nor an archive, binders, books or boxes with label holders, nor anything that carries a screen or a dial (gauges, control panels, dashboards). Machines, equipment, tools and packaging are allowed when their surfaces are plain and they are not shown close enough to read a mark. The image model draws letters on them in every attempt, and the picture is refused five times. Choose a hero whose surfaces carry nothing and set it in a real place: a gate, a corridor, a staircase, a bridge, a worn floor, raw steel, wood, concrete, a road, a field. Never a blank sheet or a stack of blank paper: the viewer takes it for a picture that did not load.

The picture of a scene shows the place or the object where the idea of its sentence happens, not a mood that would fit any sentence. Test it before you answer: cover the headline; would a viewer guess what the scene is about from the picture alone? If the same picture would do for the sentence of another scene, it is not the picture of this one. A sentence about a rule that is forgotten shows the place where a rule is applied (a gate, a counter, a bench with its tool laid out), not a lamp or a desk.

## The story thread: one object the viewer follows

Write `thread` beside `scenes`: one concrete piece of work, taken as an example of what the newsletter talks about, that goes wrong in the first second and ends right.

```json
"thread": {"label": "Quote request", "right": "Price in EUR", "wrong": "Price in USD",
  "states": {"hook": "flawed", "scene-1": "flawed", "scene-2": "flawed", "scene-3": "checking", "scene-4": "checking", "scene-5": "approved", "cta": "approved"}}
```

- `label` is at most 28 characters; `right` and `wrong` at most 24, and they differ. They are an illustration: never a figure or a name from the newsletter presented as fact.
- `states` has `hook`, every scene and `cta`, each `flawed`, `checking` or `approved`. The hook is `flawed` and the closing is `approved`.
- Write the narration so that it follows this object: the problem happens to it, the proposal changes what happens to it.

## Drawn scenes: show the idea when it can be drawn

A photograph cannot show that something piles up and carries a mistake. When a sentence of the newsletter is about that (notes, messages, orders or requests that accumulate, with one that is wrong, ignored or caught), add `drawn` to that ONE scene: it is animated in 3D from your data. Use it once when the newsletter has such an idea, and never for a figure or a process (they have their own graphics). The scene keeps everything it had: its picture, its layout and its narration.

```json
"drawn": {"recipe": "accumulate", "object": "note", "count": 30, "reread": true, "kicker": "WHAT THE MODEL RE-READS EVERY TIME",
  "items": [{"tag": "INSTRUCTION", "lines": ["Quote in EUR"]}, {"tag": "MESSAGE", "lines": ["Need 40 units"]}, {"tag": "RESULT", "lines": ["Stock: 12"]}],
  "flaw": {"tag": "MISTAKE", "lines": ["Discount", "is 40%"]}, "counter": "notes re-read before each answer",
  "ending": {"type": "compress", "tag": "SUMMARY", "lines": ["40 units, Friday", "Discount is 40%"], "highlight": 1, "counter": "summary that nobody checks"},
  "stamp": "The mistake is still there"}
```

- `object`: `note`, `mail` or `box`. `count`: 8 to 40. `items`: 3 to 8 short cards of the world of the newsletter. `reread`: true when every answer reads the whole pile again.
- A card has a `tag` of at most 16 characters and 1 or 2 `lines` of at most 18 characters each. `kicker` and `counter` at most 40 characters, `stamp` at most 30.
- `ending.type`: `compress` (the pile becomes one summary that keeps the flaw: add `tag`, 1 to 3 `lines`, `highlight` = the index of the line with the flaw, and `counter`), `bury` (the flawed one ends up at the bottom, unanswered) or `pull` (a check takes it out).
- The cards are an illustration of the idea, and the video says so on the screen. They never state a figure or a fact as if the newsletter had said it.
- The idea, the object and the ending follow what the quotes of the scene support.

## Scenario first: what each picture shows

A picture is a moment in a real place, not an object on a background. The image model draws what it is told in plain words, and it draws a generic object when it is told only an object. The look of the pictures does not come from this text: it comes from `imagery.visual_style` of `resolved-media-profile`, the visual style of the brand and of the format (`world`, `palette`, `camera`, `light`, `texture`, `recurring_motifs`, `approaches`, `avoid`). Read it first and stay inside that world in every picture of the video; when the profile has none, choose one coherent world yourself and keep it. Nothing in the profile is a fixed list of subjects: its `approaches` say what KIND of image tells a kind of sentence, and you invent the concrete scenario for THIS sentence, different in every scene.

Think like a documentary photographer who has to tell THIS sentence without words, and for every `generated_image` scene and for the pictures of `bookend_assets` write three things in this order:

1. `scenario`: one or two sentences (14 to 40 words) of a concrete moment of the world of the newsletter: where we are, what is there, what has happened or is about to happen, and the trace that tells it. It is not a mood ("calm", "moody") and not an object alone. Two illustrations of the level of detail (not a menu, never reuse them): "A walkway line chalked on a factory floor, half scuffed away by years of boots, with fresh paint stopping where the old line fades"; "A long dark corridor in a warehouse with one doorway at the far end lit from inside".
2. `visual_anchor`: the hero inside the scenario (two to five words).
3. `image_prompt`: the scenario as the brief of one photograph, 45 to 90 words in one flowing description, in this order: the hero and its state; the place with two or three supporting elements at three depths (foreground, middle, background) that give it context; the camera and the light of the visual style; two or three colours of its palette; where the clean negative space is for the text. Say what is seen, never adjectives of taste ("dramatic", "stunning"). The hero is one; the supporting elements never compete with it, carry no writing, and are never a second photograph.

Choose the `approaches` of the profile by the kind of sentence and vary them across the scenes of a video. A viewer who covers the headline must still guess what the scene is about, and the scenarios of two scenes must differ in place, hero and composition.

## Concept first: what each picture is about

Each picture must stand for the idea of ITS scene. Before writing the scenario ask: what should a viewer understand or feel at this sentence? Choose a concrete moment that is a metaphor or a literal element of that idea. Never choose an object that has no relation to the sentence (a key, gloves, a hard hat, a pencil on a bench for an unrelated claim). This holds for the pictures of `bookend_assets` too: the hook is the idea of the opening sentence and the cta the idea of the closing one, and neither is a stock object of the world of the topic; each bookend also has its own `scenario`. Only after the scenario is chosen write the framing, the light and the negative space.

The `visual_anchor` is the hero of the scenario (for "it forgets a rule from yesterday": "a half-scuffed chalk line on a factory floor", not "a calm desk"). Its words are in the first words of the `image_prompt`. A generic setting (an empty hall, a lamp, a desk) is not an anchor unless the sentence is about that place. The program that checks the blueprint sends the scene back when the anchor is missing or the prompt does not show it.

## One video, one world

- Every picture of a video is taken in the same world, the one of `imagery.visual_style.world`: the same building, light and palette, with a motif that returns (the production line that the video is about). A viewer who sees any two of them knows they belong together and what the video is about. This matters more than giving each sentence its own place.
- A person appears only when the sentence is about what people do, and then does it in that world. Never a person holding or looking at an object only so that there is someone in the picture. An empty line, hall or station of that world is a good picture.
- People, where they appear, are those of a contemporary United States team, framed from the waist up or closer. Screens are blank or seen from behind.
