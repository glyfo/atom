# Scene pacing

Time the scenes of a storyboard so that each one lasts as long as its idea needs.

Read `manifest.json` in `approved-base-track`: `duration_seconds` and `lines`, the spoken lines with their `start` and `end`. A scene covers one idea: one line, or a few short lines that belong together.

- Scenes follow each other with no gap and no overlap. The first starts at 0 and the last ends at `duration_seconds`.
- A scene starts when its first line starts and ends when the next scene starts. A scene lasts between 2 and 8 seconds. Never cut a spoken line across two scenes.
- Change scene at the changes of idea, and a little faster at the start of the video than at the end.

Write the Artifact `short-storyboard` as a JSON object. Each scene has an `id`, a `start` and an `end` in seconds and its `overlays` (see the Skill `overlay.pieces`):

```json
{"scenes": [{"id": "s1", "start": 0, "end": 3.4, "overlays": [{"text": "…", "position": "center"}]}]}
```
