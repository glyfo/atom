# Quality evaluation

Produce quality evidence before a video is rendered or released.

Use deterministic checks for measurable requirements such as duration, dimensions, format, file integrity, and required fields. Use semantic evaluation when a criterion needs judgment, such as source fidelity, brand consistency, or scene suitability. Request human review when the production policy requires it.

Write the results to a `quality-report` Artifact. Each check records its criterion, method, result, and supporting evidence. Use `deterministic`, `semantic`, or `human` for the method. Use `passed`, `failed`, or `inconclusive` for a result. The Skill can report an inconclusive result. It does not change a Run or Stage-execution state.

Factory Operations applies the Stage acceptance criteria and its recovery policy to the `quality-report`. Operations decides whether the Stage execution becomes `done`, retries, escalates, or becomes `failed`.
