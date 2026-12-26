# Agent artifact policy

Issue: [#17](https://github.com/glyfo/atom/issues/17).

An agent never receives the operator's filesystem as an input. A Stage contract is the complete list of artifacts it may read and write. This keeps untrusted text from becoming instructions to read host files.

## Current delivery

The newsletter Stages `source.extract`, `treatment.design`, `finishing.plan`, and `content.adapt`, plus short-video `recording.cut` and `script.write`, are text/JSON only. They use Atom's sealed Claude executor:

- Atom reads only their declared input artifacts and puts their text in the prompt.
- Claude starts with no tools, no added workspace, no MCP servers, no user settings, and no persisted session.
- Atom validates the structured result and writes only declared output artifacts.
- Directories, binary files, and inputs above 200,000 characters are rejected.

The policy is intentionally not enabled for multimedia Stages. They keep the existing workspace executor until Atom has a mediated media tool that accepts artifact IDs rather than filesystem paths.

## Target model

```text
Stage contract  -> artifact IDs the attempt may read and write
Skill manifest  -> tool IDs the attempt may call
agents.yaml     -> CLI and model only
Atom runtime    -> enforces artifact and tool authorization
```

The final model has no general `Read`, `Write`, shell, path, network, or MCP permission. A future tool call must be shaped like `artifact.inspect("approved-base-track")`, never a host path. Atom resolves the ID, applies size/type limits, runs the implementation, and returns a bounded result.

## Migration rule

Use the sealed executor for text/JSON Stages now. Do not convert a Stage with an audio, image, video, or directory artifact until the required mediated tool exists and has a contract test.
