# Stage evaluation and regression cases

Atom records each acceptance criterion on the Stage attempt that produced or consumed the evidence. A criterion result is one of:

- `passed`: evidence meets the criterion.
- `failed`: evidence does not meet the criterion.
- `needs_review`: evidence requires a person to decide.
- `not_evaluated`: no evaluator has supplied a result yet.

The evaluation source identifies how the decision was reached: `deterministic`, `semantic`, or `human`. An annotation also records its actor, explanation, optional evidence file and hash. Annotation history is append-only; updating a criterion creates a new feedback event while leaving previous events in the Stage attempt's `evidence/evaluation.json`.

## Record an evaluation

```sh
atom factory annotate-stage RUN_ID STAGE_ID \
  --criterion schema-valid \
  --result failed \
  --source deterministic \
  --actor scene-compose-validator \
  --comment "Scene 1 used a visual_mode outside the schema."
```

Use `--attempt N` to annotate an earlier attempt. Use `--evidence report.json` to copy a report into that attempt's evidence folder and record its SHA-256. The current evaluation and its history appear in the Run's `trace.json` and `trace.html`.

The runtime records exact check IDs and boolean results emitted by an executor when they match declared Stage acceptance criteria. Criteria without matching evidence remain `not_evaluated`; Atom does not infer success from a process exit code. Known deterministic storyboard validator failures can mark `schema-valid` or `source-coverage` failed with the validator message as evidence.

## Retry a failed Stage in place

```sh
atom factory retry-stage RUN_ID STAGE_ID --reason "Use only catalog quote IDs and an allowed visual_mode."
```

For a failed Run, this reruns the failed Stage using the same immutable input Artifacts. Earlier attempts stay in the Run, so the trace displays the rejection and correction side by side. Completed/reviewed Stages retain the existing supersede-and-rebuild behavior for their downstream Stages.

## Export a portable regression case

```sh
atom factory export-case RUN_ID STAGE_ID --output-dir /tmp/scene-compose-regression
```

The case contains `case.json`, a short `README.md`, and `inputs/` with copied input snapshots. It records Factory/Line/Stage versions, acceptance criteria, the selected attempt's failure and evaluation, and SHA-256 hashes for copied input files. It does not copy full prompts or raw model responses; those remain in the original local Run diagnostics. The manifest points to the source Run trace and gives the command for an in-place Stage retry.

## LangSmith comparison

LangSmith records each unit of work and supports feedback on intermediate runs, then uses selected traces as examples for offline evaluation. Atom keeps its domain vocabulary (`Run → Stage execution → Trace`) and records feedback against a Stage attempt and criterion. Exported cases provide a local, portable input snapshot and evidence bundle without requiring an external trace service or paid API.

References: [LangSmith observability concepts](https://docs.langchain.com/langsmith/observability-concepts), [inline trace feedback](https://docs.langchain.com/langsmith/annotate-traces-inline), and [evaluation concepts](https://docs.langchain.com/langsmith/evaluation-concepts).
