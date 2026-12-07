# Media Factory production line implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the active newsletter-to-video Line into a release-ready media workflow with supplied narration, final audiovisual validation, one release gate, and no unused Factory contracts.

**Architecture:** Keep `atom skill` as the interface for individual local tools. Extend the active Factory Line with an `audio.mix` Stage that consumes the silent render and an optional user-supplied narration Artifact, then run `quality.evaluate` against the final video before `deliverables.package`; only the package Stage owns the release gate. Keep image motion available as a standalone Atom Skill until a storyboard can declare per-scene motion inputs and the renderer can consume the resulting clips.

**Tech Stack:** Python 3.10+, Atom CLI, Factory YAML and JSON bindings, FFmpeg and ffprobe, unittest.

## Global constraints

- Preserve the public `atom skill audio-mix` arguments and its user-supplied narration policy. Do not add a text-to-speech provider.
- `atom factory run` must accept a run without narration and produce the current silent-video flow.
- When a user supplies narration, the delivered `video` Artifact must include it and `video-validate` must inspect the final MP4.
- A human approval gate belongs only on `deliverables.package`, after all files have been generated and reviewed.
- Do not delete untracked user output directories such as `atom-output/`, `atom-smoke/`, or `atom-skills-test/`. Add them to `.gitignore` if they are reproducible outputs.
- Remove only Factory definitions that no active Line, binding, CLI command, or test references.

---

## Audit result

The definitions validate and the suite currently passes from the Atom repository root: 140 tests pass and 18 environment-dependent tests skip. The active Line has ten Stages and explicit Factory-to-Atom bindings. Three defects limit it as a production line:

1. `audio-mix` exists as an Atom Skill but is absent from the Factory, so the normal Run cannot deliver narration.
2. `thumbnail.generate` owns `release-approval`, so approval occurs before subtitles and the delivery package exist.
3. `voice.generate` has no executable Atom implementation. `voice-audio` is retained as an optional runtime input; `motion.image` remains a working standalone command.

### Task 1: Add an explicit final-media contract and the two missing Factory Skills

**Files:**

- Create: `artifacts/rendered-video/artifact.yaml`
- Create: `skills/media/audio.mix/skill.yaml`
- Create: `skills/media/video.validate/skill.yaml`
- Modify: `artifacts/video/artifact.yaml`
- Modify: `scripts/validate_factory_definitions.py`
- Modify: `tests/test_factory_definitions.py`

**Interfaces:**

- Produces `rendered-video`, the silent output of `video.render`.
- Produces `audio.mix`, implemented by Atom's existing `audio-mix` command.
- Produces `video.validate`, implemented by Atom's existing `video-validate` command.
- Leaves `video` as the final publishable audiovisual Artifact.

- [ ] **Step 1: Write failing reachability and contract tests.**

```python
def test_active_media_artifacts_and_skills_are_declared(self) -> None:
    line = self.repository.load_line("media", "newsletter-to-video")
    outputs = {output for stage_id in line.stages for output in self.repository.stage(stage_id, "media")["outputs"]}
    self.assertIn("rendered-video", outputs)
    self.assertTrue((ROOT / "skills/media/audio.mix/skill.yaml").is_file())
    self.assertTrue((ROOT / "skills/media/video.validate/skill.yaml").is_file())
```

- [ ] **Step 2: Run the focused test.**

Run: `python3 -m unittest tests/test_factory_definitions.py -v`

Expected: fail because the new Artifact and Skill definitions do not exist.

- [ ] **Step 3: Add the contracts.**

Create `artifacts/rendered-video/artifact.yaml` with `format: mp4` and the required media properties `duration_seconds`, `width`, `height`, and `codec`. Create `skills/media/audio.mix/skill.yaml` with `id: audio.mix`, `version: 1.0.0`, `implementation.type: executable`, and `implementation.entrypoint: atom skill audio-mix`. Create `skills/media/video.validate/skill.yaml` with the same version and an entrypoint of `atom skill video-validate`. Update `artifacts/video/artifact.yaml` so its description says it is the final video after optional narration mixing.

- [ ] **Step 4: Extend definition validation.**

Make `scripts/validate_factory_definitions.py` reject an `implementation.entrypoint` that does not name an existing Atom Skill. Permit the existing `SKILL.md` and `run.py` forms, and accept the two command entrypoints above by comparing their final command token with the Atom Skill registry names.

- [ ] **Step 5: Run validation and tests.**

Run: `python3 scripts/validate_factory_definitions.py && python3 -m unittest tests/test_factory_definitions.py -v`

Expected: both commands pass.

- [ ] **Step 6: Commit.**

```bash
git add artifacts/rendered-video artifacts/video skills/media/audio.mix skills/media/video.validate scripts/validate_factory_definitions.py tests/test_factory_definitions.py
git commit -m "feat: define final media factory skills"
```

### Task 2: Put narration and final validation in the active Line

**Files:**

- Create: `factories/media/stages/audio.mix.yaml`
- Create: `factories/media/stages/video.validate.yaml`
- Modify: `factories/media/lines/newsletter-to-video.yaml`
- Modify: `factories/media/stages/video.render.yaml`
- Modify: `factories/media/stages/thumbnail.generate.yaml`
- Modify: `factories/media/stages/deliverables.package.yaml`
- Modify: `tests/test_factory_definitions.py`

**Interfaces:**

- `video.render` consumes `timeline` and `quality-report`, then produces `rendered-video`.
- `audio.mix` consumes `rendered-video` and optional `voice-audio`, then produces `video`.
- `video.validate` consumes `video` and produces `quality-report` evidence for the final media file.
- `deliverables.package` consumes the validated final video, thumbnail, subtitles, and quality report, then pauses for release approval.

- [ ] **Step 1: Write a failing stage-order test.**

```python
def test_line_mixes_and_validates_final_video_before_release(self) -> None:
    line = self.repository.load_line("media", "newsletter-to-video")
    self.assertLess(line.stages.index("video.render"), line.stages.index("audio.mix"))
    self.assertLess(line.stages.index("audio.mix"), line.stages.index("video.validate"))
    self.assertLess(line.stages.index("video.validate"), line.stages.index("deliverables.package"))
    self.assertNotIn("gate", self.repository.stage("thumbnail.generate", "media"))
    self.assertEqual("release-approval", self.repository.stage("deliverables.package", "media")["gate"]["evidence"])
```

- [ ] **Step 2: Run the focused test.**

Run: `python3 -m unittest tests/test_factory_definitions.py -v`

Expected: fail because neither Stage exists and the release gate is on `thumbnail.generate`.

- [ ] **Step 3: Create the Stage definitions.**

Create `audio.mix.yaml` with `id: audio.mix`, input `rendered-video`, output `video`, `mode: guided`, skill `audio.mix`, and dependency `video.render`. Treat `voice-audio` as an optional run input in the runtime, not a required Stage input. Create `video.validate.yaml` with input `video`, output `quality-report`, `mode: deterministic`, skill `video.validate`, and dependency `audio.mix`.

- [ ] **Step 4: Update the existing definitions.**

Change `video.render` output from `video` to `rendered-video`. Insert `audio.mix` before `thumbnail.generate` and `subtitles.generate`; make both depend on `audio.mix`. Insert `video.validate` after those derivative Stages and before packaging. Remove the gate from `thumbnail.generate`; add the existing `human-approval` and `release-approval` gate to `deliverables.package`.

- [ ] **Step 5: Run validation and focused tests.**

Run: `python3 scripts/validate_factory_definitions.py && python3 -m unittest tests/test_factory_definitions.py -v`

Expected: all active Stage inputs have an upstream producer and the only release gate is after packaging inputs.

- [ ] **Step 6: Commit.**

```bash
git add factories/media tests/test_factory_definitions.py
git commit -m "feat: add final media stages to factory line"
```

### Task 3: Wire supplied narration and final validation through the runtime

**Files:**

- Modify: `atom_client.py`
- Modify: `factory_bindings/atom-local/newsletter-to-video.json`
- Modify: `factory_runtime/runner.py`
- Modify: `factory_runtime/artifacts.py`
- Modify: `tests/test_factory_runtime.py`
- Modify: `tests/test_factory_cli.py`

**Interfaces:**

- `atom factory run ... --voice narration.wav` copies `voice-audio` into the Run inputs.
- Absent `--voice`, `audio.mix` copies `rendered-video` to the final `video` location without calling FFmpeg.
- With `--voice`, `audio.mix` invokes `audio-mix` with the rendered file, narration, and `duration_policy: strict`.
- `video.validate` invokes `video-validate` after audio mixing and records its JSON payload as quality evidence.

- [ ] **Step 1: Write failing Factory runtime tests.**

```python
def test_runner_keeps_silent_render_when_voice_input_is_absent(self) -> None:
    run = self.runner.start(inputs=self.inputs)
    self._finish_after_asset_approval(run.id)
    self.assertTrue(self.runner.artifacts.resolve(run.id, "video").location.endswith("video.mp4"))

def test_runner_mixes_supplied_voice_before_final_validation(self) -> None:
    run = self.runner.start(inputs={**self.inputs, "voice-audio": self.fixture_voice})
    self._finish_after_asset_approval(run.id)
    attempts = self.runner.status(run.id)["attempts"]
    self.assertIn("audio.mix", attempts)
    self.assertIn("video.validate", attempts)
```

- [ ] **Step 2: Run the focused test.**

Run: `python3 -m unittest tests/test_factory_runtime.py tests/test_factory_cli.py -v`

Expected: fail because the Line has no `audio.mix` or `video.validate` dispatch.

- [ ] **Step 3: Add CLI and binding support.**

Add `--voice` as an optional `Path` argument to `factory run`. Map `audio.mix` to `audio-mix` and collector `video`, and map `video.validate` to `video-validate` and collector `quality-report`. Do not bind `voice.generate`.

- [ ] **Step 4: Extend run inputs and dispatch.**

Copy an optional voice file into `workspace/inputs`. Add request and argument builders for `audio-mix` and `video-validate`. For no voice file, make the registered `audio-mix` handler copy `delivery/rendered-video.mp4` to `delivery/video.mp4` and return evidence `{ "audio_mixed": false }`. For a voice file, call the existing `mix_audio` handler with strict duration matching. Make `video-validate` validate `delivery/video.mp4` and write its report under `project/review/final-video.json`.

- [ ] **Step 5: Make Artifact collection unambiguous.**

Collect `rendered-video` from `delivery/rendered-video.mp4`, `video` from `delivery/video.mp4`, and the final validation report from `project/review/final-video.json`. Permit two `quality-report` instances and resolve the latest one for packaging. Do not replace the pre-render quality report, because it remains evidence for the render decision.

- [ ] **Step 6: Run Factory tests.**

Run: `python3 -m unittest tests/test_factory_runtime.py tests/test_factory_cli.py -v`

Expected: the silent path remains valid, supplied narration becomes part of the final video, and final validation happens before packaging.

- [ ] **Step 7: Commit.**

```bash
git add atom_client.py factory_bindings factory_runtime tests/test_factory_runtime.py tests/test_factory_cli.py
git commit -m "feat: run narration and final validation in media factory"
```

### Task 4: Remove the unimplemented voice generator and ignore generated output

**Files:**

- Delete: `skills/media/voice.generate/SKILL.md`
- Delete: `skills/media/voice.generate/skill.yaml`
- Modify: `.gitignore`
- Modify: `tests/test_factory_definitions.py`
- Modify: `README.md`

**Interfaces:**

- Retains `artifacts/voice-audio/`, `artifacts/music-audio/`, and the standalone executable `skills/media/motion.image/`.
- Removes only the unimplemented `voice.generate` definition.

- [ ] **Step 1: Write failing reachability tests.**

```python
def test_factory_contract_files_are_reachable(self) -> None:
    active = self.active_artifacts_and_skills()
    declared = self.declared_artifacts_and_skills()
    self.assertEqual(active, declared)
```

- [ ] **Step 2: Run the focused test.**

Run: `python3 -m unittest tests/test_factory_definitions.py -v`

Expected: fail and list `voice.generate`.

- [ ] **Step 3: Remove only the unreachable definitions.**

Delete the listed voice-generator YAML and documentation files. Keep the audio Artifacts and `motion.image`. Do not delete historical plans under `docs/factory-legacy/`.

- [ ] **Step 4: Ignore reproducible output.**

Append these exact paths to `.gitignore`:

```text
atom-output/
atom-smoke/
atom-skills-test/
```

- [ ] **Step 5: Update the README.**

State that `atom factory run --voice narration.wav` adds user-supplied narration and that the normal Line remains silent when `--voice` is omitted. State that approval occurs after final video validation, subtitles, thumbnail generation, and package assembly.

- [ ] **Step 6: Run validation and the full test suite.**

Run: `python3 scripts/validate_factory_definitions.py && python3 -m unittest discover -s tests -v && git diff --check`

Expected: definition validation passes, all tests pass, and the diff has no whitespace errors.

- [ ] **Step 7: Commit.**

```bash
git add -A artifacts skills .gitignore README.md tests/test_factory_definitions.py
git commit -m "refactor: remove unreachable media factory contracts"
```

## Self-review

- The new Factory Skills have executable Atom implementations before they enter the active Line.
- The Line creates a silent render first, then produces exactly one final `video` Artifact with optional narration.
- Final video validation, subtitles, thumbnail creation, and packaging finish before release approval.
- No text-to-speech claim or dependency is introduced.
- The plan does not delete local generated output or the working standalone image-motion capability.

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-04-media-factory-production-line.md`. Two execution options:

1. **Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration.

2. **Inline Execution** - Execute tasks in this session using execution batches with checkpoints for review.

Which approach?
