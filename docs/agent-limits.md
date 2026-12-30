# Agents of a production: models, limits, context and trace

`agents.yaml` of a set of definitions (or `--agents`) binds each agent Stage. No definition mentions it.

| Key | Values | Effect |
| --- | --- | --- |
| `cli` | `claude`, `codex` | Which command runs the Stage |
| `model` | a model name | |
| `effort` | `low`, `medium`, `high`, `xhigh`, `max` | Reasoning effort (claude) |
| `budget_usd` | above 0 | The call stops when it has spent this (claude) |
| `timeout_seconds` | above 0 | The call is failed after this |
| `context` | `carried`, `reason`, `fresh` | What a Stage that is done again is told: the reason and its draft, the reason, or nothing |

Every agent sees only the declared inputs of its Stage. A reviewer such as `cards.critique` runs `fresh`: it judges what is there, not what was meant.

`atom factory trace <production>` lists every attempt with its model, limits, time, cost, tokens and, when it failed, why. Calls are kept in `calls.jsonl` of the production, the failed ones too.

## The chain of `cards-video`

`source.extract` → `story.design` → `cards.design` → `cards.verify` → `cards.preview` → `cards.critique` → `cards.board` → `cards.approve` (a person) → `cards.render` → `cards.review` (a person)

A rejection by the checks or by the critic makes `card-design` again, at most twice (`self-repair.json`).
