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

## GPU resource profile

`atom test gpu --runs 1 --output-dir /path/outside/atom/atom-gpu-test` measures text, code, scene composition, decision, extraction, and five fixed-seed 512 × 512 image prompts in sequence. It is a repeatable resource profile, not a visual-quality score. It does not request GPU video.

The output directory contains `manifest.json`, `responses.json`, `trace.json`, `system-before.json`, `system-after.json`, and `run-N/image-01.png` through `image-05.png`. The manifest records service versions, hardware snapshots, startup time, latency summaries, token rates when reported, deterministic checks, and the response archive path/count. `responses.json` contains every synthetic request and its full returned response, model, elapsed time, generation parameters, and token usage as reported. Image responses link to local PNG files with byte size and SHA-256; image bytes are not embedded in JSON. The OTLP trace remains the detailed timing and GPU evidence, with one span per request plus before/after snapshots. Each request span records its synthetic input, response or image metadata, server latency, GPU/VRAM samples, image resource policy (including llama.cpp release and pre-generation free VRAM), and process memory attribution when Windows exposes it. If the WDDM process query is unavailable, the trace records that limitation explicitly.

The output path must be outside the Atom source checkout and empty. By default the CLI creates a timestamped `atom-gpu-test-*` directory in the current working directory. Run the command from `/Users/alex/agents` or pass another path outside the repository. This test requires Atom CLI 0.5.40 and Atom Server 0.4.33 or later.

## Manifest

`manifest.json` is the review entry point. It records the result, deterministic checks, elapsed times, image path, byte size, SHA-256 digest, and OTLP trace location. Its schema is `atom.test.manifest/v1`.

Text must preserve the four incident facts. Code must parse as Python and define a typed `square(number)` with a docstring whose restricted arithmetic expression returns the expected results for positive, zero, negative, and decimal inputs. The checker does not execute generated Python. Decision must return a System One `noul` probability and classify the explicit refund request at 0.5 or higher. Extraction must return the expected invoice number, vendor, and total. Image validation checks that Atom returned a valid PNG; it does not score visual quality.

## Trace

`trace.json` uses OTLP JSON. `atom test all` has one `atom.test` root span and five inference spans per run. `atom test gpu` has a root span, before/after snapshot spans, and ten request spans per completed run (text, code, scene composition, decision, extraction, and five images). Request spans record the full input, text or structured output, requested model when reported, latency, validation checks, token usage when reported, GPU metrics, and image artifact metadata. Image bytes remain in PNG files; the trace and `responses.json` store the path, size, and SHA-256 digest.

`atom.usage.status` distinguishes `reported`, `partial`, `zero_reported`, and `unavailable`. A zero token count does not mean the request or response was empty; inspect `gen_ai.input.messages` and `gen_ai.output.messages`. Do not estimate provider cost from missing token counts. Compare identical prompts, outputs, models, and settings, then apply the relevant cloud prices or GPU rental rates separately.

## Automated review

Give an agent the output directory and ask it to inspect `manifest.json` first. A passing run has a `passed` result, five checks per run, matching artifacts and SHA-256 digests, and a successful root span plus five successful child spans per run. For three runs, the trace has 16 spans total. Missing spans, files, or digest mismatches indicate an incomplete run.

These fixed examples measure contract correctness and latency. They do not measure general model quality or distance from frontier models. Inspect `image.png` separately when visual quality matters. This test suite does not evaluate GPU video, motion quality, or video latency because GPU video is outside the node's current validated capacity. CPU video composition has its own local checks.

The trace stores prompts and model outputs. Do not use this capture path for production data unless your data policy permits it.
