# Review smoke results

`atom smoke` writes a complete record under its output directory. The default directory is `atom-smoke/`.

```
atom-smoke/
  manifest.json
  trace.json
  run-1/
    image.png
    video.webm
  run-2/
  run-3/
```

## Files

`manifest.json` is the entry point for an automated review. It lists the result, every capability check, elapsed time, artifact path, size, SHA-256 digest, and the OTLP trace location. Its schema identifier is `atom.smoke.manifest/v1`.

`trace.json` uses OTLP JSON. It has one `atom.smoke` root span and one child span for each inference request. Each child span records the capability, requested model, fixed smoke input, elapsed time, and artifact metadata when it creates media.

Each `run-N/` directory contains the image and video from one complete pass.

## Review with an agent

Give the agent the smoke directory and ask it to inspect `manifest.json` first. A passing run has all of these properties:

- `result` is `passed`.
- Every entry in `runs` has six checks: text, code, decision, extraction, image, and video.
- Every artifact path exists and its SHA-256 digest matches the manifest.
- The trace has an `atom.smoke` span with status code `1` and six child spans per run, each with status code `1`.
- The reported timings match the `atom.elapsed_ms` attributes in the trace.

Treat status code `2`, a missing child span, a missing artifact, or a digest mismatch as a failed validation. Compare the summary timings with earlier runs on the same node to find performance changes.

The trace proves that Atom made each request and wrote the returned file. It does not prove that an image or video matches the prompt. Review `image.png` and `video.webm` when visual quality or motion matters.

Smoke inputs are fixed and non-sensitive. Do not record production prompts, documents, or model output in traces unless your data policy permits it.
