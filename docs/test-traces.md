# Review test results

`atom test all` writes a record under its output directory. The default directory is `atom-skills-test/`.

```
atom-skills-test/
  manifest.json
  trace.json
  run-1/
    image.png
    video-text.webm
    video-image.webm
  run-2/
  run-3/
```

## Files

`manifest.json` is the entry point for an automated review. It lists the result, each deterministic check, elapsed time, artifact path, size, SHA-256 digest, and OTLP trace location. Its schema identifier is `atom.test.manifest/v1`.

Text generation must return three bullets that preserve the incident duration, payment impact, recovery, and data-loss status. Code generation must return valid Python with a typed `square(number)` function, a docstring, and a multiplication or power-by-two expression that computes expected values for positive, zero, negative, and decimal inputs. The checker parses the code and evaluates only that restricted expression. It does not execute generated Python. Decision must return a System One `noul` probability between 0 and 1, and the explicit refund request must score at least 0.5. Extraction must return the expected invoice number, vendor, and total. Image and both video checks confirm that Atom wrote files with valid PNG and WebM signatures. They do not score visual content or motion.

Each run generates a film still and sends the same prompt once to text-to-video and once to image-to-video. The image-to-video request uses that run's still as its initial frame. The benchmark image is 1024×576 at 12 steps. Each benchmark video is 768×432, 49 frames at 16 fps, and 20 steps. The prompts describe a climber on a Himalayan ridge, with a camera move, blowing snow, and moving clouds. These are short creative previews, not finished YouTube assets.

`trace.json` uses OTLP JSON. It has one `atom.test` root span and seven child spans per run. Each child span records the test prompt, the text response or structured decision and extraction response, the requested model, elapsed time, deterministic validation status, and artifact metadata when it creates media. Image and video bytes stay in their files. The trace records their paths, sizes, and SHA-256 digests. The image-to-video span also records the input image path, size, format, and SHA-256 digest. The `atom.validation.checks` attribute contains the check results as JSON.

When a runtime returns token usage, the trace preserves the complete usage object in `atom.usage.raw` and records positive token counts in `gen_ai.usage.*`. `atom.usage.source` identifies the reporting endpoint when available. `atom.usage.status` means `reported` when every expected count is positive, `partial` when at least one count is positive but others are zero or missing, `zero_reported` when the runtime returned only zero counts, and `unavailable` when the response had no usage object. A zero count does not mean that Atom sent an empty prompt or received no response. Check `gen_ai.input.messages` and `gen_ai.output.messages` for the actual request and response.

Some runtimes omit token accounting for specific endpoints. Do not estimate cost from missing counts. Use the prompt, response, model, latency, and exact workload to compare local runs with cloud estimates. Apply each provider's current pricing separately. Test traces do not include cloud prices or GPU rental rates.

Each `run-N/` directory contains the image, text-to-video clip, and image-to-video clip from one complete pass.

## Review with an agent

Give the agent the test directory and ask it to inspect `manifest.json` first. A passing run has all of these properties:

- `result` is `passed`.
- Every entry in `runs` has seven checks: text, code, decision, extraction, image, text-to-video, and image-to-video.
- Every artifact path exists and its SHA-256 digest matches the manifest.
- The trace has an `atom.test` span with status code `1` and seven child spans per run, each with status code `1`.
- The reported timings match the `atom.elapsed_ms` attributes in the trace.

Treat status code `2`, a missing child span, a missing artifact, or a digest mismatch as a failed validation. Compare the summary timings with earlier runs on the same node to find performance changes.

These checks measure functional correctness for fixed examples. They do not score writing quality, general coding ability, decision quality beyond this refund classification, or extraction on unseen documents. They do not measure distance from a frontier model. Compare models with the same prompts, scoring rules, hardware, and inference settings. Report latency separately from task accuracy. There is no universal speed threshold that makes a model good or bad.

The trace proves that Atom made each request and wrote the returned files. It does not prove that an image or video matches the prompt. Review `image.png`, `video-text.webm`, and `video-image.webm` when visual quality or motion matters. The test runs text-to-video and image-to-video separately so one result cannot hide a failure in the other path.

Test inputs are fixed examples. The trace stores their full prompts and text or structured outputs. Do not use this capture path for production prompts, documents, or model output unless your data policy permits it.
