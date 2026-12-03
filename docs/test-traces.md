# Review test results

`atom test all` validates text generation, code generation, decision, extraction, and image generation. It deliberately sends no GPU video requests. The default output directory is `atom-skills-test/`:

```text
atom-skills-test/
  manifest.json
  trace.json
  run-1/
    image.png
  run-2/
    image.png
  run-3/
    image.png
```

## Manifest

`manifest.json` is the review entry point. It records the result, deterministic checks, elapsed times, image path, byte size, SHA-256 digest, and OTLP trace location. Its schema is `atom.test.manifest/v1`.

Text must preserve the four incident facts. Code must parse as Python and define a typed `square(number)` with a docstring whose restricted arithmetic expression returns the expected results for positive, zero, negative, and decimal inputs. The checker does not execute generated Python. Decision must return a System One `noul` probability and classify the explicit refund request at 0.5 or higher. Extraction must return the expected invoice number, vendor, and total. Image validation checks that Atom returned a valid PNG; it does not score visual quality.

## Trace

`trace.json` uses OTLP JSON. It contains one `atom.test` root span and five inference spans per run. Spans record the full input, text or structured output, requested model when reported, latency, validation checks, token usage when reported, and image artifact metadata. Image bytes remain in `image.png`; the trace stores the path, size, and SHA-256 digest.

`atom.usage.status` distinguishes `reported`, `partial`, `zero_reported`, and `unavailable`. A zero token count does not mean the request or response was empty; inspect `gen_ai.input.messages` and `gen_ai.output.messages`. Do not estimate provider cost from missing token counts. Compare identical prompts, outputs, models, and settings, then apply the relevant cloud prices or GPU rental rates separately.

## Automated review

Give an agent the output directory and ask it to inspect `manifest.json` first. A passing run has a `passed` result, five checks per run, matching artifacts and SHA-256 digests, and a successful root span plus five successful child spans per run. For three runs, the trace has 16 spans total. Missing spans, files, or digest mismatches indicate an incomplete run.

These fixed examples measure contract correctness and latency. They do not measure general model quality or distance from frontier models. Inspect `image.png` separately when visual quality matters. This test suite does not evaluate GPU video, motion quality, or video latency because GPU video is outside the node's current validated capacity. CPU video composition has its own local checks.

The trace stores prompts and model outputs. Do not use this capture path for production data unless your data policy permits it.
