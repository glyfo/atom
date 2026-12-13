# Hook writing

Write the script of a faceless short video: an opening line that keeps a viewer watching, then the lines that deliver on it.

Read `video-brief` (topic, audience, goal, tone). Write for the ear: short sentences, one idea per line, spoken aloud in 30 to 45 seconds in total.

- The hook is the first thing spoken. It states the promise or the surprise of the video in one sentence, with no greeting and no introduction.
- Each following line is one spoken sentence of at most 22 words, in the order a viewer needs them. The last line says what to do next, when the goal asks for it.
- Say only what the brief supports. Do not invent figures, names or claims.

Write the Artifact `video-script` as a JSON object:

```json
{"language": "en", "hook": "…", "lines": ["…", "…"]}
```

`language` is `en` or `es`, the language of the brief.
