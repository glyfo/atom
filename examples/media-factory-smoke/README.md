# Media Factory smoke input

This synthetic newsletter and brand brief provide repeatable inputs for an end-to-end Media Factory check. The sample content is fictional. It includes a concrete image direction so the video Line can exercise the connected image service as well as local composition, narration, rendering, audio, captions, and packaging.

Run from the repository root. Connect to a ready Atom node first.

```bash
atom factory run brand identity-to-profile \
  --brand-source examples/media-factory-smoke/brand-source \
  --brand-brief examples/media-factory-smoke/brand-source/brand-brief.json
```

Review the candidate path printed by Atom. Approve it:

```bash
atom factory approve-brand-profile PATH_TO_CANDIDATE
```

The approved profile is stored under `~/Library/Application Support/Atom/brand-profiles/fieldnote-test/1.0.0/brand-profile.json` by default. Create a separate temporary directory for this execution. Every Run gets its own ID subfolder there; the Factory definitions and sample inputs remain untouched.

```bash
OUTPUT_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/atom-media-factory.XXXXXX")"
echo "$OUTPUT_ROOT"
```

Then check requirements and run the full production Line:

```bash
atom factory doctor \
  --brand-profile "$HOME/Library/Application Support/Atom/brand-profiles/fieldnote-test/1.0.0/brand-profile.json" \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium

atom factory run media newsletter-to-video \
  --newsletter examples/media-factory-smoke/newsletter.md \
  --brand-profile "$HOME/Library/Application Support/Atom/brand-profiles/fieldnote-test/1.0.0/brand-profile.json" \
  --composition editorial \
  --format linkedin-vertical \
  --quality premium \
  --output-dir "$OUTPUT_ROOT"
```

Atom prints a Run ID and local Run directory. At `awaiting_asset_approval`, inspect `workspace/project/asset-review.html`, then pass the same output root to each Run command:

```bash
atom factory status RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory approve-assets RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory resume RUN_ID --output-dir "$OUTPUT_ROOT"
```

Review `workspace/delivery/video.mp4`, audio, subtitles, and thumbnail. Approve the release and resume once more to create the package:

```bash
atom factory approve-release RUN_ID --output-dir "$OUTPUT_ROOT"
atom factory resume RUN_ID --output-dir "$OUTPUT_ROOT"
```

Expected evidence under the Run directory:

- `workspace/project/resolved-media-profile.json`: selected Brand, composition, format, and quality versions and hashes.
- `workspace/project/content-brief.json` and `video-blueprint.json`: extracted facts, narrative, and storyboard.
- `workspace/project/asset-plan.json` and `assets/`: generated still-image prompt, image, checksum, and review state.
- `workspace/project/voice.wav`: generated narration.
- `workspace/delivery/rendered-video.mp4`, `video.mp4`, `subtitles.srt`, and `thumbnail.png`: render and media outputs.
- `workspace/delivery/package/`: final deliverables, including MP4, poster, subtitles, and manifest.
- `attempts/` and `artifacts/`: per-Stage execution records and validated Artifact references.

`premium` is the only Quality Profile. It applies image, layout, and review gates in every Factory run.
