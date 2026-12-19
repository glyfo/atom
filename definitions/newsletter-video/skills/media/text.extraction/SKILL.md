# Text extraction

Extract a source-grounded content brief from the newsletter.

Read `newsletter` (text). Write the Artifact `content-brief-draft` as one JSON object with the keys `topic`, `claims`, `metrics`, `entities` and `processes`:

```json
{"topic": "one sentence", "claims": [{"id": "C1", "text": "…", "evidence_excerpt": "…"}], "metrics": [{"id": "M1", "value": "18%", "label": "less water use", "evidence_excerpt": "…"}], "entities": ["…"], "processes": [{"name": "Answering a quote request", "steps": ["Read the request", "Check stock", "Set the date"]}]}
```

- Every `evidence_excerpt` is an exact, verbatim substring of the newsletter: copy it, do not paraphrase it and do not fix its spelling or punctuation.
- A claim is one fact that the newsletter states, written as a sentence. Keep the claims that a short video can use, in the order of the newsletter.
- A metric is an explicit numeric measurement that the newsletter states. `value` holds the number as the newsletter writes it, and the number must appear in the excerpt. Never invent or infer a number, and never emit a metric with a blank value.
- Use `[]` for a category that the newsletter does not have. Ids are unique across claims and metrics.
- A process is a sequence of two to five stages that the newsletter names: a markdown table whose rows are stages, a numbered or bulleted list of stages, or a sentence that lists them in order. `name` is a short label of the process, and `steps` has the text of each stage, in order, copied **verbatim** from the newsletter (for a table, the text of the cell of the first column; for a list, the bold lead-in or the short phrase of each item). Every step is an exact substring of the newsletter, so the step is found word for word. A table of more than five rows or a list that is not a sequence (parts of a whole, not stages) is not a process. The video draws one process as a scene, so list every process the newsletter names, the most important first. Use `[]` when it names none.
