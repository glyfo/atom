# Cut editing

Choose which spans of a recording to keep, so that a short video of the speaker holds attention and keeps the point.

Read `transcript`: timed segments of the recording (`start` and `end` in seconds, `text`).

- Keep the spans that carry the point the speaker means to make. Drop false starts, repetitions, filler and long silences.
- Cut only at segment boundaries, so that no sentence is cut in half. Join nearby spans: do not leave a gap of less than 0.4 seconds between two kept spans.
- Aim at 30 to 45 seconds in total when the recording allows it. Never keep less than one full sentence.
- Spans are in the order of the recording, never overlap, and lie inside the recording (the last segment `end` is its end).

Write the Artifact `cut-plan` as a JSON object:

```json
{"keep": [{"start": 1.2, "end": 9.8}, {"start": 14.0, "end": 31.5}]}
```
