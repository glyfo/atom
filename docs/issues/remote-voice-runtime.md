# Remote Factory voice runtime

**Status:** implemented in the local Atom and Atom Server source trees; Windows release validation is pending.
**Scope:** Atom Server runtime and Newsletter Video Factory
**Server source version:** 0.6.27

## Implemented

- Atom Server provisions pinned Kokoro-82M and faster-whisper-small into an isolated, versioned Python runtime under its Atom workspace.
- PyTorch is installed from its CPU-only wheel index. Both model snapshots are fetched at pinned revisions and their installed files are recorded by SHA-256.
- `/skills` and `/status` expose voice and transcription readiness only after exact package versions, all required model files, and their integrity report pass checks.
- `voice.synthesis` runs Kokoro plus Whisper pronunciation checks on the Windows node and returns a hash-verified WAV artifact.
- `speech.transcription` extracts audio on Windows, runs faster-whisper, aligns the approved script, and returns SRT from the server.
- Newsletter Video Factory Stages call these remote Skills only. They do not invoke local Kokoro or Whisper and do not fall back locally.
- The client deletes temporary server artifacts after transfer or consumption; the server retains its expiry sweep as a recovery path.

## Validation

- Automated client tests cover remote synthesis, verified WAV transfer, artifact cleanup, remote transcription, subtitle alignment, and both Factory Stages with no local model runtime.
- Automated server tests cover CPU-only provisioning, pinned package and file readiness, integrity failure, remote Skill responses, and SRT alignment.
- Still required on the target Windows node: first-run installation of the pinned wheels and model revisions, real English and Spanish synthesis, real Whisper transcription, and observation of disk use and bootstrap duration. Do not treat the node as voice-ready until `/skills` reports both Skills as `ready`.

## Compatibility

Factory voice production requires Atom Server 0.6.27 or later. Older nodes return a clear update requirement; the client never switches to local inference.
