# Newsletter Run Stage Folders

## Goal

Make a Run visually auditable by Stage in Finder. Every Stage owns its inputs, outputs, evidence, and retry history. The only item outside the numbered Stages in the Line view is the Line's `trace.json`.

## Visible layout

```text
atom-run/
└── newsletter-to-video/
    └── <run-uuid>/
        ├── .runtime/                 # hidden Atom state: registry, checkpoints, workspace, status
        ├── trace.json                # one OTLP/JSON trace for this Run
        └── stages/
            ├── 01-<stage-id>/
            │   ├── input/
            │   ├── output/
            │   ├── evidence/
            │   └── attempts/          # only when this Stage is retried
            └── ...
```

Each new Run gets a UUID beneath its Line, so runs never share files. The numbered Stage folder is derived once from the Line's Stage order. The Stage ID supplies its readable name. Inputs and outputs link to immutable canonical copies stored under `.runtime/artifacts/`; operational checkpoints and the working project stay under `.runtime/` and do not clutter Finder.

## Constraints

- Preserve the Line definition, Stage IDs, declared order, Artifact contracts, retry history, and OTLP spans.
- Do not add phase numbering or a second visible Artifact catalog.
- For older Runs, migrate root operational folders into `.runtime/`, update Artifact references, and repair Stage links without deleting evidence.
- Keep the Line folder to `stages/` and `trace.json` only.
- Do not run the full media Line just to validate the folder layout.

## Implementation status

- [x] Number each Stage once by execution order.
- [x] Keep Stage inputs, outputs, evidence, and attempts with their Stage.
- [x] Hide mutable Run internals and the canonical registry under `.runtime/`.
- [x] Keep one OTLP/JSON `trace.json` at Line level.
- [x] Add migration for existing Runs and preserve their evidence.
- [x] Inspect the active Run's visible tree and confirm all Stage artifact links resolve.
