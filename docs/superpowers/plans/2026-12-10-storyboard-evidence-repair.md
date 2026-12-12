# Storyboard evidence repair implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use inline execution to implement this plan task-by-task.

**Goal:** Make newsletter storyboard drafting select exact source evidence reliably and expose rejected model attempts in the Run trace.

**Architecture:** Keep the existing Line, `scene-compose` skill, retry loop, and deterministic validator. Give the model a numbered catalog of exact source excerpts and have it return citation IDs; resolve IDs to immutable source text before validation and downstream use. Record each generation attempt's validation outcome and usage in the existing draft artifact and Factory trace.

**Tech Stack:** Python, existing Atom CLI, JSON artifacts, OTLP/JSON trace.

## Global constraints

- Keep all current Run output under `~/agents/atom-run`.
- Preserve exact source validation; never accept invented or paraphrased evidence.
- Preserve failed raw responses and validation reasons.
- Do not alter Media Factory stage structure or add a new service.

### Task 1: Add source-excerpt IDs

**Files:** Modify `newsletter_storyboard.py`; test `tests/test_storyboard.py`.

- [ ] Generate stable `Q1...Qn` excerpts from nonempty source sentences/paragraphs.
- [ ] Update drafting and repair prompts to request `source_quote_ids` only, with the exact catalog included.
- [ ] Resolve IDs to exact `source_quotes` during normalization; reject unknown IDs and preserve legacy exact `source_quotes` inputs.
- [ ] Test source catalog, ID resolution, invalid IDs, and compatibility with existing exact quotes.

### Task 2: Preserve attempt outcomes in trace

**Files:** Modify `atom_client.py`, `factory_runtime/stage_view.py`; test `tests/test_storyboard.py` and `tests/test_factory_runtime.py`.

- [ ] Add a concise attempt summary to the successful `scene-compose` result and its draft artifact: attempt number, accepted/rejected, validation reason, latency, token usage.
- [ ] For failure, retain full raw responses in `draft.json` and include a trace-readable pointer plus rejection summaries in the skill error.
- [ ] Verify OTLP spans expose each attempt outcome without embedding full prompts or source text.

### Task 3: Validate and rerun

- [ ] Run focused storyboard and trace tests.
- [ ] Run the newsletter-to-video Line from the repository with the premium profile and remote server.
- [ ] Review each rejected/repaired model attempt in the trace and continue through the production/review gates, inspecting generated media before reporting completion.
