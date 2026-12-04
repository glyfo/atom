# Local voice models

Atom installs two pinned, public models in its Mac application-support directory. Narration and transcription run locally on CPU; no audio is uploaded to a hosted service.

| Skill | Model | License | Use |
| --- | --- | --- | --- |
| `voice.generate` | Kokoro-82M | Apache-2.0 | English and Spanish WAV narration; voices `af_heart`, `ef_dora`, `em_alex` |
| `audio.transcribe` | faster-whisper-small | MIT | English or Spanish speech recognition with timed SRT and JSON evidence |

Install once with `atom voice install`; inspect with `atom voice status`. The package versions, model revisions, and weight checksums are recorded in the installation report. Models are stored under `~/Library/Application Support/Atom/voice/`.

Generate narration from an approved narrative file:

```bash
atom skill voice-generate --narrative narrative.json --output voice.wav --language es
```

Create timed captions from a recording or generated narration:

```bash
atom skill audio-transcribe --input voice.wav --output captions.srt --language es
```

The command also writes `captions.json` with detected language, timed segments, and confidence. `audio-mix`, `audio-evaluate`, and `captions-verify` use FFmpeg and do not require another model. A person should still review pronunciation, pacing, speaker suitability, and caption corrections before publishing.

## Reproducibility

`voice/models.json` pins the Hugging Face repository revisions and selected Kokoro voice files. `voice/requirements.txt` pins inference package versions. The install report includes SHA-256 hashes for model weights and the voice files. Run `atom voice install` again to repair or complete a partial download.
