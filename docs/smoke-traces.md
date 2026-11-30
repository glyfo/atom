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

`manifest.json` is the entry point for an automated review. It lists the result, every capability check, elapsed time, artifact path, size, SHA-256 digest, and the OTLP trace location. Its schema identifier is `atom.smoke.manifest/v1`. Text and code checks record `nonempty_text`; code also records Python syntax, function definition, and the result of calling the generated function with `4`. Decision records whether it returned a boolean. Extraction compares the invoice number, vendor, and total with expected values.

`trace.json` uses OTLP JSON. It has one `atom.smoke` root span and one child span for each inference request. Each child span records the full smoke prompt, the full text response or structured decision and extraction response, the requested model, elapsed time, deterministic validation status, and artifact metadata when it creates media. Image and video bytes stay in their files; the trace records their paths, sizes, and SHA-256 digests. The `atom.validation.checks` attribute contains the check results as JSON.

When a runtime returns token usage, the trace records input, output, and total token counts in `gen_ai.usage.*` attributes. Decision requests include input token counts from System One. Missing usage fields mean that the server did not return token accounting for that endpoint. Use latency, tokens, model, and exact workload to compare local runs with cloud estimates. Apply each provider's current pricing separately; smoke traces do not contain cloud prices or GPU rental rates.

Each `run-N/` directory contains the image and video from one complete pass.

## Review with an agent

Give the agent the smoke directory and ask it to inspect `manifest.json` first. A passing run has all of these properties:

- `result` is `passed`.
- Every entry in `runs` has six checks: text, code, decision, extraction, image, and video.
- Every artifact path exists and its SHA-256 digest matches the manifest.
- The trace has an `atom.smoke` span with status code `1` and six child spans per run, each with status code `1`.
- The reported timings match the `atom.elapsed_ms` attributes in the trace.

Treat status code `2`, a missing child span, a missing artifact, or a digest mismatch as a failed validation. Compare the summary timings with earlier runs on the same node to find performance changes.

These checks measure functional correctness for fixed examples. They do not score writing quality, broad coding ability, decision quality beyond the returned type, or extraction on unseen documents. They also do not measure distance from a frontier model. Compare models only with the same prompts, scoring rules, hardware, and inference settings. Report latency separately from task accuracy; there is no universal inference speed threshold that makes a model good or bad.

The trace proves that Atom made each request and wrote the returned file. It does not prove that an image or video matches the prompt. Review `image.png` and `video.webm` when visual quality or motion matters.

Smoke inputs are fixed examples. The trace stores their full prompts and text or structured outputs. Do not use this capture path for production prompts, documents, or model output unless your data policy permits it.
