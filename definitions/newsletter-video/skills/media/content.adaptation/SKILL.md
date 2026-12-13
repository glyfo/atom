# Content adaptation

Write the finished editorial deliverables that `deliverable-request` asks for, from the story of the video.

Read `deliverable-request` (`items`: each with `id`, `type` (`social-post`, `blog-article` or `email`), `destination`, and the private fields `audience`, `objective`, `editorial_angle` and `call_to_action`), `content-brief` (the claims, each with an `id` and an `evidence_excerpt`) and `approved-treatment` (the thesis, the opening promise and the conclusion).

Write the Artifact `content-deliverables-draft` as `{"deliverables": [ … ]}` with exactly one object for each requested item, with its `id`, and these fields:

- `social-post`: `caption`, `hashtags` (a list), `call_to_action`, `source_refs`.
- `blog-article`: `title`, `dek`, `body`, `call_to_action`, `source_refs`.
- `email`: `subject`, `preheader`, `body`, `call_to_action`, `source_refs`.

Rules:

- The claims of the content brief are the only factual authority. Add no fact, statistic, quote or attributed claim. `source_refs` has one or more claim ids from the brief.
- Say that a report recorded a result unless the source states what caused it. Never write a cause that the source does not state.
- Do not write in the first person for a source or a brand unless the source names that speaker. Never invent a limitation, a recommendation, a speaker or an outcome.
- `audience`, `objective` and `editorial_angle` are private instructions for you: never quote, mention or copy them. Use the requested `call_to_action` only in its own field.
- Write finished publication copy, never process notes, prompt text, placeholders or labels such as "Blog article". Hashtags go only in `hashtags`. Do not pad when the source is brief.
