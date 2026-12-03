# Newsletter Video Audio Pipeline Implementation Plan

> **Goal:** Deliver an MP4 with clear narration, optional licensed music, readable synchronized captions, and traceable audio settings.

**Architecture:** Keep the approved per-scene narration as the source of truth. Support a user-recorded voice track first and add an optional local TTS backend behind a small adapter after a documented voice-quality and runtime evaluation. Use FFmpeg on the Mac CPU to align/mix the voice and optional user-provided music with the silent video. Keep audio composition independently rerunnable.

**Tech Stack:** Python standard library, existing storyboard and scene schemas, FFmpeg/ffprobe filters and loudness analysis, WAV/MP3 media, an evaluated open TTS backend if selected, unittest fixtures and mocks.

## Global constraints

- The rendered video must contain an audio stream when narration is supplied; silent rendering remains available for preview and CPU tests.
- Start with user-supplied voiceover as the reliable path. TTS is an optional producer of the same documented WAV interface, not a mandatory runtime dependency for all CLI users.
- Do not bundle unlicensed music. Music input is optional and supplied by the user.
- Do not upload voice, newsletter, or audio files to a third-party service by default.
- Preserve the approved script and scene sequence; do not rewrite the spoken copy during synthesis or mixing.
- Keep video encoding and audio mixing on CPU; do not make a GPU video request.
- Report audio stream presence, codec, sample rate, channel count, duration, peak/clipping check, and loudness measurement. Do not claim broadcast or platform loudness compliance until a target is explicitly selected and verified.

## Files

- Create `media_audio.py` for validation, audio manifests, TTS adapter, caption timing, and FFmpeg mixing.
- Modify `newsletter_storyboard.py` only if narration language/voice preferences need schema fields; keep them optional.
- Modify `media_render.py` only to define an explicit silent/intermediate MP4 interface.
- Modify `atom_client.py` to add `text-to-speech`, `audio-mix`, and `video-compose` commands and list their requirements.
- Extend `tests/test_media_render.py`, `tests/test_atom.py`, and create `tests/test_media_audio.py`.
- Update `Formula/atom.rb` and the Homebrew tap only if new Python module packaging is needed; do not add a heavyweight TTS model to the formula.
- Update `README.md`, `docs/media-scenes.md`, and `docs/newsletter-video-workflow.md`.

## Interface contract

- `text-to-speech --input-dir PROJECT --language en|es|auto --output-dir PROJECT/audio` creates a WAV per scene from that scene's approved narration plus `narration.json` with language, selected voice/model, durations, checksums, and any alignment marks returned by the backend.
- `audio-mix --input VIDEO.mp4 --voice VOICE.wav [--music TRACK.wav] --output FINAL.mp4` mixes audio without changing video dimensions, frame rate, or duration. The music path is optional.
- `video-compose --input VIDEO.mp4 --voice VOICE.wav [--music TRACK.wav] --output FINAL.mp4` is a convenience operation over the already rendered silent MP4 and `audio-mix`; it does not regenerate images or scenes.
- A supplied whole-video recording may be used instead of per-scene WAVs. The command reports a duration mismatch and requires an explicit `--fit voice|video` choice before stretching or trimming speech.

## Tasks

### Task 1: Make audio media inputs safe and inspectable

**Files:** `media_audio.py`, `tests/test_media_audio.py`, `docs/newsletter-video-workflow.md`

- [ ] Validate that voice and music paths are local regular files inside the project or explicit user-approved external paths; support WAV, MP3, and M4A inputs accepted by the installed FFmpeg build.
- [ ] Probe inputs with ffprobe and record duration, codec, sample rate, channels, byte size, and SHA-256.
- [ ] Reject empty/corrupt inputs, unsupported formats, path traversal, and a soundtrack shorter than the target when looping is disabled.
- [ ] Add tests for invalid files, external paths, audio metadata, and project-relative asset hashes.

### Task 2: Evaluate and select an optional local TTS backend

**Files:** Create `docs/tts-backend-decision.md`; create `tests/fixtures/audio/tts-sample-script.json`; no production backend until the decision is recorded.

- [ ] Evaluate at least two installable TTS options on the target Mac against the same 30-second English and Spanish scripts. Add Windows-node support only in a later release if a separate server-side runtime is approved.
- [ ] Record license and redistribution terms, model download size, installation steps, offline operation, language/voice coverage, CPU/GPU use, first-run latency, steady-state latency, output intelligibility, and pronunciation of names/numbers.
- [ ] Select one default backend only if both languages are understandable, installation is repeatable, and outputs can be redistributed under compatible terms; otherwise ship user-recorded voiceover as the only supported path and document the decision.
- [ ] Store the choice, model revision, weights checksum, test host, and sample outputs in the decision record; do not bundle model weights in the CLI formula.

### Task 3: Produce scene narration audio and timing

**Files:** `media_audio.py`, `atom_client.py`, `tests/test_media_audio.py`, `tests/test_atom.py`

- [ ] Implement the `text-to-speech` command using only the backend selected in Task 2; require explicit `--language` when `auto` cannot identify the storyboard language confidently.
- [ ] Synthesize each approved scene narration separately to 48 kHz PCM WAV, preserving scene IDs and ordering in `narration.json`.
- [ ] If the TTS backend returns timing marks, validate and preserve them. Otherwise create sentence-level caption ranges from the actual scene-audio duration and mark the timing method as estimated so the user can review it.
- [ ] Keep each successful scene WAV if a later scene fails; allow rerunning only the missing scene assets.
- [ ] Test via a fake backend; assert one synthesis per scene, deterministic file mapping, language selection, failure recovery, and no calls to image or video endpoints.

### Task 4: Mix narration and optional music into the final MP4

**Files:** `media_audio.py`, `atom_client.py`, `tests/test_media_audio.py`, `tests/test_atom.py`

- [ ] Implement CPU-only FFmpeg mixing with voice as the foreground track, optional music attenuation/ducking, and short fades at the start and end.
- [ ] Preserve source video stream, dimensions, frame rate, frame count, and target duration; encode the final audio as AAC in the MP4 container.
- [ ] Require an explicit policy when the whole voiceover and video durations differ; never silently speed up or trim voice.
- [ ] Run `ebur128` or an equivalent FFmpeg loudness pass and record integrated loudness, true peak where available, and detected clipping. Use configurable target values only after reviewing actual outputs.
- [ ] Write to a temporary file, validate with ffprobe and audio decode, and replace the final file only on success.
- [ ] Test narration-only, narration plus music, missing music, duration mismatch, clipping detection, malformed input, and preservation of an existing final output after failure.

### Task 5: Create captions and close the workflow

**Files:** `media_audio.py`, `atom_client.py`, `tests/test_media_audio.py`, `docs/newsletter-video-workflow.md`, `README.md`

- [ ] Generate SRT and a caption-cue JSON from backend timing marks; otherwise produce sentence-level estimates per scene and label them for manual timing review.
- [ ] Require captions to preserve the approved script exactly and split text to the existing mobile-safe typography constraints.
- [ ] Update the newsletter workflow so the user can choose recorded voice or local TTS, add optional licensed music, render, mix, extract review screenshots, and validate the final MP4.
- [ ] Show exact output paths and whether captions are aligned or estimated; do not emit an unqualified “premium” or “ready to publish” claim.
- [ ] Run audio unit tests and an end-to-end CPU sample with a user-provided/test voice; verify audio is audible and synchronized by listening to the output as well as reading probe metrics.

