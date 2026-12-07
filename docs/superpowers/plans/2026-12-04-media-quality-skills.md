# Media quality skills implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add locally verifiable audio, caption, music, thumbnail, and voice-profile controls to the active Media Factory Line.

**Architecture:** New Factory Stages run after their producing media exists. They record JSON Artifacts and fail the Run only on deterministic quality limits. The existing local FFmpeg and macOS TTS tools remain the implementations; no external transcription or music provider is introduced.

**Tech Stack:** Python 3.10+, FFmpeg, ffprobe, macOS `say`, Factory YAML, unittest.

## Global constraints

- Do not claim word-level caption alignment without an ASR engine.
- Keep user-supplied narration and music supported.
- Preserve the existing Factory input command and deterministic local execution.

### Task 1: Add audio and caption quality stages

**Files:** `artifacts/audio-report/artifact.yaml`, `artifacts/caption-report/artifact.yaml`, `skills/media/audio.evaluate/skill.yaml`, `skills/media/captions.verify/skill.yaml`, `factories/media/stages/audio.evaluate.yaml`, `factories/media/stages/captions.verify.yaml`, `factory_bindings/atom-local/newsletter-to-video.json`, `factory_runtime/runner.py`, and `tests/test_factory_runtime.py`.

- [ ] Write tests that require audio and caption reports after the final video and subtitles exist.
- [ ] Add local Skills that inspect FFmpeg loudness, clipping, silence count, video duration, and SRT cue bounds.
- [ ] Add Stages before packaging and require both reports as package inputs.
- [ ] Run `python3 scripts/validate_factory_definitions.py && python3 -m unittest tests/test_factory_runtime.py -v`.

### Task 2: Split thumbnail extraction from delivery packaging

**Files:** `skills/media/thumbnail.generate/skill.yaml`, `factory_bindings/atom-local/newsletter-to-video.json`, `atom_client.py`, `factory_runtime/runner.py`, and `tests/test_factory_runtime.py`.

- [ ] Write a test that `thumbnail.generate` does not create a delivery package.
- [ ] Add an FFmpeg poster-extraction Skill and bind thumbnail generation to it.
- [ ] Retain `video-package` only for the final delivery Stage.
- [ ] Run focused Factory tests.

### Task 3: Record music and voice choices

**Files:** `artifacts/audio-source-report/artifact.yaml`, `skills/media/audio.source.record/skill.yaml`, `factories/media/stages/audio.source.record.yaml`, `atom_client.py`, `factory_runtime/runner.py`, `README.md`, and tests.

- [ ] Record hash, duration, codec, user-supplied source type, and selected TTS voice/rate for the Run.
- [ ] Add `--tts-voice` and `--tts-rate` to `atom factory run` and persist the values as execution evidence.
- [ ] Run the complete test suite and `git diff --check`.
