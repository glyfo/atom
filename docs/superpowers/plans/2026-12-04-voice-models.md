# Local voice models implementation plan

> **For agentic workers:** Follow this plan task by task. Each task uses checkbox syntax.

**Goal:** Install a local speech model set and run voice generation and speech transcription for media Skills.

**Architecture:** Keep voice workloads on the Mac CPU. Manage a dedicated Python environment under Atom's application-support directory, install Kokoro for speech synthesis and faster-whisper for transcription, and keep the existing `say` implementation as a fallback. Audio mixing and validation continue to use FFmpeg and do not need model weights. GPU details remain available through the existing `atom status --details` output; no separate GPU command is needed.

**Tech Stack:** Python 3.10, Kokoro-82M, faster-whisper-small, FFmpeg.

## Global constraints

- Pin inference packages and model IDs in repository files; do not fetch unpinned `main` revisions at runtime.
- Store downloaded model weights outside the repository under Atom's application-support directory.
- Keep synthesis and transcription local; do not send narration to a hosted API.
- Generate narration only from the approved narrative Artifact.
- Generate narration in the newsletter Factory by default; allow a reviewed recording to replace it. Keep `scene-render` available as a silent master renderer.
- Verify model and voice-pack licenses before installation.

### Task 1: Add reproducible voice environment and model manifest

**Files:**

- Create: `voice/requirements.txt`
- Create: `voice/models.json`
- Modify: `atom_client.py`
- Test: `tests/test_voice_models.py`

**Interface:** `atom voice install` creates the isolated environment, installs pinned packages, downloads Kokoro and the selected Whisper model, and writes an installation report with file hashes and versions.

- [x] Pin Kokoro and faster-whisper packages, model IDs, revisions, and licenses.
- [x] Implement `atom voice install` and `atom voice status` with model hashes in the install report.
- [x] Install both models in the current Mac's Atom application-support directory and confirm readiness.

### Task 2: Wire synthesis and transcription into voice Skills

**Files:**

- Modify: `media_tts.py`
- Create: `voice/worker.py`
- Modify: `atom_client.py`
- Modify: `factory_runtime/runner.py`
- Modify: `skills/media/voice.generate/skill.yaml`
- Modify: `skills/media/subtitles.generate/SKILL.md`
- Test: `tests/test_media_audio.py`
- Test: `tests/test_factory_runtime.py`

**Interface:** The voice worker accepts approved narrative text and a voice ID, writes a 48 kHz mono WAV, and can transcribe an audio file to timed subtitle cues. When the model environment is absent, `voice-generate` uses the existing macOS `say` fallback and reports which backend it used.

- [x] Implement CPU Kokoro synthesis and faster-whisper transcription behind a local worker.
- [x] Generate English narration, transcribe it to SRT/JSON, and validate mixed-video audio and caption timing.
- [x] Connect generated narration, audio mixing, and speech-timed captions in the newsletter Factory.
- [x] Run the focused Factory runtime/definition tests and repository definition validator.

### Task 3: Verify and document voice readiness

**Files:**

- Modify: `README.md`
- Modify: `docs/tts-evaluation.md`
- Test: `tests/test_atom.py`

- [x] Document `atom voice install`, `atom voice status`, and the voice transcription Skill.
- [x] Record model revisions, package versions, licenses, checksums, and local CPU execution.
- [x] Run focused checks and `git diff --check`.
- [x] Confirm server version and GPU readiness through existing `atom status --details`; voice processing runs on the Mac CPU.
