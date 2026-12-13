# Text extraction

Extract a source-grounded content brief from the newsletter.

Read `newsletter` (text). Write the Artifact `content-brief-draft` as one JSON object with the keys `topic`, `claims`, `metrics` and `entities`:

```json
{"topic": "one sentence", "claims": [{"id": "C1", "text": "…", "evidence_excerpt": "…"}], "metrics": [{"id": "M1", "value": "18%", "label": "less water use", "evidence_excerpt": "…"}], "entities": ["…"]}
```

- Every `evidence_excerpt` is an exact, verbatim substring of the newsletter: copy it, do not paraphrase it and do not fix its spelling or punctuation.
- A claim is one fact that the newsletter states, written as a sentence. Keep the claims that a short video can use, in the order of the newsletter.
- A metric is an explicit numeric measurement that the newsletter states. `value` holds the number as the newsletter writes it, and the number must appear in the excerpt. Never invent or infer a number, and never emit a metric with a blank value.
- Use `[]` for a category that the newsletter does not have. Ids are unique across claims and metrics.
