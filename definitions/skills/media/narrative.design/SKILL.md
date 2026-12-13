# Narrative design

Shape the story of the video and the director's treatment from the content brief.

Read `content-brief` (topic, claims, metrics, entities, and `source_text`, the newsletter) and `resolved-media-profile` (`format.target_duration_seconds`, `voice`, `composition_rules.editorial_system`).

Write two Artifacts.

**`narrative`**: the words that are spoken, in order. A JSON object `{"language": "en", "opening": "…", "beats": ["…"], "closing": "…"}`. Natural spoken language, in the language of the newsletter (`en` or `es`). Use only what the claims support. Do not invent facts, names, dates or figures. The whole text, read at the pace of `voice.pace_wpm` (145 when the profile has none), must take between 80% and 100% of the target duration, and never longer than it: the narration is spoken at that pace and is refused when it runs past the target. The opening is the hook and states the central result. The closing is a short, relevant call to action. The opening and the closing are also the headlines of the first and the last scene on the screen, so each one stays inside the `screen_text` limits of the profile (at most `max_characters` characters and `max_words` words) and is **at most 40 characters long**: a longer line does not fit in three lines of the large type of the first and last scene, and the plan of the scenes refuses it.

**`directorial-treatment`**: how the story is told. A JSON object:

```json
{"schema": "atom.directorial-treatment/v1", "thesis": "…", "opening_promise": "…",
 "narrative_progression": [{"beat_id": "hook", "role": "opening"}, {"beat_id": "scene-1", "role": "evidence"}, {"beat_id": "cta", "role": "conclusion"}],
 "conclusion": "…", "visual_motifs": ["…"], "pacing_curve": [3.5, 5, 5, 4],
 "audio_intent": {"narration": "…", "music": "…"}, "constraints": ["Use only source-backed claims"], "source_claim_ids": ["C1"]}
```

`narrative_progression` has one entry for `hook`, one for each scene of the blueprint in order (`scene-1`, `scene-2`, …) and one for `cta`, and no other. The first role is `opening` and the last is `conclusion`; the rest are `evidence`, `explanation` or `implication`. `thesis`, `opening_promise` and `conclusion` are nonempty. `source_claim_ids` lists the claims that the video uses.
