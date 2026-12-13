# Short-video Factory

Definitions in the Core format with real Skills. Two ways in (a brief with no one on camera, or a recording of a person), one production after them, and three decisions of a person: the base track, the storyboard and the finished video.

```
atom factory produce demo --definitions short-video --recipe short-video \
  --input video-brief=definitions/short-video/examples/brief.json \
  --input resolved-media-profile=definitions/short-video/examples/profile.json \
  --choose source=faceless
atom factory decide demo --role editor      # once for each decision that `produce` reports
atom factory progress demo
atom factory cost demo
```

For a recording, use `--choose source=talking-head --input source-recording=<video>`. A production lives in `<atom-run>/productions/<id>/` and is resumed with the id alone. The agent Stages call `claude -p`; voice and transcription need `atom voice install`.
Overlays of the short-video Factory are drawn with Pillow, which has to be installed (`pip install pillow`).
